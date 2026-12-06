#!/usr/bin/env python3
"""
Standalone Gmail / IMAP Inbox Reader for Personal AI Command Center.
Works 100% independently of Antigravity using Python standard library (imaplib + email).
Uses the user's Email + App Password from `state/settings.json` (gitignored).
"""

from __future__ import annotations

import email
import imaplib
import json
import re
from datetime import datetime
from email.header import decode_header
from pathlib import Path
from typing import Any

from ai_and_notify import call_llm, load_settings
from build_dashboard import main as rebuild_dashboard, serialize_markdown

ROOT = Path(__file__).resolve().parent.parent
SEEN_PATH = ROOT / "state" / "seen_urls.json"


def _decode_hdr(raw_val: str | None) -> str:
    if not raw_val:
        return ""
    parts = []
    for chunk, enc in decode_header(raw_val):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _extract_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if ctype == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True) or b""
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True) or b""
                charset = part.get_content_charset() or "utf-8"
                html = payload.decode(charset, errors="replace")
                return re.sub(r"<[^>]+>", " ", html)
    else:
        payload = msg.get_payload(decode=True) or b""
        charset = msg.get_content_charset() or "utf-8"
        text = payload.decode(charset, errors="replace")
        if msg.get_content_type() == "text/html":
            text = re.sub(r"<[^>]+>", " ", text)
        return text
    return ""


def _load_seen() -> set[str]:
    if not SEEN_PATH.exists():
        return set()
    try:
        data = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
        return set(data if isinstance(data, list) else data.get("urls", []))
    except Exception:
        return set()


def _save_seen(seen: set[str]) -> None:
    SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=2), encoding="utf-8")


