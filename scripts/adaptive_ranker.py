#!/usr/bin/env python3
"""
Adaptive Ranking Engine for Personal AI Intelligence & Content Command Center.

Transparent local feedback model persisted at `state/ranking_profile.json` (gitignored):
- Learns from user actions: pin (+4), promote (+5), star (+3), read (+1),
  dismiss (-3), auto_archive (-0.5).
- Tracks bounded weights for:
  - pillar_id (`[-15, +20]`)
  - platform (`[-10, +12]`)
  - keywords / matched_terms (`[-8, +10]`)
- Computes an explainable `adaptive_delta` and short Arabic reasons for every card.
- Zero external dependencies.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "state" / "ranking_profile.json"

ACTION_WEIGHTS: dict[str, float] = {
    "promote": 5.0,
    "pin": 4.0,
    "star": 3.0,
    "read": 1.0,
    "unarchive": 2.0,
    "unstar": -1.5,
    "unpin": -2.0,
    "dismiss": -3.0,
    "auto_archive": -0.5,
}

PILLAR_BOUNDS = (-15.0, 20.0)
PLATFORM_BOUNDS = (-10.0, 12.0)
TERM_BOUNDS = (-8.0, 10.0)
MAX_FEEDBACK_LOG = 250


def _default_profile() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": "",
        "total_events": 0,
        "pillars": {},
        "platforms": {},
        "terms": {},
        "dismissed_ids": [],
        "recent_events": [],
    }


def _clamp(val: float, bounds: tuple[float, float]) -> float:
    return round(max(bounds[0], min(bounds[1], val)), 2)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def load_profile(root: Path | None = None) -> dict[str, Any]:
    path = (root or ROOT) / "state" / "ranking_profile.json"
    if not path.exists():
        return _default_profile()
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return _default_profile()
        base = _default_profile()
        for k in base:
            if k in loaded and isinstance(loaded[k], type(base[k])):
                base[k] = loaded[k]
        return base
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _default_profile()


def save_profile(profile: dict[str, Any], root: Path | None = None) -> None:
    path = (root or ROOT) / "state" / "ranking_profile.json"
    profile["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    _atomic_write_json(path, profile)


def reset_profile(root: Path | None = None) -> dict[str, Any]:
    prof = _default_profile()
    save_profile(prof, root)
    return prof


def record_feedback(
    action: str,
    *,
    item_id: str = "",
    pillar_id: str = "",
    platform: str = "",
    terms: list[str] | None = None,
    title: str = "",
    root: Path | None = None,
) -> dict[str, Any]:
    act = str(action or "").strip().lower()
    if act not in ACTION_WEIGHTS:
        raise ValueError(f"Unsupported feedback action: {action}")
    weight = ACTION_WEIGHTS[act]
    prof = load_profile(root)

    if pillar_id:
        pk = str(pillar_id).strip().lower()
        prof["pillars"][pk] = _clamp(float(prof["pillars"].get(pk, 0.0)) + weight, PILLAR_BOUNDS)

    if platform:
        plk = str(platform).strip().lower()
        prof["platforms"][plk] = _clamp(float(prof["platforms"].get(plk, 0.0)) + weight * 0.6, PLATFORM_BOUNDS)

    for raw_t in (terms or [])[:6]:
        tk = str(raw_t or "").strip().lower()
        if len(tk) < 2:
            continue
        prof["terms"][tk] = _clamp(float(prof["terms"].get(tk, 0.0)) + weight * 0.5, TERM_BOUNDS)

    if act == "dismiss" and item_id:
        dismissed = set(prof.get("dismissed_ids") or [])
        dismissed.add(item_id)
        prof["dismissed_ids"] = sorted(dismissed)[-500:]
    elif act in ("pin", "star", "promote", "unarchive") and item_id:
        prof["dismissed_ids"] = [x for x in (prof.get("dismissed_ids") or []) if x != item_id]

    prof["total_events"] = int(prof.get("total_events") or 0) + 1
    ev = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "action": act,
        "item_id": item_id,
        "pillar_id": pillar_id,
        "platform": platform,
        "title": title[:80],
    }
    prof["recent_events"] = ([ev] + (prof.get("recent_events") or []))[:MAX_FEEDBACK_LOG]
    save_profile(prof, root)
    return prof


def apply_adaptive_ranking(atomic_items: list[dict[str, Any]], root: Path | None = None) -> dict[str, Any]:
    """Mutates each item with `adaptive_delta`, `adaptive_reasons`, `dismissed`, and updates `signal_score`."""
    prof = load_profile(root)
    pillars_w = prof.get("pillars") or {}
    platforms_w = prof.get("platforms") or {}
    terms_w = prof.get("terms") or {}
    dismissed_set = set(prof.get("dismissed_ids") or [])

    for it in atomic_items:
        base_score = int(it.get("signal_score") or 50)
        delta = 0.0
        reasons: list[str] = []

        pid = str(it.get("pillar_id") or "").lower()
        pw = float(pillars_w.get(pid, 0.0))
        if abs(pw) >= 1.0:
            delta += pw
            sign = "+" if pw > 0 else ""
            reasons.append(f"{sign}{round(pw)} محور {it.get('pillar_short') or pid}")

        plat = str(it.get("platform") or "").lower()
        plw = float(platforms_w.get(plat, 0.0))
        if abs(plw) >= 1.0:
            delta += plw
            sign = "+" if plw > 0 else ""
            reasons.append(f"{sign}{round(plw)} مصدر {plat}")

        term_boost = 0.0
        hit_terms = []
        for t in (it.get("matched_terms") or [])[:5]:
            tk = str(t).lower()
            tw = float(terms_w.get(tk, 0.0))
            if abs(tw) >= 0.5:
                term_boost += tw
                hit_terms.append(t)
        term_boost = max(-10.0, min(12.0, term_boost))
        if abs(term_boost) >= 1.0:
            delta += term_boost
            if hit_terms:
                sign = "+" if term_boost > 0 else ""
                reasons.append(f"{sign}{round(term_boost)} {', '.join(hit_terms[:2])}")

        is_dismissed = it.get("id") in dismissed_set
        if is_dismissed:
            delta -= 15.0
            reasons.append("تم استبعاده سابقًا")

        rounded_delta = round(delta)
        it["base_signal_score"] = base_score
        it["adaptive_delta"] = rounded_delta
        it["adaptive_reasons"] = reasons[:3]
        it["dismissed"] = is_dismissed
        it["signal_score"] = max(0, min(100, base_score + rounded_delta))
        if is_dismissed:
            it["auto_archived"] = True

    return get_profile_summary(prof)


def get_profile_summary(prof: dict[str, Any] | None = None, root: Path | None = None) -> dict[str, Any]:
    p = prof if prof is not None else load_profile(root)
    top_pillars = sorted((p.get("pillars") or {}).items(), key=lambda kv: abs(kv[1]), reverse=True)[:6]
    top_platforms = sorted((p.get("platforms") or {}).items(), key=lambda kv: abs(kv[1]), reverse=True)[:6]
    top_terms = sorted((p.get("terms") or {}).items(), key=lambda kv: abs(kv[1]), reverse=True)[:10]
    return {
        "updated_at": p.get("updated_at") or "",
        "total_events": int(p.get("total_events") or 0),
        "dismissed_count": len(p.get("dismissed_ids") or []),
        "pillars": [{"key": k, "weight": v} for k, v in top_pillars],
        "platforms": [{"key": k, "weight": v} for k, v in top_platforms],
        "terms": [{"key": k, "weight": v} for k, v in top_terms],
        "recent_events": (p.get("recent_events") or [])[:12],
    }


def build_morning_brief(data: dict[str, Any]) -> dict[str, Any]:
    """
    Executive Assistant Morning Brief: 'اعمل الـ 3 دول النهارده'
    1) Top active high-signal research/opportunity card (using adaptive score)
    2) One ready draft / upcoming slot from the weekly editorial calendar
    3) Top urgent open inbox alert or open decision
    """
    items = [
        it for it in (data.get("atomic_items") or [])
        if not it.get("read") and not it.get("auto_archived") and not it.get("dismissed")
    ]
    items.sort(key=lambda x: (int(x.get("signal_score") or 0), str(x.get("date") or "")), reverse=True)
    top_signal = items[0] if items else None

    cal_slots = ((data.get("editorial_calendar") or {}).get("slots")) or []
    today_slot = next((s for s in cal_slots if s.get("is_today") and s.get("status") != "done"), None)
    if today_slot is None:
        today_slot = next((s for s in cal_slots if s.get("status") in ("draft_ready", "approved")), None)
    if today_slot is None:
        today_slot = next((s for s in cal_slots if s.get("status") != "done"), None)

    open_inbox = [i for i in (data.get("inbox") or []) if (i.get("status") or "open") == "open"]
    top_inbox = open_inbox[0] if open_inbox else None

    actions: list[dict[str, Any]] = []
    if top_signal:
        actions.append({
            "slot": 1,
            "kind": "signal",
            "badge": f"Signal {top_signal.get('signal_score')}",
            "title": top_signal.get("title") or "أهم إشارة اليوم",
            "subtitle": f"{top_signal.get('pillar_icon') or '📌'} {top_signal.get('pillar_short') or ''} • {top_signal.get('platform') or ''}",
            "summary": str(top_signal.get("summary_md") or top_signal.get("summary") or "")[:220],
            "reasons": top_signal.get("adaptive_reasons") or top_signal.get("signal_reasons") or [],
            "url": top_signal.get("url") or "",
            "item_id": top_signal.get("id") or "",
            "action_label": "راجع في الخلاصة",
            "target": {"section": "intel", "tab": "feed"},
        })
    if today_slot:
        actions.append({
            "slot": 2,
            "kind": "content",
            "badge": f"{today_slot.get('day_label')} • {today_slot.get('platform')}",
            "title": (today_slot.get("draft") or {}).get("title") or today_slot.get("label") or "مهمة المحتوى",
            "subtitle": (today_slot.get("dossier") or {}).get("title") or "خطة الأسبوع التفاعلية",
            "summary": "مسودة جاهزة للمراجعة البشرية" if today_slot.get("draft") else "اضغط لتوليد مسودة من الـ Dossier المقترح.",
            "reasons": [],
            "url": "",
            "action_label": "افتح تقويم النشر",
            "target": {"section": "studio", "tab": "calendar"},
        })
    if top_inbox:
        actions.append({
            "slot": 3,
            "kind": "inbox",
            "badge": f"Inbox • {top_inbox.get('priority') or 'open'}",
            "title": top_inbox.get("title") or "تنبيه يحتاج ردك",
            "subtitle": f"{top_inbox.get('sender') or ''} • {top_inbox.get('date') or ''}",
            "summary": str(top_inbox.get("body") or "")[:200],
            "reasons": [],
            "url": "",
            "action_label": "افتح الوارد الخاص",
            "target": {"section": "today", "tab": "inbox"},
        })

    lines = ["صباح الخير — ملخص Command Center التنفيذي (أهم 3 خطوات النهارده):"]
    for a in actions:
        lines.append(f"\n{a['slot']}) [{a['badge']}] {a['title']}")
        if a.get("subtitle"):
            lines.append(f"   {a['subtitle']}")
        if a.get("url"):
            lines.append(f"   {a['url']}")

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "actions": actions,
        "telegram_text": "\n".join(lines),
    }


if __name__ == "__main__":
    print("adaptive_ranker module OK")
