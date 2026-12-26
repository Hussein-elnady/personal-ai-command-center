#!/usr/bin/env python3
"""
Topic Engine for Personal AI Command Center v7.1 (Zero external dependencies).
- Loads 6 customizable Domain Pillars from config/pillars.json (or pillars.example.json).
- Classifies atomic cards into pillars & extracts matched terms/entities.
- Computes deterministic Signal Score (0..100).
- Groups related cards into Story Clusters / Topic Dossiers (zero API cost).
- Applies non-destructive Auto-Archive for old low-signal cards (>7 days, score < 55).
- Builds a date-synced Weekly Editorial Calendar (Sun-Thu) linked to dossiers & drafts.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PILLARS_PATH = ROOT / "config" / "pillars.json"
PILLARS_EXAMPLE_PATH = ROOT / "config" / "pillars.example.json"
CALENDAR_STATE_PATH = ROOT / "state" / "editorial_calendar.json"

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "you", "your", "our", "all", "can",
    "into", "about", "more", "new", "via", "using", "based", "towards", "over",
    "under", "between", "after", "before", "how", "why", "what", "when", "where",
    "will", "would", "could", "should", "may", "might", "also", "very", "just",
    "been", "their", "they", "them", "its", "than", "then", "such", "some",
    "study", "paper", "review", "analysis", "system", "model", "models", "data",
    "health", "healthcare", "medical", "clinical", "digital", "using", "approach",
    "framework", "tool", "tools", "open", "source", "blog", "post", "news",
    "في", "من", "على", "إلى", "عن", "مع", "هذا", "هذه", "التي", "الذي", "تم",
    "أو", "كل", "بعد", "قبل", "بين", "حول", "مثل", "أن", "إن", "لا", "ما", "هو",
}

WEEKDAY_OFFSETS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4}


def load_pillars_config() -> dict[str, Any]:
    for p in (PILLARS_PATH, PILLARS_EXAMPLE_PATH):
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("pillars"):
                    return data
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
    return {
        "version": 1,
        "auto_archive": {"enabled": True, "after_days": 7, "min_signal_score": 55},
        "editorial_cadence": {"timezone": "Africa/Cairo", "workdays": ["sun", "mon", "tue", "wed", "thu"], "slots": []},
        "pillars": [],
    }


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(raw).strip())
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").date()
    except ValueError:
        return None


def _norm_url(url: str | None) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(str(url).strip())
        host = parsed.netloc.lower().removeprefix("www.")
        path = parsed.path.rstrip("/").lower()
        if not host:
            return ""
        return f"{host}{path}"
    except Exception:
        return ""


def _tokenize(text: str) -> set[str]:
    cleaned = re.sub(r"https?://\S+", " ", str(text or "").lower())
    cleaned = re.sub(r"[^\w\u0600-\u06FF\-\+]", " ", cleaned)
    tokens = set()
    for tok in cleaned.split():
        t = tok.strip("-+_")
        if len(t) < 3 or t in STOPWORDS or t.isdigit():
            continue
        tokens.add(t)
    return tokens


def classify_item(item: dict[str, Any], pillars: list[dict[str, Any]]) -> dict[str, Any]:
    title = str(item.get("title") or "")
    summary = str(item.get("summary_md") or item.get("summary") or "")
    deep = str(item.get("deep_md") or item.get("deep") or "")
    url = str(item.get("url") or "")
    title_low = title.lower()
    body_low = f"{summary} {deep} {url}".lower()

    pillar_scores: list[tuple[int, dict[str, Any], list[str]]] = []
    for p in pillars:
        kws = p.get("keywords") or []
        hits: list[str] = []
        pts = 0
        for kw in kws:
            kl = str(kw).lower().strip()
            if not kl:
                continue
            if kl in title_low:
                pts += 3
                hits.append(kw)
            elif kl in body_low:
                pts += 1
                hits.append(kw)
        if pts > 0:
            pillar_scores.append((pts, p, hits))

    pillar_scores.sort(key=lambda x: x[0], reverse=True)
    if pillar_scores:
        _, primary, primary_hits = pillar_scores[0]
        secondary = [p["id"] for pts, p, _ in pillar_scores[1:3] if pts >= 2]
        all_terms: list[str] = []
        for _, _, hs in pillar_scores[:2]:
            for h in hs:
                if h.lower() not in {t.lower() for t in all_terms}:
                    all_terms.append(h)
        return {
            "pillar_id": primary["id"],
            "pillar_label": primary.get("label", primary["id"]),
            "pillar_short": primary.get("short", primary["id"]),
            "pillar_icon": primary.get("icon", "📌"),
            "pillar_color": primary.get("color", "#6366f1"),
            "secondary_pillars": secondary,
            "matched_terms": all_terms[:6],
        }

    # Fallback pillar if no keyword matched
    fallback = pillars[0] if pillars else {
        "id": "agents-mcp-harness",
        "label": "عام / أدوات AI",
        "short": "General AI",
        "icon": "📌",
        "color": "#64748b",
    }
    return {
        "pillar_id": fallback["id"],
        "pillar_label": fallback.get("label", fallback["id"]),
        "pillar_short": fallback.get("short", fallback["id"]),
        "pillar_icon": fallback.get("icon", "📌"),
        "pillar_color": fallback.get("color", "#64748b"),
        "secondary_pillars": [],
        "matched_terms": [],
    }


def score_item_py(item: dict[str, Any], pillars: list[dict[str, Any]], today: date) -> tuple[int, list[str]]:
    title = str(item.get("title") or "")
    summary = str(item.get("summary_md") or item.get("summary") or "")
    deep = str(item.get("deep_md") or item.get("deep") or "")
    url = str(item.get("url") or "").lower()
    hay = f"{title} {summary} {deep} {url}".lower()

    reasons: list[str] = []
    # Pillar relevance (max 50)
    kw_score = 0
    for p in pillars:
        w = int(p.get("weight", 8))
        matched = 0
        for kw in p.get("keywords") or []:
            if str(kw).lower() in hay:
                kw_score += w
                matched += 1
                if len(reasons) < 3:
                    reasons.append(str(kw).upper() if len(str(kw)) <= 6 else str(kw))
                if matched >= 2:
                    break
        if kw_score >= 50:
            break
    kw_score = min(kw_score, 50)

    # Primary source & research quality (max 20)
    src_score = 0
    if item.get("is_research") or (item.get("research_ids") or {}):
        src_score += 14
        reasons.insert(0, "بحث علمي")
    if any(h in url for h in ("github.com", "nature.com", "arxiv.org", "europepmc.org", "pubmed", "hl7.org", "medrxiv.org", "jmir.org")):
        src_score += 8
    src_score = min(src_score, 20)

    # Recency (max 25)
    rec_score = 2
    d = _parse_iso_date(item.get("date"))
    if d is not None:
        diff = (today - d).days
        if diff <= 0:
            rec_score = 25
            reasons.insert(0, "اليوم")
        elif diff <= 2:
            rec_score = 20
        elif diff <= 7:
            rec_score = 14
        elif diff <= 14:
            rec_score = 8

    # Completeness (max 5)
    comp_score = 5 if (summary and deep) else 0
    total = min(100, kw_score + src_score + rec_score + comp_score)
    dedup_reasons: list[str] = []
    for r in reasons:
        if r not in dedup_reasons:
            dedup_reasons.append(r)
    return total, dedup_reasons[:3]


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / float(len(a | b))


def _dossier_id(pillar_id: str, seed: str) -> str:
    h = hashlib.sha1(f"{pillar_id}:{seed}".encode("utf-8")).hexdigest()[:8]
    return f"dos-{pillar_id[:6]}-{h}"


def _short_summary(text: str, limit: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    cleaned = re.sub(r"[#*`]+", "", cleaned)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rsplit(" ", 1)[0] + "…"


def build_topic_dossiers(
    atomic_items: list[dict[str, Any]],
    drafts: list[dict[str, Any]] | None = None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    cfg = load_pillars_config()
    pillars = cfg.get("pillars") or []
    arch_cfg = cfg.get("auto_archive") or {}
    arch_enabled = bool(arch_cfg.get("enabled", True))
    after_days = int(arch_cfg.get("after_days", 7))
    min_score = int(arch_cfg.get("min_signal_score", 55))

    today = _parse_iso_date(today_iso) or date.today()
    drafts = drafts or []

    enriched_items: list[dict[str, Any]] = []
    for raw in atomic_items:
        item = dict(raw)
        cls = classify_item(item, pillars)
        score, reasons = score_item_py(item, pillars, today)
        d = _parse_iso_date(item.get("date"))
        age_days = (today - d).days if d is not None else 999

        is_pinned = bool(item.get("pinned") or item.get("starred"))
        is_manual_unarchived = bool(item.get("unarchived"))
        auto_archived = (
            arch_enabled
            and not is_pinned
            and not is_manual_unarchived
            and not bool(item.get("read"))
            and age_days > after_days
            and score < min_score
        )

        item["pillar_id"] = cls["pillar_id"]
        item["pillar_label"] = cls["pillar_label"]
        item["pillar_short"] = cls["pillar_short"]
        item["pillar_icon"] = cls["pillar_icon"]
        item["pillar_color"] = cls["pillar_color"]
        item["secondary_pillars"] = cls["secondary_pillars"]
        item["matched_terms"] = cls["matched_terms"]
        item["signal_score"] = score
        item["signal_reasons"] = reasons
        item["age_days"] = age_days if age_days < 999 else None
        item["auto_archived"] = auto_archived
        enriched_items.append(item)

    # Story clustering inside each pillar
    by_pillar: dict[str, list[dict[str, Any]]] = {p["id"]: [] for p in pillars}
    for it in enriched_items:
        by_pillar.setdefault(it["pillar_id"], []).append(it)

    all_dossiers: list[dict[str, Any]] = []
    for p in pillars:
        pid = p["id"]
        plist = sorted(
            by_pillar.get(pid, []),
            key=lambda x: (x.get("signal_score", 0), str(x.get("date") or "")),
            reverse=True,
        )
        clusters: list[dict[str, Any]] = []
        for it in plist:
            url_key = _norm_url(it.get("url"))
            title_toks = _tokenize(f"{it.get('title', '')} {' '.join(it.get('matched_terms') or [])}")
            placed = False
            for cl in clusters:
                if url_key and url_key in cl["url_keys"]:
                    cl["items"].append(it)
                    cl["tokens"] |= title_toks
                    placed = True
                    break
                sim = _jaccard(title_toks, cl["title_tokens"])
                shared_terms = len({t.lower() for t in (it.get("matched_terms") or [])} & cl["terms_low"])
                if sim >= 0.34 or (sim >= 0.20 and shared_terms >= 2):
                    cl["items"].append(it)
                    if url_key:
                        cl["url_keys"].add(url_key)
                    cl["title_tokens"] |= title_toks
                    cl["terms_low"] |= {t.lower() for t in (it.get("matched_terms") or [])}
                    placed = True
                    break
            if not placed:
                clusters.append({
                    "items": [it],
                    "url_keys": {url_key} if url_key else set(),
                    "title_tokens": set(title_toks),
                    "tokens": set(title_toks),
                    "terms_low": {t.lower() for t in (it.get("matched_terms") or [])},
                })

        for cl in clusters:
            citems = sorted(cl["items"], key=lambda x: (x.get("signal_score", 0), str(x.get("date") or "")), reverse=True)
            rep = citems[0]
            dates = sorted([str(x.get("date") or "") for x in citems if x.get("date")])
            terms: list[str] = []
            for x in citems:
                for t in x.get("matched_terms") or []:
                    if t.lower() not in {e.lower() for e in terms}:
                        terms.append(t)
            active_cnt = sum(1 for x in citems if not x.get("auto_archived"))
            archived_cnt = sum(1 for x in citems if x.get("auto_archived"))
            latest_dt = dates[-1] if dates else ""
            top_score = max(int(x.get("signal_score", 0)) for x in citems)
            # Count drafts referencing this dossier id or representative title tokens
            did = _dossier_id(pid, rep.get("title") or rep.get("id") or pid)
            rep_toks = _tokenize(rep.get("title") or "")
            linked_drafts = []
            for dr in drafts:
                dr_dos = str(dr.get("dossier_id") or "")
                dr_hay = _tokenize(f"{dr.get('title', '')} {dr.get('body', '')[:300]}")
                if dr_dos == did or (rep_toks and _jaccard(rep_toks, dr_hay) >= 0.35):
                    linked_drafts.append({
                        "path": dr.get("path") or dr.get("rel_path") or "",
                        "title": dr.get("title") or "",
                        "platform": dr.get("platform") or "",
                        "status": dr.get("status") or "pending",
                    })

            if active_cnt == 0:
                status = "archived"
            elif len(citems) >= 2 and top_score >= 65:
                status = "hot"
            elif top_score >= 55 or (dates and (today - (_parse_iso_date(latest_dt) or today)).days <= 7):
                status = "active"
            else:
                status = "quiet"

            all_dossiers.append({
                "id": did,
                "pillar_id": pid,
                "pillar_label": p.get("label", pid),
                "pillar_short": p.get("short", pid),
                "pillar_icon": p.get("icon", "📌"),
                "pillar_color": p.get("color", "#6366f1"),
                "title": rep.get("title") or "موضوع بدون عنوان",
                "summary": _short_summary(rep.get("summary_md") or rep.get("summary") or ""),
                "card_count": len(citems),
                "active_count": active_cnt,
                "archived_count": archived_cnt,
                "top_score": top_score,
                "latest_date": latest_dt,
                "first_date": dates[0] if dates else "",
                "terms": terms[:6],
                "status": status,
                "platforms": sorted({str(x.get("platform") or "other") for x in citems}),
                "urls": [x.get("url") for x in citems if x.get("url")][:5],
                "items": [
                    {
                        "id": x.get("id"),
                        "title": x.get("title"),
                        "date": x.get("date"),
                        "platform": x.get("platform"),
                        "url": x.get("url"),
                        "signal_score": x.get("signal_score"),
                        "auto_archived": x.get("auto_archived"),
                        "summary": _short_summary(x.get("summary_md") or x.get("summary") or "", 180),
                    }
                    for x in citems[:12]
                ],
                "draft_count": len(linked_drafts),
                "linked_drafts": linked_drafts[:5],
            })

    # Rank dossiers: hot clusters first, then active count, then score, then date
    status_rank = {"hot": 3, "active": 2, "quiet": 1, "archived": 0}
    all_dossiers.sort(
        key=lambda d: (
            status_rank.get(d["status"], 0),
            1 if d["card_count"] >= 2 else 0,
            d["top_score"],
            d["card_count"],
            d["latest_date"],
        ),
        reverse=True,
    )

    pillar_summaries = []
    for p in pillars:
        pid = p["id"]
        p_items = by_pillar.get(pid, [])
        p_dos = [d for d in all_dossiers if d["pillar_id"] == pid]
        pillar_summaries.append({
            "id": pid,
            "label": p.get("label", pid),
            "short": p.get("short", pid),
            "icon": p.get("icon", "📌"),
            "color": p.get("color", "#6366f1"),
            "total_cards": len(p_items),
            "active_cards": sum(1 for x in p_items if not x.get("auto_archived")),
            "archived_cards": sum(1 for x in p_items if x.get("auto_archived")),
            "dossier_count": len(p_dos),
            "hot_dossiers": sum(1 for d in p_dos if d["status"] == "hot"),
        })

    total_auto_archived = sum(1 for x in enriched_items if x.get("auto_archived"))
    active_items_count = len(enriched_items) - total_auto_archived
    clustered_dossiers = sum(1 for d in all_dossiers if d["card_count"] >= 2)

    return {
        "enriched_items": enriched_items,
        "pillars": pillar_summaries,
        "dossiers": all_dossiers,
        "auto_archive_config": {
            "enabled": arch_enabled,
            "after_days": after_days,
            "min_signal_score": min_score,
        },
        "summary": {
            "total_cards": len(enriched_items),
            "active_cards": active_items_count,
            "auto_archived_cards": total_auto_archived,
            "total_dossiers": len(all_dossiers),
            "clustered_dossiers": clustered_dossiers,
            "hot_dossiers": sum(1 for d in all_dossiers if d["status"] == "hot"),
        },
    }


def _load_calendar_state() -> dict[str, Any]:
    if not CALENDAR_STATE_PATH.exists():
        return {"weeks": {}}
    try:
        data = json.loads(CALENDAR_STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("weeks", {})
            return data
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        pass
    return {"weeks": {}}


def save_calendar_slot_state(week_key: str, slot_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    state = _load_calendar_state()
    wk = state.setdefault("weeks", {}).setdefault(week_key, {})
    cur = wk.setdefault(slot_id, {})
    for k in ("status", "draft_path", "dossier_id", "notes"):
        if k in patch:
            cur[k] = str(patch[k] or "").strip()
    cur["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    CALENDAR_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CALENDAR_STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(CALENDAR_STATE_PATH)
    return cur


def _current_editorial_week_start(today: date) -> tuple[date, bool]:
    """Return the Sunday starting the active editorial week.
    In Python weekday(): Mon=0..Fri=4, Sat=5, Sun=6.
    On Friday (4) or Saturday (5), look ahead to the upcoming Sunday.
    """
    wd = today.weekday()
    if wd == 6:
        return today, False
    if wd in (0, 1, 2, 3):  # Mon-Thu -> this week's Sunday
        return today - timedelta(days=wd + 1), False
    # Fri (4) -> +2 days, Sat (5) -> +1 day
    days_to_sun = 6 - wd
    return today + timedelta(days=days_to_sun), True


def build_editorial_calendar(
    dossiers: list[dict[str, Any]],
    drafts: list[dict[str, Any]] | None = None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    cfg = load_pillars_config()
    cadence = cfg.get("editorial_cadence") or {}
    slot_defs = cadence.get("slots") or []
    today = _parse_iso_date(today_iso) or date.today()
    week_start, is_upcoming = _current_editorial_week_start(today)
    week_end = week_start + timedelta(days=4)  # Thursday
    iso_year, iso_week, _ = week_start.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"

    saved_state = _load_calendar_state().get("weeks", {}).get(week_key, {})
    drafts = drafts or []
    draft_by_path = {(d.get("path") or d.get("rel_path") or ""): d for d in drafts}
    dos_by_id = {d["id"]: d for d in dossiers}
    used_dossiers: set[str] = set()

    slots: list[dict[str, Any]] = []
    for idx, sd in enumerate(slot_defs):
        day_code = sd.get("day", "sun")
        slot_date = week_start + timedelta(days=WEEKDAY_OFFSETS.get(day_code, 0))
        slot_id = f"{week_key}-{day_code}-{sd.get('platform', 'x')}-{idx}"
        saved = saved_state.get(slot_id, {})

        # Suggest best dossier matching preferred pillars
        pref = set(sd.get("preferred_pillars") or [])
        suggested_dos = None
        if saved.get("dossier_id") and saved["dossier_id"] in dos_by_id:
            suggested_dos = dos_by_id[saved["dossier_id"]]
        else:
            candidates = [
                d for d in dossiers
                if d["status"] != "archived" and d["pillar_id"] in pref and d["id"] not in used_dossiers
            ]
            if not candidates:
                candidates = [d for d in dossiers if d["status"] != "archived" and d["id"] not in used_dossiers]
            if candidates:
                suggested_dos = candidates[0]
                used_dossiers.add(suggested_dos["id"])

        draft_path = saved.get("draft_path", "")
        linked_draft = draft_by_path.get(draft_path) if draft_path else None
        if not linked_draft and suggested_dos and suggested_dos.get("linked_drafts"):
            plat = str(sd.get("platform") or "").lower()
            for ld in suggested_dos["linked_drafts"]:
                if plat == "review" or str(ld.get("platform") or "").lower() == plat:
                    linked_draft = ld
                    break

        is_today = slot_date == today
        is_past = slot_date < today
        status = saved.get("status") or (
            "done" if (linked_draft and linked_draft.get("status") == "posted") else "planned"
        )

        slots.append({
            "id": slot_id,
            "week_key": week_key,
            "day": day_code,
            "day_label": sd.get("day_label", day_code),
            "date": slot_date.isoformat(),
            "is_today": is_today,
            "is_past": is_past,
            "platform": sd.get("platform", "x"),
            "kind": sd.get("kind", "post"),
            "label": sd.get("label", ""),
            "status": status,
            "notes": saved.get("notes", ""),
            "dossier": {
                "id": suggested_dos["id"],
                "title": suggested_dos["title"],
                "pillar_id": suggested_dos["pillar_id"],
                "pillar_label": suggested_dos["pillar_label"],
                "pillar_icon": suggested_dos["pillar_icon"],
                "pillar_color": suggested_dos["pillar_color"],
                "card_count": suggested_dos["card_count"],
                "top_score": suggested_dos["top_score"],
            } if suggested_dos else None,
            "linked_draft": {
                "path": linked_draft.get("path") or linked_draft.get("rel_path") or "",
                "title": linked_draft.get("title") or "",
                "platform": linked_draft.get("platform") or "",
                "status": linked_draft.get("status") or "pending",
            } if linked_draft else None,
        })

    return {
        "week_key": week_key,
        "start_date": week_start.isoformat(),
        "end_date": week_end.isoformat(),
        "today": today.isoformat(),
        "is_upcoming": is_upcoming,
        "done_count": sum(1 for s in slots if s["status"] == "done"),
        "total_count": len(slots),
        "slots": slots,
    }


def generate_dossier_draft_content(dossier: dict[str, Any], platform: str = "linkedin", kind: str = "post") -> tuple[str, str]:
    """Generate a human Egyptian-Arabic + technical-terms draft (uses Gemini if configured, else deterministic template)."""
    from ai_and_notify import call_llm

    title = str(dossier.get("title") or "موضوع تقني جديد")
    summary = str(dossier.get("summary") or "")
    terms = ", ".join(dossier.get("terms") or [])
    items_txt = "\n".join(
        f"- {it.get('title')} ({it.get('date')}, {it.get('platform')}): {it.get('summary')}"
        for it in (dossier.get("items") or [])[:5]
    )
    urls_txt = "\n".join((dossier.get("urls") or [])[:4])
    pillar_lbl = str(dossier.get("pillar_label") or "")

    target_desc = {
        ("linkedin", "post"): "منشور LinkedIn عملي ومقنع (150-230 كلمة) منظم بفقرات قصيرة وسؤال نقاش في الآخر",
        ("linkedin", "comment"): "تعليق LinkedIn احترافي ومختصر (45-80 كلمة) يضيف زاوية عملية",
        ("x", "thread"): "ثريد X مكوّن من 4 تغريدات مرقّمة (1/4 إلى 4/4) مركّزة وسريعة القراءة",
        ("x", "post"): "تغريدة X مركّزة وقوية أقل من 270 حرفًا",
        ("x", "quote"): "اقتباس/تغريدة X قصيرة تسلط الضوء على الفكرة الأساسية ولماذا تهم المجال",
        ("x", "reply"): "رد X سريع ومفيد (1-3 جمل) يضيف قيمة حقيقية للنقاش",
    }.get((platform.lower(), kind.lower()), "منشور احترافي مختصر")

    prompt = (
        f"اكتب {target_desc} بالعامية المصرية المهنية (بعيد تمامًا عن لغة الذكاء الاصطناعي المصطنعة والكليشيهات مثل 'في عالم اليوم' أو 'جدير بالذكر')، "
        f"مع الحفاظ على المصطلحات التقنية بالإنجليزية.\n\n"
        f"العمود: {pillar_lbl}\n"
        f"ملف الموضوع (Dossier): {title}\n"
        f"الملخص: {summary}\n"
        f"المصطلحات: {terms}\n"
        f"الكروت المجمعة:\n{items_txt}\n"
        f"المصادر:\n{urls_txt}\n\n"
        f"اكتب المسودة الجاهزة فقط بدون مقدمات."
    )
    try:
        resp = call_llm(prompt, system="أنت كاتب محتوى متخصص في المعلوماتية الصحية والذكاء الاصطناعي بأسلوب مصري مهني طبيعي ومباشر.", max_tokens=900)
        if resp and str(resp).strip():
            return f"{title}", str(resp).strip()
    except Exception:
        pass

    # Deterministic fallback template (always human-readable, zero hallucination)
    bullets = "\n".join(f"- {it.get('title')}" for it in (dossier.get("items") or [])[:3])
    src_line = f"\n\nالمصدر: {dossier['urls'][0]}" if dossier.get("urls") else ""
    if platform.lower() == "x" and kind.lower() == "thread":
        body = (
            f"1/4 موضوع بيتكرر بقوة الأسبوع ده في مجال {pillar_lbl}: **{title}**\n\n"
            f"2/4 الخلاصة ببساطة:\n{summary}\n\n"
            f"3/4 أهم النقاط والأدوات المرتبطة بيه:\n{bullets or ('- ' + terms)}\n\n"
            f"4/4 رأيك هل الاتجاه ده جاهز للتطبيق العملي دلوقتي ولا لسه محتاج وقت؟{src_line}"
        )
    else:
        body = (
            f"من أكتر المواضيع اللي لفتت نظري في **{pillar_lbl}** الأسبوع ده:\n"
            f"**{title}**\n\n"
            f"{summary}\n\n"
            f"النقاط اللي ظهرت في أكتر من مصدر:\n{bullets or ('- ' + terms)}\n\n"
            f"إنت شايف التحدي الأكبر في تطبيق ده عندنا هو الجاهزية التقنية ولا الحوكمة وتغيير الـ workflow؟{src_line}"
        )
    return title, body


def enrich_items_and_build_dossiers(
    atomic_items: list[dict[str, Any]],
    drafts: list[dict[str, Any]] | None = None,
    root: Path | None = None,
    today_iso: str | None = None,
) -> dict[str, Any]:
    """Unified adapter called by build_dashboard.collect_data().

    Mutates atomic_items in-place with pillar/score/cluster/auto_archived fields
    and returns pillars, dossiers, editorial_calendar, and archive_policy.
    """
    base = root or ROOT
    ref_today = today_iso or date.today().isoformat()
    bundle = build_topic_dossiers(atomic_items, drafts=drafts, today_iso=ref_today)
    enriched = bundle.get("enriched_items") or []

    # Copy computed enrichment back onto the caller's atomic_items list in place
    by_id = {str(it.get("id") or ""): it for it in enriched}
    for orig in atomic_items:
        enr = by_id.get(str(orig.get("id") or ""))
        if not enr:
            continue
        for k, v in enr.items():
            if k not in orig or k in (
                "pillar_id", "pillar_label", "pillar_short", "pillar_icon",
                "pillar_color", "secondary_pillars", "matched_terms",
                "signal_score", "signal_reasons", "age_days", "auto_archived",
                "dossier_id", "cluster_size",
            ):
                orig[k] = v

    # Apply persisted AI dossier summaries if present
    summaries_path = base / "state" / "dossier_summaries.json"
    overrides: dict[str, Any] = {}
    if summaries_path.exists():
        try:
            loaded = json.loads(summaries_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                overrides = loaded
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            overrides = {}

    dossiers = bundle.get("dossiers") or []
    for dos in dossiers:
        ov = overrides.get(dos.get("id", ""))
        if isinstance(ov, dict) and ov.get("summary"):
            dos["summary"] = str(ov["summary"])
            dos["summary_source"] = "ai"

    cfg = load_pillars_config()
    calendar = build_editorial_calendar(
        dossiers=dossiers,
        drafts=drafts or [],
        pillars_cfg=cfg,
        today_iso=ref_today,
    ) if "pillars_cfg" in build_editorial_calendar.__code__.co_varnames else build_editorial_calendar(
        dossiers,
        drafts or [],
        ref_today,
    )
    if isinstance(calendar, dict) and calendar.get("week_key") and not calendar.get("week_id"):
        calendar["week_id"] = calendar["week_key"]
    if isinstance(calendar, dict) and isinstance(calendar.get("slots"), list):
        for s in calendar["slots"]:
            if s.get("linked_draft") and not s.get("draft"):
                s["draft"] = s["linked_draft"]
            if "notes" in s and "note" not in s:
                s["note"] = s["notes"]

    arch = bundle.get("auto_archive_config") or {}
    summary = bundle.get("summary") or {}
    return {
        "pillars": bundle.get("pillars") or [],
        "dossiers": dossiers,
        "editorial_calendar": calendar,
        "archive_policy": {
            "enabled": bool(arch.get("enabled", True)),
            "after_days": int(arch.get("after_days", 7)),
            "min_signal_score": int(arch.get("min_signal_score", 55)),
            "archived_count": int(summary.get("auto_archived_cards", 0)),
        },
    }


def update_calendar_slot(
    week_id: str,
    slot_id: str,
    *,
    status: str | None = None,
    draft_path: str | None = None,
    note: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Persist updates to an editorial calendar slot."""
    patch: dict[str, Any] = {}
    if status is not None:
        patch["status"] = status
    if draft_path is not None:
        patch["draft_path"] = draft_path
    if note is not None:
        patch["note"] = note
    return save_calendar_slot_state(week_id, slot_id, patch)


def save_dossier_summary(
    dossier_id: str,
    title: str,
    summary: str,
    root: Path | None = None,
) -> dict[str, Any]:
    """Persist an AI-generated summary for a Topic Dossier."""
    base = root or ROOT
    path = base / "state" / "dossier_summaries.json"
    data: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            data = {}
    entry = {
        "title": str(title).strip(),
        "summary": str(summary).strip(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    data[dossier_id] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return entry

