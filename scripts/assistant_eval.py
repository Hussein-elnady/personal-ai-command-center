#!/usr/bin/env python3
"""
Phase 3: Smart Assistant Health, Guardrails & Readiness Eval Harness.

Runs fast, deterministic checks across the live workspace (never leaks secrets):
1) Pillars & sources config integrity
2) Topic Dossiers clustering & Auto-Archive health
3) Weekly Editorial Calendar date sync
4) Adaptive Ranker profile validity & feedback loop
5) Gemini Semantic Index readiness
6) Grounded Copilot & Proactive Nudges smoke test
7) HITL & Privacy safety guardrails

Outputs a transparent 0-100 readiness score + actionable warnings.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _check(name: str, status: str, score: int, max_score: int, detail: str, fix: str = "") -> dict[str, Any]:
    return {
        "name": name,
        "status": status,  # pass | warn | fail
        "score": score,
        "max_score": max_score,
        "detail": detail,
        "fix": fix,
    }


def run_eval(data: dict[str, Any], root: Path | None = None) -> dict[str, Any]:
    base = root or ROOT
    checks: list[dict[str, Any]] = []

    # 1) Pillars & Sources config (15 pts)
    pillars = data.get("pillars") or []
    sources_path = base / "config" / "sources.json"
    feeds_n = 0
    if sources_path.exists():
        try:
            sc = json.loads(sources_path.read_text(encoding="utf-8"))
            feeds_n = len(sc.get("rss_feeds") or [])
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            feeds_n = 0
    if len(pillars) >= 5 and feeds_n >= 8:
        checks.append(_check("الأعمدة والمصادر (Pillars & Feeds)", "pass", 15, 15, f"{len(pillars)} أعمدة • {feeds_n} مصدر RSS/YouTube."))
    elif len(pillars) >= 3:
        checks.append(_check("الأعمدة والمصادر (Pillars & Feeds)", "warn", 10, 15, f"{len(pillars)} أعمدة • {feeds_n} مصدر.", "أضف مصادر موثقة في config/sources.json."))
    else:
        checks.append(_check("الأعمدة والمصادر (Pillars & Feeds)", "fail", 0, 15, "إعداد الأعمدة غير مكتمل.", "تحقق من config/pillars.json."))

    # 2) Topic Dossiers & Auto-Archive (15 pts)
    dossiers = data.get("dossiers") or []
    arch = data.get("archive_policy") or {}
    if len(dossiers) > 0 and arch.get("enabled"):
        checks.append(_check(
            "تجميع المواضيع والأرشفة (Dossiers & Archive)",
            "pass", 15, 15,
            f"{len(dossiers)} ملف موضوع • {arch.get('archived_count', 0)} كارت مؤرشف تلقائيًا (> {arch.get('after_days', 7)} أيام).",
        ))
    else:
        checks.append(_check("تجميع المواضيع والأرشفة", "warn", 7, 15, "لا توجد ملفات مواضيع كافية بعد.", "شغّل سحب البيانات لتحديث الـ Dossiers."))

    # 3) Editorial Calendar sync (10 pts)
    cal = data.get("editorial_calendar") or {}
    slots = cal.get("slots") or []
    today_str = date.today().isoformat()
    if slots and str(cal.get("end_date") or "") >= today_str:
        checks.append(_check(
            "تقويم النشر الأسبوعي (Date Sync)",
            "pass", 10, 10,
            f"الأسبوع {cal.get('week_id') or cal.get('week_key')} ({cal.get('start_date')} → {cal.get('end_date')}) • {len(slots)} مهام.",
        ))
    else:
        checks.append(_check("تقويم النشر الأسبوعي", "warn", 5, 10, "التقويم يحتاج مزامنة مع التاريخ الحالي.", "تأكد من config/pillars.json."))

    # 4) Adaptive Ranking Feedback Loop (15 pts)
    rp = data.get("ranking_profile") or {}
    events_n = int(rp.get("total_events") or 0)
    if events_n >= 5:
        checks.append(_check("التعلّم التكيّفي (Adaptive Ranking)", "pass", 15, 15, f"{events_n} إشارة تقييم مسجّلة وتؤثر في الترتيب."))
    elif events_n >= 1:
        checks.append(_check("التعلّم التكيّفي (Adaptive Ranking)", "warn", 11, 15, f"{events_n} إشارة تقييم فقط (بداية جيدة).", "ثبّت أو استبعد مزيدًا من الكروت لتحسين دقة الترتيب."))
    else:
        checks.append(_check("التعلّم التكيّفي (Adaptive Ranking)", "warn", 8, 15, "النموذج جاهز لكن لم يجمع إشارات تقييم بعد.", "اضغط «تثبيت» أو «👎 غير مهم» على الكروت لتدريبه."))

    # 5) Semantic Index (Gemini Embeddings) (15 pts)
    sem = data.get("semantic_stats") or {}
    cached_n = int(sem.get("cached_vectors") or 0)
    has_key = bool(sem.get("gemini_key_configured"))
    if has_key and cached_n >= 10:
        checks.append(_check("الذاكرة الدلالية (Gemini Embeddings)", "pass", 15, 15, f"{cached_n} متجه مخزّن محليًا ({sem.get('model')})."))
    elif has_key:
        checks.append(_check("الذاكرة الدلالية (Gemini Embeddings)", "warn", 9, 15, f"مفتاح Gemini جاهز • {cached_n} متجه مخزّن.", "اضغط «تحديث الفهرس الدلالي» لبناء متجهات البحث بالمعنى."))
    else:
        checks.append(_check("الذاكرة الدلالية (Gemini Embeddings)", "warn", 5, 15, "يعمل بوضع Fallback محلي (مفتاح Gemini غير مضبوط).", "أضف gemini_api_key في state/settings.json."))

    # 6) Grounded Copilot & Morning Brief & Nudges (15 pts)
    brief_actions = (data.get("morning_brief") or {}).get("actions") or []
    nudges = data.get("proactive_nudges") or []
    try:
        import copilot
        smoke = copilot.ask_copilot("FHIR", [], data, call_llm_fn=None, root=base)
        cp_ok = bool(smoke.get("ok")) and len(smoke.get("citations") or []) > 0
    except Exception:
        cp_ok = False
    if cp_ok and brief_actions:
        checks.append(_check("المساعد التنفيذي و Copilot", "pass", 15, 15, f"ملخص اليوم: {len(brief_actions)} مهام • تنبيهات استباقية: {len(nudges)} • Copilot مُسنَد بمصادر."))
    else:
        checks.append(_check("المساعد التنفيذي و Copilot", "warn", 8, 15, "يعمل جزئيًا أو لا توجد مصادر مطابقة للاختبار.", "تحقق من وجود تقارير وملفات مواضيع نشطة."))

    # 7) HITL & Safety Guardrails (15 pts)
    drafts = data.get("drafts") or []
    unsafe = [d for d in drafts if str(d.get("status") or "").lower() in ("auto_post", "autopost")]
    if not unsafe:
        checks.append(_check("حماية HITL والخصوصية", "pass", 15, 15, f"كل المسودات ({len(drafts)}) تخضع لمراجعة بشرية يدوية بدون نشر تلقائي."))
    else:
        checks.append(_check("حماية HITL والخصوصية", "fail", 0, 15, f"تم العثور على {len(unsafe)} مسودة بحالة غير آمنة!", "غيّر حالتها فورًا إلى pending."))

    total_score = sum(c["score"] for c in checks)
    max_total = sum(c["max_score"] for c in checks)
    pct = round((total_score / max_total) * 100) if max_total else 0

    return {
        "ok": True,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "score": total_score,
        "max_score": max_total,
        "percent": pct,
        "grade": "ممتاز" if pct >= 90 else "قوي جدًا" if pct >= 80 else "جيد" if pct >= 65 else "يحتاج تحسين",
        "checks": checks,
    }


if __name__ == "__main__":
    print("assistant_eval module OK")