def sync_imap_inbox(limit: int = 12) -> dict[str, Any]:
    cfg = load_settings()
    host = str(cfg.get("imap_host", "imap.gmail.com")).strip() or "imap.gmail.com"
    user = str(cfg.get("smtp_user", "")).strip()
    pwd = str(cfg.get("smtp_password", "")).strip()
    if not user or not pwd:
        raise ValueError(
            "يرجى إدخال بريدك الإلكتروني (Gmail) و App Password في تبويب «⚙️ الإعدادات -> إعدادات البريد الإلكتروني» أولاً."
        )

    seen = _load_seen()
    fetched: list[dict[str, str]] = []

    mail = imaplib.IMAP4_SSL(host, 993, timeout=20)
    try:
        mail.login(user, pwd)
        mail.select("INBOX", readonly=True)
        status, data = mail.search(None, "ALL")
        if status != "OK" or not data or not data[0]:
            return {"ok": True, "inbox_alerts": 0, "digest_cards": 0, "message": "صندوق الوارد فارغ."}
        msg_ids = data[0].split()[-limit:]
        for mid in reversed(msg_ids):
            st, msg_data = mail.fetch(mid, "(RFC822)")
            if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            msg_id = _decode_hdr(msg.get("Message-ID")) or f"{mid.decode()}-{_decode_hdr(msg.get('Date'))}"
            seen_key = f"email:{msg_id}"
            if seen_key in seen:
                continue
            subject = _decode_hdr(msg.get("Subject")) or "(بدون عنوان)"
            sender = _decode_hdr(msg.get("From"))
            body_clean = re.sub(r"\s+", " ", _extract_body(msg)).strip()[:1200]
            # Skip obvious automated OTP / security noise unless relevant
            fetched.append({
                "seen_key": seen_key,
                "subject": subject,
                "from": sender,
                "snippet": body_clean,
            })
    finally:
        try:
            mail.logout()
        except Exception:
            pass

    if not fetched:
        return {"ok": True, "inbox_alerts": 0, "digest_cards": 0, "message": "لا توجد رسائل بريدية جديدة غير مؤرشفة."}

    today = datetime.now().strftime("%Y-%m-%d")
    stamp = datetime.now().strftime("%H%M%S")
    inbox_count = 0
    digest_items: list[dict[str, str]] = []

    # Try smart AI triage via Gemini/Ollama; fallback to keyword triage if AI key not configured
    triaged: list[dict[str, str]] = []
    try:
        prompt = (
            "صنّف الإيميلات التالية ولخّص المفيد منها بالعامية المصرية المهنية:\n"
            "- category: 'alert' (لو دعوة مهمة، رسالة عمل/بحث مباشرة، أو فرصة تتطلب رد) أو 'newsletter' (لو نشرة تقنية/بحثية/أخبار AI) أو 'ignore' (لو إعلانات/OTP/سبام).\n"
            "- priority: 'high' أو 'medium'.\n"
            "- summary_ar: سطران واضحان بالعربي المصري يوضحان الخلاصة.\n"
            "أخرج JSON Array فقط بدون أي نص إضافي بالحقول: index, category, priority, summary_ar.\n\n"
            + json.dumps(
                [{"index": i, "from": m["from"], "subject": m["subject"], "snippet": m["snippet"][:500]} for i, m in enumerate(fetched)],
                ensure_ascii=False,
            )
        )
        raw_ai = call_llm(prompt)
        m_json = re.search(r"\[[\s\S]*\]", raw_ai)
        if m_json:
            triaged = json.loads(m_json.group(0))
    except Exception:
        triaged = []

    triage_map = {int(t.get("index", -1)): t for t in triaged if isinstance(t, dict) and str(t.get("index", "")).isdigit()}

    for i, item in enumerate(fetched):
        seen.add(item["seen_key"])
        tr = triage_map.get(i)
        if tr:
            cat = str(tr.get("category", "alert")).lower()
            prio = str(tr.get("priority", "medium")).lower()
            summ = str(tr.get("summary_ar", item["snippet"][:260]))
        else:
            low = (item["subject"] + " " + item["snippet"]).lower()
            if any(w in low for w in ("verification code", "otp", "unsubscribe from promotional", "password reset")):
                cat = "ignore"
            elif any(w in low for w in ("digest", "newsletter", "arxiv", "pubmed", "github", "weekly")):
                cat = "newsletter"
            else:
                cat = "alert"
            prio = "high" if any(w in low for w in ("urgent", "invitation", "interview", "deadline", "devfest")) else "medium"
            summ = item["snippet"][:280]

        if cat == "ignore":
            continue
        if cat == "newsletter":
            digest_items.append({"title": item["subject"], "from": item["from"], "summary": summ, "snippet": item["snippet"]})
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", item["subject"].lower()).strip("-")[:24] or f"mail-{i}"
            inb_file = ROOT / "inbox" / f"{today}-imap-{slug}-{stamp}.md"
            meta = {
                "title": f"📧 {item['subject'][:80]}",
                "date": today,
                "platform": "gmail",
                "priority": "high" if prio == "high" else "medium",
                "status": "open",
                "sender": item["from"][:100],
            }
            body = f"**المرسل:** {item['from']}\n\n**الخلاصة:**\n{summ}\n\n**مقتطف من الرسالة:**\n{item['snippet'][:600]}"
            inb_file.write_text(serialize_markdown(meta, body), encoding="utf-8")
            inbox_count += 1

    if digest_items:
        blocks = []
        for idx, d in enumerate(digest_items, 1):
            blocks.append(
                f"### {idx}. {d['title']}\n"
                f"- **المصدر:** Gmail ({d['from']})\n"
                f"- **الفكرة ببساطة:** {d['summary']}\n"
                f":::deep 📖 نص النشرة البريدية\n"
                f"{d['snippet'][:900]}\n"
                f":::"
            )
        dig_file = ROOT / "digests" / f"{today}-{stamp[:4]}-gmail-imap.md"
        meta = {
            "title": f"نشرة البريد الإلكتروني (Gmail IMAP) — {today}",
            "date": today,
            "platform": "gmail",
            "domains": ["ai-agents", "research-nursing"],
        }
        dig_file.write_text(serialize_markdown(meta, "\n\n---\n\n".join(blocks)), encoding="utf-8")

    _save_seen(seen)
    rebuild_dashboard()
    return {
        "ok": True,
        "inbox_alerts": inbox_count,
        "digest_cards": len(digest_items),
        "message": f"تم فحص {len(fetched)} رسالة جديدة: {inbox_count} تنبيه في Inbox و{len(digest_items)} بطاقة في Smart Feed.",
    }
