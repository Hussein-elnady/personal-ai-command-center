#!/usr/bin/env python3
"""
Grounded Workspace Copilot & Proactive Nudges Engine (Phase 2 Smart Assistant).

- Zero external dependencies.
- Grounds every answer strictly in the user's real workspace data:
  Dossiers, Semantic Search hits, Knowledge notes, Morning Brief,
  Editorial Calendar, open Inbox alerts, and open Decisions.
- Returns structured citations + safe human-in-the-loop action suggestions
  (never executes writes or posts automatically).
- Also detects proactive follow-up nudges (stale drafts, hot dossiers with
  no drafts, unfinished playbooks, open inbox items, overdue decisions).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _parse_date(raw: Any) -> date | None:
    s = str(raw or "").strip()[:10]
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def compute_proactive_nudges(data: dict[str, Any], decisions: list[dict[str, Any]] | None = None, today: date | None = None) -> list[dict[str, Any]]:
    ref = today or date.today()
    nudges: list[dict[str, Any]] = []

    # 1) Hot dossiers with 0 drafts linked
    hot_unwritten = [
        d for d in (data.get("dossiers") or [])
        if d.get("card_count", 0) >= 2 and d.get("draft_count", 0) == 0 and d.get("active_count", 0) > 0
    ]
    if hot_unwritten:
        top = hot_unwritten[0]
        nudges.append({
            "id": f"nudge-dos-{top.get('id')}",
            "kind": "hot_dossier",
            "severity": "high",
            "icon": "🔥",
            "title": f"موضوع ساخن بدون مسودة: {top.get('title')}",
            "detail": f"تكرر في {top.get('card_count')} مصادر ({top.get('pillar_short')}) ولم تُنشأ له مسودة بعد.",
            "action_label": "افتح ملفات المواضيع",
            "target": {"section": "intel", "tab": "dossiers"},
        })

    # 2) Stale pending drafts (> 3 days old)
    stale_drafts = []
    for dr in (data.get("drafts") or []):
        if str(dr.get("status") or "pending").lower() != "pending":
            continue
        dd = _parse_date(dr.get("date"))
        if dd and (ref - dd).days >= 3:
            stale_drafts.append((dr, (ref - dd).days))
    if stale_drafts:
        stale_drafts.sort(key=lambda x: x[1], reverse=True)
        oldest_dr, age = stale_drafts[0]
        nudges.append({
            "id": f"nudge-draft-{len(stale_drafts)}",
            "kind": "stale_drafts",
            "severity": "medium",
            "icon": "📝",
            "title": f"{len(stale_drafts)} مسودة تنتظر مراجعتك منذ أكثر من 3 أيام",
            "detail": f"أقدمها: «{oldest_dr.get('title')}» ({age} يوم).",
            "action_label": "راجع المسودات",
            "target": {"section": "studio", "tab": "drafts"},
        })

    # 3) Open inbox alerts
    open_inbox = [i for i in (data.get("inbox") or []) if (i.get("status") or "open") == "open"]
    if open_inbox:
        nudges.append({
            "id": "nudge-inbox",
            "kind": "inbox",
            "severity": "high" if any(str(i.get("priority") or "").lower() == "high" for i in open_inbox) else "medium",
            "icon": "📬",
            "title": f"{len(open_inbox)} تنبيهات رسائل خاصة لم تُغلق بعد",
            "detail": f"أحدثها: {open_inbox[0].get('title')}",
            "action_label": "افتح الوارد الخاص",
            "target": {"section": "today", "tab": "inbox"},
        })

    # 4) Unfinished Action Lab playbooks
    incomplete_pb = []
    for pb in (data.get("playbooks") or []):
        tasks = pb.get("tasks") or []
        if tasks and any(not t.get("done") for t in tasks):
            done_n = sum(1 for t in tasks if t.get("done"))
            incomplete_pb.append((pb, done_n, len(tasks)))
    if incomplete_pb:
        pb, done_n, total_n = incomplete_pb[0]
        nudges.append({
            "id": f"nudge-pb-{pb.get('path') or pb.get('id')}",
            "kind": "playbook",
            "severity": "low",
            "icon": "🧪",
            "title": f"خطة عمل غير مكتملة في Action Lab: {pb.get('title')}",
            "detail": f"تم إنجاز {done_n} من {total_n} خطوات.",
            "action_label": "أكمل الخطة",
            "target": {"section": "studio", "tab": "playbooks"},
        })

    # 5) Open / overdue decisions
    dec_list = decisions or []
    open_dec = [d for d in dec_list if str(d.get("status") or "open").lower() not in ("done", "decided", "archived")]
    if open_dec:
        nudges.append({
            "id": "nudge-decisions",
            "kind": "decision",
            "severity": "medium",
            "icon": "🎯",
            "title": f"{len(open_dec)} قرار قيد المتابعة لم يُحسم بعد",
            "detail": f"منها: {open_dec[0].get('title')}",
            "action_label": "سجل القرارات",
            "target": {"section": "today", "tab": "decisions"},
        })

    # Sort high -> medium -> low
    rank = {"high": 0, "medium": 1, "low": 2}
    nudges.sort(key=lambda n: rank.get(n.get("severity", "low"), 3))
    return nudges[:5]


def _build_grounding_context(
    question: str,
    data: dict[str, Any],
    *,
    root: Path | None = None,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Gather relevant dossiers, knowledge notes, calendar slots, and inbox snippets."""
    base = root or ROOT
    citations: list[dict[str, Any]] = []
    suggested_actions: list[dict[str, Any]] = []

    try:
        import semantic_index
        sem = semantic_index.semantic_search(question, data, top_k=6, root=base)
        sem_hits = sem.get("results") or []
    except Exception:
        sem_hits = []

    # Fallback top dossiers if semantic returned nothing (e.g., general Arabic question like "إيه أهم حاجة النهارده؟")
    dos_map = {f"dossier:{d.get('id')}": d for d in (data.get("dossiers") or [])}
    lines: list[str] = []

    if sem_hits:
        lines.append("=== نتائج مطابقة من ملفات المواضيع وقاعدة المعرفة ===")
        for h in sem_hits[:5]:
            lines.append(f"- [{h.get('kind')}] {h.get('title')} ({h.get('date')}) — {h.get('snippet')}")
            target = {"section": "intel", "tab": "dossiers" if h.get("kind") == "dossier" else "knowledge"}
            citations.append({
                "kind": h.get("kind"),
                "title": h.get("title"),
                "date": h.get("date"),
                "score": h.get("score"),
                "target": target,
            })
            if h.get("kind") == "dossier" and h.get("id") in dos_map:
                d_obj = dos_map[h["id"]]
                if not suggested_actions:
                    suggested_actions.append({
                        "type": "generate_draft",
                        "label": f"✨ ولّد مسودة LinkedIn من «{str(d_obj.get('title'))[:32]}»",
                        "dossier_id": d_obj.get("id"),
                        "platform": "linkedin",
                        "draft_type": "post",
                    })
                    suggested_actions.append({
                        "type": "generate_draft",
                        "label": "𝕏 ولّد ثريد X من نفس الموضوع",
                        "dossier_id": d_obj.get("id"),
                        "platform": "x",
                        "draft_type": "thread",
                    })
    else:
        lines.append("=== أعلى ملفات المواضيع النشطة ===")
        for d in (data.get("dossiers") or [])[:5]:
            lines.append(f"- {d.get('pillar_icon')} {d.get('title')} ({d.get('card_count')} مصادر, Signal {d.get('top_score')}) — {str(d.get('summary') or '')[:160]}")
            citations.append({
                "kind": "dossier",
                "title": d.get("title"),
                "date": d.get("latest_date"),
                "target": {"section": "intel", "tab": "dossiers"},
            })
        top_d = (data.get("dossiers") or [None])[0]
        if top_d:
            suggested_actions.append({
                "type": "generate_draft",
                "label": f"✨ ولّد مسودة LinkedIn من «{str(top_d.get('title'))[:32]}»",
                "dossier_id": top_d.get("id"),
                "platform": "linkedin",
                "draft_type": "post",
            })

    # Morning Brief + Calendar
    brief = (data.get("morning_brief") or {}).get("actions") or []
    if brief:
        lines.append("\n=== ملخص اليوم التنفيذي ===")
        for b in brief:
            lines.append(f"- {b.get('slot')}) [{b.get('badge')}] {b.get('title')}")

    cal = data.get("editorial_calendar") or {}
    if cal.get("slots"):
        lines.append(f"\n=== تقويم الأسبوع ({cal.get('week_id') or cal.get('week_key')}) ===")
        for s in (cal.get("slots") or [])[:5]:
            lines.append(f"- {s.get('day_label')} ({s.get('platform')}/{s.get('kind')}): {s.get('label')} [{s.get('status')}]")

    # Stats & Ranking profile
    st = data.get("stats") or {}
    rp = data.get("ranking_profile") or {}
    lines.append(
        f"\n=== إحصائيات النظام ===\n"
        f"بطاقات نشطة غير مقروءة: {st.get('atomic_unread', 0)} | مؤرشفة تلقائيًا: {st.get('atomic_archived', 0)} | "
        f"ملفات مواضيع: {st.get('dossiers', 0)} | مسودات معلّقة: {st.get('pending_drafts', 0)} | "
        f"إشارات التعلّم التكيّفي: {rp.get('total_events', 0)}"
    )

    return "\n".join(lines), citations[:5], suggested_actions[:3]


