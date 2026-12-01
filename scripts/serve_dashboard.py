#!/usr/bin/env python3
r"""
Local interactive web server for Command Center v5 (127.0.0.1:8765).
Supports:
- Drafts Studio (create, edit, status update, AI rewrite)
- Atomic Smart Feed (star, mark read, promote to draft or Knowledge Base)
- Academic Tools (APA 7th / BibTeX citation resolver + Open-Access PDF download)
- Live External Intel Sync (PubMed/arXiv/GitHub/HN) & Quick URL Summarizer
- Skills Manager (approve/install, edit, disable/enable, trash/restore/purge)
- Accounts, Muted Accounts, Inbox alerts, Growth Metrics, Settings & Telegram/Email
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import ipaddress
import json
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from academic_tools import download_paper_pdf, resolve_citation  # noqa: E402
from style_memory import (  # noqa: E402
    clear_style_memory,
    format_few_shot_block,
    record_style_example,
)
from ai_and_notify import (  # noqa: E402
    call_llm,
    fetch_url_text,
    save_settings,
    send_email,
    send_telegram,
)
from build_dashboard import (  # noqa: E402
    CONFIG_PATH,
    DASHBOARD_HTML,
    DISABLED_SKILLS_DIR,
    GLOBAL_SKILLS_DIR,
    GROWTH_METRICS_PATH,
    ITEMS_STATE_PATH,
    LINKEDIN_CONFIG_PATH,
    ROOT,
    TRASH_SKILLS_DIR,
    WORKSPACE_SKILLS_DIR,
    collect_data,
    load_accounts,
    load_growth_metrics,
    load_items_state,
    load_linkedin_config,
    parse_frontmatter,
    render_dashboard_html,
    serialize_markdown,
)

HOST = "127.0.0.1"
PORT = 8765
ALLOWED_ORIGINS = {f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"}
SOURCES_PATH = ROOT / "config" / "sources.json"
SKILL_USAGE_PATH = ROOT / "state" / "skill_usage.json"


def record_skill_or_mcp_usage(bucket: str, name: str) -> dict[str, Any]:
    data = {"skills": {}, "mcp": {}}
    if SKILL_USAGE_PATH.exists():
        try:
            loaded = json.loads(SKILL_USAGE_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data["skills"] = loaded.get("skills", {}) if isinstance(loaded.get("skills"), dict) else {}
                data["mcp"] = loaded.get("mcp", {}) if isinstance(loaded.get("mcp"), dict) else {}
        except Exception:
            pass
    entry = data.setdefault(bucket, {}).get(name, {"uses": 0, "last_used": ""})
    entry["uses"] = int(entry.get("uses", 0)) + 1
    entry["last_used"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    data[bucket][name] = entry
    SKILL_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SKILL_USAGE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def assert_safe_public_url(url: str) -> None:
    """SSRF Guard: allow only public HTTP/HTTPS hosts; block localhost & private LAN IPs."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("رابط غير صالح (يُسمح فقط بـ http:// أو https://).")
    host = parsed.hostname.lower()
    if host in ("localhost", "0.0.0.0") or host.endswith(".local"):
        raise ValueError("تم حظر الرابط أمنياً (SSRF Guard: لا يُسمح بالعناوين المحلية).")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"تعذر الوصول للنطاق: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ValueError("تم حظر الرابط أمنياً (SSRF Guard: عنوان IP خاص أو محلي).")


def resolve_skill_dir(scope: str, state: str, name: str) -> Path:
    if scope not in ("global", "workspace"):
        raise ValueError("Invalid scope")
    if state not in ("active", "disabled", "trashed"):
        raise ValueError("Invalid state")
    if not re.match(r"^[a-z0-9][a-z0-9_-]{1,60}$", name):
        raise ValueError(f"Invalid skill name: {name}")
    if state == "active":
        base = GLOBAL_SKILLS_DIR if scope == "global" else WORKSPACE_SKILLS_DIR
    elif state == "disabled":
        base = DISABLED_SKILLS_DIR / scope
    else:
        base = TRASH_SKILLS_DIR / scope
    return base / name


def resolve_safe_path(rel_path: str, allowed_folder: str) -> Path:
    base = (ROOT / allowed_folder).resolve()
    target = (ROOT / rel_path).resolve()
    if not str(target).startswith(str(base)) or not target.exists():
        raise ValueError(f"Invalid path: {rel_path}")
    return target


def sync_static_dashboard() -> dict[str, Any]:
    data = collect_data()
    DASHBOARD_HTML.write_text(render_dashboard_html(data), encoding="utf-8")
    return data


def extract_skill_payload(body: str) -> str:
    marker_match = re.search(
        r"<!--\s*SKILL_CONTENT_START\s*-->(.*?)<!--\s*SKILL_CONTENT_END\s*-->",
        body,
        re.DOTALL,
    )
    if marker_match:
        content = marker_match.group(1).strip()
        fence = re.match(r"^```(?:markdown|md)?\r?\n(.*?)\r?\n```$", content, re.DOTALL)
        return fence.group(1).strip() if fence else content
    return body.strip()


def approve_and_install_proposal(target: Path) -> str:
    text = target.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    skill_name = str(meta.get("skill_name", "")).strip()
    if not re.match(r"^[a-z0-9][a-z0-9_-]{1,60}$", skill_name):
        raise ValueError(f"Invalid skill_name in frontmatter: '{skill_name}'")

    proposal_type = str(meta.get("proposal_type", "new_skill")).strip()
    payload = extract_skill_payload(body)
    skill_dir = GLOBAL_SKILLS_DIR / skill_name
    skill_file = skill_dir / "SKILL.md"

    if proposal_type == "upgrade_skill" and skill_file.exists():
        existing = skill_file.read_text(encoding="utf-8").rstrip()
        skill_file.write_text(existing + "\n\n" + payload + "\n", encoding="utf-8")
        msg = f"تم تحديث المهارة العالمية '{skill_name}' بنجاح!"
    else:
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_file.write_text(payload + "\n", encoding="utf-8")
        msg = f"تم تثبيت المهارة العالمية '{skill_name}' بنجاح!"

    meta["status"] = "approved"
    target.write_text(serialize_markdown(meta, body), encoding="utf-8")
    return msg


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            html_bytes = render_dashboard_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
        elif self.path == "/api/data":
            self.send_json(collect_data())
        elif self.path == "/api/sync/status":
            st_path = ROOT / "state" / "sync_status.json"
            if st_path.exists():
                self.send_json(json.loads(st_path.read_text(encoding="utf-8")))
            else:
                self.send_json({"state": "idle", "step": 0, "total_steps": 5, "message": ""})
        else:
            self.send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        # Strict CSRF / Cross-Origin Protection for local server
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        if origin and origin not in ALLOWED_ORIGINS:
            self.send_json({"error": "Blocked cross-origin request (CSRF Guard)."}, status=403)
            return

        try:
            payload = self.read_json()

            # --- New User Profile & Onboarding Setup Wizard ---
            if self.path == "/api/profile/save":
                cfg = load_accounts()
                li_cfg = load_linkedin_config()
                name = str(payload.get("owner_name", "")).strip()
                handle = str(payload.get("owner_handle", "")).strip()
                tagline = str(payload.get("brand_tagline", "")).strip()
                li_url = str(payload.get("linkedin_url", "")).strip()
                if handle and not handle.startswith("@"):
                    handle = "@" + handle
                if name:
                    cfg["owner_name"] = name
                    li_cfg["owner_name"] = name
                if handle:
                    cfg["owner_handle"] = handle
                if tagline:
                    cfg["brand_tagline"] = tagline
                if li_url:
                    li_cfg["owner_profile_url"] = li_url
                CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                LINKEDIN_CONFIG_PATH.write_text(json.dumps(li_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

                # Optional custom keyword for GitHub / Research
                gh_kw = str(payload.get("github_keyword", "")).strip()
                if gh_kw and SOURCES_PATH.exists():
                    src_cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
                    queries = src_cfg.setdefault("github_queries", [])
                    if not any(q.get("query") == gh_kw for q in queries):
                        queries.insert(0, {"domain": "ai-agents", "label": "Custom Topic", "query": gh_kw})
                        SOURCES_PATH.write_text(json.dumps(src_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": "تم حفظ هويتك وإعداداتك بنجاح!", "data": data})
                return

            # --- Atomic Feed Item State (Star / Read) ---
            if self.path == "/api/items/state":
                item_id = str(payload.get("id", "")).strip()
                if not item_id:
                    raise ValueError("Missing item id")
                st = load_items_state()
                cur = st.get(item_id, {})
                if "starred" in payload:
                    cur["starred"] = bool(payload["starred"])
                if "read" in payload:
                    cur["read"] = bool(payload["read"])
                st[item_id] = cur
                ITEMS_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
                ITEMS_STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            if self.path == "/api/items/bulk_read":
                ids = payload.get("ids", [])
                if not isinstance(ids, list) or not ids:
                    raise ValueError("لا توجد بطاقات لتحديدها")
                st = load_items_state()
                count = 0
                for raw_id in ids[:250]:
                    iid = str(raw_id or "").strip()
                    if not iid:
                        continue
                    cur = st.get(iid, {})
                    cur["read"] = True
                    st[iid] = cur
                    count += 1
                ITEMS_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
                ITEMS_STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "count": count, "data": data})
                return

            # --- Promote Atomic Item -> Draft or Knowledge Base ---
            if self.path == "/api/items/promote":
                dest = str(payload.get("dest", "draft"))
                title = str(payload.get("title", "")).strip()
                summary = str(payload.get("summary", "")).strip()
                deep = str(payload.get("deep", "")).strip()
                url = str(payload.get("url", "")).strip()
                platform = str(payload.get("platform", "x")).strip().lower()
                domain = str(payload.get("domain", "research-nursing")).strip()
                if domain not in ("ai-agents", "research-nursing", "automation"):
                    domain = "research-nursing"
                today = datetime.now().strftime("%Y-%m-%d")
                stamp = datetime.now().strftime("%H%M%S")
                slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:28] or "item"

                if dest == "knowledge":
                    target = (ROOT / "knowledge" / domain / f"{today}-{slug}-{stamp}.md").resolve()
                    target.parent.mkdir(parents=True, exist_ok=True)
                    meta = {"title": title, "date": today, "platform": platform, "domain": domain, "source": url}
                    body = summary + (f"\n\n## تفاصيل أعمق\n{deep}" if deep else "")
                    target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                    msg = "تم حفظ البطاقة في قاعدة المعرفة بنجاح!"
                else:
                    target = (ROOT / "drafts" / f"{today}-{slug}-{stamp}.md").resolve()
                    meta = {
                        "title": f"مسودة حول: {title[:65]}",
                        "date": today,
                        "platform": "linkedin" if platform in ("research", "linkedin") else "x",
                        "domain": domain,
                        "type": "post" if platform in ("research", "linkedin") else "original",
                        "status": "pending",
                        "context": title[:160],
                        "source": url,
                    }
                    body = f"فكرة من رصد اليوم:\n\n{summary}\n\n{url}"
                    target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                    msg = "تم إنشاء مسودة جاهزة في استوديو المسودات!"
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": msg, "data": data})
                return

            # --- Academic Tools: APA 7th / BibTeX + PDF Download ---
            if self.path == "/api/academic/cite":
                q = str(payload.get("query", "")).strip()
                res = resolve_citation(q)
                self.send_json({"ok": True, "citation": res})
                return

            if self.path == "/api/academic/download_pdf":
                pdf_url = str(payload.get("pdf_url", "")).strip()
                assert_safe_public_url(pdf_url)
                title = str(payload.get("title", "paper")).strip()
                res = download_paper_pdf(pdf_url, title)
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": f"تم تحميل الـ PDF بنجاح: {res['filename']} ({res['size_kb']} KB)", "file": res, "data": data})
                return

            # --- Live Multi-Agent LangGraph Sync (Async with Live Progress Polling) ---
            if self.path == "/api/sync/external":
                st_path = ROOT / "state" / "sync_status.json"
                st_path.parent.mkdir(parents=True, exist_ok=True)
                st_path.write_text(
                    json.dumps(
                        {
                            "state": "running",
                            "agent": "🚀 LangGraph Orchestrator",
                            "step": 1,
                            "total_steps": 5,
                            "message": "جاري تشغيل الـ 5 وكلاء المتوازين (LangGraph)...",
                            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

                def _run_bg() -> None:
                    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
                    if not venv_py.exists():
                        venv_py = ROOT / ".venv" / "bin" / "python"
                    py_exe = str(venv_py) if venv_py.exists() else sys.executable
                    graph_script = ROOT / "agents" / "intel_graph.py"
                    cmd = [py_exe, str(graph_script)] if graph_script.exists() else [py_exe, str(SCRIPT_DIR / "fetch_external_intel.py")]
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
                    if proc.returncode != 0:
                        st_path.write_text(
                            json.dumps(
                                {
                                    "state": "error",
                                    "agent": "❌ Error",
                                    "step": 0,
                                    "total_steps": 5,
                                    "message": f"خطأ أثناء التشغيل: {(proc.stderr or proc.stdout).strip()[:280]}",
                                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                },
                                ensure_ascii=False,
                            ),
                            encoding="utf-8",
                        )

                threading.Thread(target=_run_bg, daemon=True).start()
                self.send_json({"ok": True, "started": True, "message": "بدأ تشغيل الوكلاء المتوازين (LangGraph)!"})
                return

            # --- Live AI Rewrite & URL Summarizer ---
            if self.path == "/api/ai/rewrite":
                text = str(payload.get("text", "")).strip()
                style = str(payload.get("style", "short_x")).strip()
                if not text:
                    raise ValueError("النص فارغ")
                base_rules = (
                    "اكتب بالعامية المصرية المهنية الذكية (زي استشاري ومهندس مصري بيتكلم مع زمايله بشكل طبيعي ومباشر بدون تكلّف)، "
                    "مع الحفاظ على كل المصطلحات التقنية والطبية بالإنجليزية زي ما هي (مثل AI Agents, RAG, MCP, FHIR, EHR, Guardrails, LangGraph). "
                    "ممنوع تماماً أي مقدمة مثل 'بالتأكيد' أو 'إليك الصياغة' — أخرج النص النهائي الجاهز للنشر فقط. "
                    "ممنوع تماماً لغة الذكاء الاصطناعي المعلّبة ('في عالم يتسارع'، 'ثورة حقيقية'، 'يفتح آفاقاً جديدة'، 'نقلة نوعية'، 'في الختام'، الإيموجي المبالغ فيها، والهاشتاجات جوه نص الكلام)."
                )
                style_prompts = {
                    "short_x": f"{base_rules}\nالمطلوب: رد أو تغريدة قصيرة وذكية على X (أقل من 240 حرفاً، صفر إيموجي، مباشرة وفي الصميم).",
                    "x_reply": f"{base_rules}\nالمطلوب: رد تفاعلي قصير وذكي على تغريدة في X (أقل من 240 حرفاً، يضيف زاوية عملية أو سؤال ذكي بدون مجاملة فارغة).",
                    "x_post": f"{base_rules}\nالمطلوب: تغريدة أصلية قوية على X (أقل من 270 حرفاً، فكرة واضحة ومباشرة بدون حشو).",
                    "li_comment": f"{base_rules}\nالمطلوب: تعليق مهني طبيعي على منشور LinkedIn (2 إلى 4 سطور، يضيف خبرة عملية أو سؤال يفتح نقاش، بدون رسمية مصطنعة).",
                    "linkedin": f"{base_rules}\nالمطلوب: منشور LinkedIn عملي ومقنع (مقدمة تشد الانتباه من سطرين + 3 نقاط عملية واضحة + سؤال بسيط للنقاش في الآخر، بدون مبالغات AI).",
                    "deep": f"{base_rules}\nالمطلوب: نسخة تحليلية أعمق تقنياً وعلمياً بنفس الأسلوب المصري المهني البسيط والواضح.",
                }
                style_to_lane = {
                    "x_reply": "x_replies",
                    "short_x": "x_posts",
                    "x_post": "x_posts",
                    "li_comment": "li_comments",
                    "linkedin": "li_posts",
                    "deep": "li_posts",
                }
                few_shot = format_few_shot_block(style_to_lane.get(style, "x_posts"), limit=3)
                instr = style_prompts.get(style, style_prompts["short_x"])
                rewritten = call_llm(f"{instr}\n\n{few_shot}النص الأصلي:\n{text}")
                # Strip accidental AI preambles
                rewritten = re.sub(
                    r"^(بالتأكيد[^\n]*\n+|طبعاً[^\n]*\n+|إليك[^\n]*\n+|تفضل[^\n]*\n+|أكيد[^\n]*\n+)+",
                    "",
                    rewritten.strip(),
                ).strip()
                self.send_json({"ok": True, "rewritten": rewritten})
                return

            if self.path == "/api/ai/summarize_url":
                url = str(payload.get("url", "")).strip()
                assert_safe_public_url(url)
                title, page_text = fetch_url_text(url)
                summary = call_llm(
                    f"لخّص هذا المحتوى بالعربي الواضح بنظام الطبقتين:\n"
                    f"1) الفكرة ببساطة في 3 أسطر\n"
                    f"2) أهم النقاط التقنية/العلمية والخطوات العملية (في نقاط مرتبة)\n\n"
                    f"العنوان: {title}\nالرابط: {url}\nالمحتوى:\n{page_text}"
                )
                self.send_json({"ok": True, "title": title, "summary": summary, "url": url})
                return

            # --- Settings & Notifications ---
            if self.path == "/api/settings/save":
                pub = save_settings(payload)
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": "تم حفظ الإعدادات بنجاح!", "settings": pub, "data": data})
                return

            if self.path == "/api/notify/test":
                channel = str(payload.get("channel", "telegram")).strip()
                owner = load_accounts().get("owner_handle", "@your_handle") or "@your_handle"
                msg_text = str(payload.get("message", "")).strip() or (
                    f"🚀 رسالة اختبار من Command Center v5 ({owner})\n"
                    f"الوقت: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
                    f"التنبيهات مفعّلة وتعمل بنجاح!"
                )
                res_msg = send_email("Command Center v5 — Test Brief", msg_text) if channel == "email" else send_telegram(msg_text)
                self.send_json({"ok": True, "message": res_msg})
                return

            # --- Growth Metrics Log ---
            if self.path == "/api/growth/log":
                gm = load_growth_metrics()
                platform = str(payload.get("platform", "x")).strip().lower()
                if payload.get("entry_type") == "post":
                    gm.setdefault("posts", []).insert(
                        0,
                        {
                            "date": datetime.now().strftime("%Y-%m-%d"),
                            "platform": platform,
                            "title": str(payload.get("title", "")).strip(),
                            "url": str(payload.get("url", "")).strip(),
                            "views": int(payload.get("views", 0) or 0),
                            "likes": int(payload.get("likes", 0) or 0),
                            "comments": int(payload.get("comments", 0) or 0),
                        },
                    )
                else:
                    gm.setdefault("snapshots", []).insert(
                        0,
                        {
                            "date": datetime.now().strftime("%Y-%m-%d"),
                            "platform": platform,
                            "followers": int(payload.get("followers", 0) or 0),
                            "following": int(payload.get("following", 0) or 0),
                            "note": str(payload.get("note", "")).strip(),
                        },
                    )
                GROWTH_METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
                GROWTH_METRICS_PATH.write_text(json.dumps(gm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": "تم حفظ بيانات النمو بنجاح!", "data": data})
                return

            # --- Drafts ---
            if self.path == "/api/drafts/create":
                title = str(payload.get("title", "")).strip()
                body = str(payload.get("body", "")).strip()
                if not title or not body:
                    raise ValueError("العنوان ونص المسودة مطلوبان")
                platform = str(payload.get("platform", "x")).strip().lower()
                if platform not in ("x", "linkedin", "general"):
                    platform = "general"
                dtype = str(payload.get("type", "original")).strip().lower()
                domain = str(payload.get("domain", "research-nursing")).strip()
                today = datetime.now().strftime("%Y-%m-%d")
                stamp = datetime.now().strftime("%H%M%S")
                slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "note"
                filename = f"{today}-{platform}-{slug}-{stamp}.md"
                target = (ROOT / "drafts" / filename).resolve()
                meta = {"title": title, "date": today, "platform": platform, "domain": domain, "type": dtype, "status": "pending"}
                if str(payload.get("context", "")).strip():
                    meta["context"] = str(payload.get("context", "")).strip()
                if str(payload.get("source", "")).strip():
                    meta["source"] = str(payload.get("source", "")).strip()
                target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            if self.path == "/api/drafts/update":
                target = resolve_safe_path(payload["path"], "drafts")
                meta, body = parse_frontmatter(target.read_text(encoding="utf-8"))
                old_status = str(meta.get("status", "pending"))
                was_edited = "body" in payload and str(payload["body"]).strip() != body.strip()
                if "status" in payload:
                    if payload["status"] not in ("pending", "approved", "posted", "discarded"):
                        raise ValueError("Invalid status")
                    meta["status"] = payload["status"]
                if "body" in payload:
                    body = str(payload["body"])
                new_status = str(meta.get("status", "pending"))
                if new_status == "posted" and old_status != "posted":
                    meta["posted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                    # Log published item into local growth_metrics.json
                    gm = json.loads(GROWTH_PATH.read_text(encoding="utf-8")) if GROWTH_PATH.exists() else {}
                    pub_log = gm.get("published_log", [])
                    if not any(x.get("path") == payload["path"] for x in pub_log):
                        pub_log.insert(0, {
                            "path": payload["path"],
                            "title": str(meta.get("title", ""))[:90],
                            "platform": str(meta.get("platform", "x")),
                            "type": str(meta.get("type", "original")),
                            "posted_at": meta["posted_at"],
                        })
                        gm["published_log"] = pub_log[:100]
                        GROWTH_PATH.parent.mkdir(parents=True, exist_ok=True)
                        GROWTH_PATH.write_text(json.dumps(gm, ensure_ascii=False, indent=2), encoding="utf-8")
                target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                learned = False
                if was_edited or new_status in ("approved", "posted"):
                    record_style_example(
                        path=payload["path"],
                        platform=str(meta.get("platform", "x")),
                        draft_type=str(meta.get("type", "")),
                        text=body,
                        title=str(meta.get("title", "")),
                        was_edited=was_edited,
                        status=new_status,
                    )
                    learned = True
                data = sync_static_dashboard()
                self.send_json({"ok": True, "learned": learned, "data": data})
                return

            if self.path == "/api/style-memory/clear":
                clear_style_memory()
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            # --- Inbox ---
            if self.path == "/api/inbox/update":
                target = resolve_safe_path(payload["path"], "inbox")
                meta, body = parse_frontmatter(target.read_text(encoding="utf-8"))
                status = payload.get("status", "")
                if status not in ("open", "done", "archived"):
                    raise ValueError("Invalid inbox status")
                meta["status"] = status
                target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            # --- Proposals ---
            if self.path == "/api/proposals/action":
                target = resolve_safe_path(payload["path"], "skill-proposals")
                action = payload.get("action")
                if action == "approve":
                    msg = approve_and_install_proposal(target)
                elif action == "reject":
                    meta, body = parse_frontmatter(target.read_text(encoding="utf-8"))
                    meta["status"] = "rejected"
                    target.write_text(serialize_markdown(meta, body), encoding="utf-8")
                    msg = "تم رفض المقترح وأرشفته."
                else:
                    raise ValueError("Unknown action")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": msg, "data": data})
                return

            # --- Accounts & Muted ---
            if self.path == "/api/accounts/add":
                cfg = load_accounts()
                domain = payload.get("domain", "")
                if domain not in cfg.get("domains", {}):
                    raise ValueError("Invalid domain")
                handle = str(payload.get("handle", "")).strip()
                if not handle:
                    raise ValueError("Handle is required")
                if not handle.startswith("@"):
                    handle = "@" + handle
                accounts = cfg["domains"][domain].setdefault("accounts", [])
                if any(a.get("handle", "").lower() == handle.lower() for a in accounts):
                    raise ValueError("الحساب موجود بالفعل في هذا المجال")
                accounts.append({
                    "handle": handle,
                    "name": str(payload.get("name", "")).strip() or handle.lstrip("@"),
                    "priority": payload.get("priority", "medium"),
                    "note": str(payload.get("note", "")).strip(),
                })
                CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            if self.path == "/api/accounts/remove":
                cfg = load_accounts()
                domain = payload.get("domain", "")
                handle = str(payload.get("handle", "")).strip().lower()
                if domain in cfg.get("domains", {}):
                    cfg["domains"][domain]["accounts"] = [
                        a for a in cfg["domains"][domain].get("accounts", [])
                        if a.get("handle", "").lower() != handle
                    ]
                    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            if self.path == "/api/muted/add":
                cfg = load_accounts()
                handle = str(payload.get("handle", "")).strip()
                if not handle:
                    raise ValueError("Handle is required")
                if not handle.startswith("@"):
                    handle = "@" + handle
                muted = cfg.setdefault("muted_accounts", [])
                if not any(m.get("handle", "").lower() == handle.lower() for m in muted):
                    muted.append({"handle": handle, "reason": str(payload.get("reason", "")).strip()})
                    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            if self.path == "/api/muted/remove":
                cfg = load_accounts()
                handle = str(payload.get("handle", "")).strip().lower()
                cfg["muted_accounts"] = [m for m in cfg.get("muted_accounts", []) if m.get("handle", "").lower() != handle]
                CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "data": data})
                return

            # --- Skills Manager ---
            if self.path == "/api/skills/save":
                target_dir = resolve_skill_dir(str(payload.get("scope", "")), str(payload.get("state", "")), str(payload.get("name", "")))
                skill_md = target_dir / "SKILL.md"
                if not skill_md.exists():
                    raise ValueError("SKILL.md not found")
                skill_md.write_text(str(payload.get("content", "")), encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": f"تم حفظ تعديلات '{target_dir.name}' بنجاح!", "data": data})
                return

            if self.path == "/api/skills/action":
                scope = str(payload.get("scope", ""))
                state = str(payload.get("state", ""))
                name = str(payload.get("name", ""))
                action = str(payload.get("action", ""))
                src = resolve_skill_dir(scope, state, name)
                if not src.exists():
                    raise ValueError(f"Skill folder not found: {name}")
                if action == "disable":
                    dst = resolve_skill_dir(scope, "disabled", name)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.exists():
                        shutil.rmtree(dst)
                    shutil.move(str(src), str(dst))
                    msg = f"تم تعطيل المهارة '{name}' مؤقتاً."
                elif action in ("enable", "restore"):
                    dst = resolve_skill_dir(scope, "active", name)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.exists():
                        shutil.rmtree(dst)
                    shutil.move(str(src), str(dst))
                    msg = f"تمت إعادة تفعيل المهارة '{name}' بنجاح!"
                elif action == "trash":
                    dst = resolve_skill_dir(scope, "trashed", name)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if dst.exists():
                        shutil.rmtree(dst)
                    shutil.move(str(src), str(dst))
                    msg = f"تم نقل المهارة '{name}' إلى سلة المهملات."
                elif action == "purge" and state == "trashed":
                    shutil.rmtree(src)
                    msg = f"تم الحذف النهائي للمهارة '{name}'."
                else:
                    raise ValueError(f"Unsupported skill action: {action}")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "message": msg, "data": data})
                return

            # --- Live Skill Runner & Live MCP Tool Tester ---
            if self.path == "/api/skills/run":
                scope = str(payload.get("scope", "global"))
                state = str(payload.get("state", "active"))
                name = str(payload.get("name", "")).strip()
                user_input = str(payload.get("input", "")).strip()
                if not name or not user_input:
                    raise ValueError("يرجى اختيار المهارة وإدخال النص المطلوب تطبيق المهارة عليه.")
                target_dir = resolve_skill_dir(scope, state, name)
                skill_md = target_dir / "SKILL.md"
                if not skill_md.exists():
                    raise ValueError(f"لم يتم العثور على SKILL.md للمهارة '{name}'")
                sys_prompt = skill_md.read_text(encoding="utf-8")[:12000]
                output = call_llm(
                    f"طبّق قواعد المهارة بدقة على المدخل التالي وقدّم نتيجة عملية مباشرة ومنظمة بدون مقدمات فارغة:\n\n{user_input}",
                    system_instruction=sys_prompt,
                )
                record_skill_or_mcp_usage("skills", name)
                data = sync_static_dashboard()
                self.send_json({"ok": True, "skill": name, "output": output, "data": data})
                return

            if self.path == "/api/skills/save_output":
                dest = str(payload.get("dest", "knowledge")).strip()
                title = str(payload.get("title", "نتيجة تشغيل مهارة")).strip()
                body = str(payload.get("body", "")).strip()
                skill_name = str(payload.get("skill", "")).strip()
                if not body:
                    raise ValueError("لا يوجد نص للحفظ.")
                today = datetime.now().strftime("%Y-%m-%d")
                stamp = datetime.now().strftime("%H%M%S")
                slug = re.sub(r"[^a-z0-9]+", "-", skill_name.lower()).strip("-")[:24] or "skill-out"
                if dest == "draft":
                    out_file = ROOT / "drafts" / f"{today}-skill-{slug}-{stamp}.md"
                    meta = {
                        "title": title,
                        "date": today,
                        "platform": "linkedin",
                        "domain": "research-nursing",
                        "type": "post",
                        "status": "pending",
                        "context": f"ناتج تشغيل المهارة: {skill_name}",
                    }
                else:
                    out_file = ROOT / "knowledge" / f"{today}-skill-{slug}-{stamp}.md"
                    meta = {
                        "title": title,
                        "date": today,
                        "domains": ["ai-agents", "research-nursing"],
                        "tags": [skill_name or "skill-output"],
                    }
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_text(serialize_markdown(meta, body), encoding="utf-8")
                data = sync_static_dashboard()
                self.send_json({"ok": True, "path": str(out_file.relative_to(ROOT)).replace("\\", "/"), "data": data})
                return

            if self.path == "/api/mcp/test":
                tool = str(payload.get("tool", "")).strip()
                arg = str(payload.get("arg", "")).strip()
                t0 = time.perf_counter()
                agents_dir = str(ROOT / "agents")
                if agents_dir not in sys.path:
                    sys.path.insert(0, agents_dir)
                import mcp_server as cc_mcp  # type: ignore
                if tool == "search_smart_feed":
                    res = cc_mcp.search_smart_feed(query=arg, limit=5)
                elif tool == "search_knowledge":
                    res = cc_mcp.search_knowledge(query=arg)
                elif tool == "get_growth_summary":
                    res = cc_mcp.get_growth_summary()
                elif tool == "resolve_apa_citation":
                    if not arg:
                        raise ValueError("أدخل DOI أو PMID أو arXiv ID لاختبار أداة التوثيق.")
                    res = cc_mcp.resolve_apa_citation(identifier=arg)
                else:
                    raise ValueError(f"أداة غير مدعومة للاختبار السريع: {tool}")
                latency_ms = int((time.perf_counter() - t0) * 1000)
                record_skill_or_mcp_usage("mcp", tool)
                data = sync_static_dashboard()
                self.send_json({"ok": True, "tool": tool, "latency_ms": latency_ms, "result": res, "data": data})
                return

            self.send_json({"error": "Not found"}, status=404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=400)


def main() -> None:
    sync_static_dashboard()
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    print(f"Command Center v5 running at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