def ask_copilot(
    question: str,
    history: list[dict[str, str]] | None,
    data: dict[str, Any],
    call_llm_fn: Any = None,
    root: Path | None = None,
) -> dict[str, Any]:
    q = str(question or "").strip()
    if not q:
        raise ValueError("اكتب سؤالك أولًا.")

    context_text, citations, actions = _build_grounding_context(q, data, root=root)
    hist_lines = []
    for msg in (history or [])[-6:]:
        role = "المستخدم" if msg.get("role") == "user" else "المساعد"
        hist_lines.append(f"{role}: {str(msg.get('text') or '')[:300]}")
    hist_block = "\n".join(hist_lines)

    system_prompt = (
        "أنت المساعد التنفيذي الذكي داخل Personal AI Command Center لحسين النادي (استشاري معلوماتية صحية في مصر). "
        "أجب بالعامية المصرية المهنية البسيطة مع إبقاء المصطلحات التقنية بالإنجليزية. "
        "اعتمد حصريًا على السياق المرفق من بيانات المستخدم الحقيقية، ولا تختلق أي رقم أو رابط أو دراسة غير موجودة. "
        "اجعل الإجابة مركّزة ومنظمة في نقاط عملية قصيرة (توجيه تنفيذي مباشر)."
    )
    user_prompt = (
        f"بيانات مساحة العمل الحالية:\n{context_text}\n\n"
        + (f"سجل المحادثة القصير:\n{hist_block}\n\n" if hist_block else "")
        + f"سؤال المستخدم:\n{q}"
    )

    mode = "fallback"
    answer = ""
    if call_llm_fn is not None:
        try:
            res = call_llm_fn(user_prompt, system=system_prompt)
            if res and str(res).strip():
                answer = str(res).strip()
                mode = "llm"
        except Exception:
            answer = ""

    if not answer:
        # Honest deterministic grounded fallback
        top_lines = "\n".join(f"- **{c['title']}** ({c.get('date') or '—'})" for c in citations[:4])
        answer = (
            f"دي أقرب النتائج من بياناتك الفعلية المرتبطة بسؤالك «{q}»:\n\n"
            f"{top_lines or '- مفيش ملفات مطابقة مباشرة، جرب تحديث الفهرس الدلالي من الإعدادات.'}\n\n"
            f"*(ملاحظة: الرد ده محلي بدون استدعاء Gemini حاليًا — تقدر تستخدم الأزرار تحت لتحويل أي موضوع لمسودة فورًا.)*"
        )

    return {
        "ok": True,
        "mode": mode,
        "answer": answer,
        "citations": citations,
        "actions": actions,
        "at": datetime.now().strftime("%H:%M"),
    }


if __name__ == "__main__":
    print("copilot module OK")
