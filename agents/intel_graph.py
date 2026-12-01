#!/usr/bin/env python3
r"""
5-Agent Parallel Intelligence Pipeline built on LangGraph (StateGraph) + httpx.

Graph Topology:
  START -> [research_scout, tech_scout] (parallel fan-out)
        -> rank_and_dedup (fan-in + seen_urls dedup)
        -> arabic_deep_writer (Smart-Batched Gemini/Ollama 2-Layer Deep Cards)
        -> drafts_and_publish (Drafts Studio + seen_urls + Dashboard rebuild)
        -> END
"""

from __future__ import annotations

import asyncio
import json
import operator
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from ai_and_notify import call_llm  # noqa: E402
from build_dashboard import main as rebuild_dashboard, serialize_markdown  # noqa: E402
from style_memory import format_few_shot_block  # noqa: E402

SOURCES_PATH = ROOT / "config" / "sources.json"
SEEN_URLS_PATH = ROOT / "state" / "seen_urls.json"
SYNC_STATUS_PATH = ROOT / "state" / "sync_status.json"
UA = "PersonalAICommandCenter-LangGraph/6.0"


def write_status(
    state: str,
    agent: str,
    step: int,
    total_steps: int,
    message: str,
    new_cards: int = 0,
    new_drafts: int = 0,
    error: str = "",
) -> None:
    SYNC_STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "state": state,
        "agent": agent,
        "step": step,
        "total_steps": total_steps,
        "message": message,
        "new_cards": new_cards,
        "new_drafts": new_drafts,
        "error": error,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    SYNC_STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_seen_urls() -> set[str]:
    if not SEEN_URLS_PATH.exists():
        return set()
    try:
        return {str(u).strip() for u in json.loads(SEEN_URLS_PATH.read_text(encoding="utf-8")).get("urls", [])}
    except Exception:
        return set()


def save_seen_urls(urls: set[str]) -> None:
    SEEN_URLS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEEN_URLS_PATH.write_text(
        json.dumps(
            {"version": 1, "last_updated": datetime.now().strftime("%Y-%m-%d"), "urls": sorted(urls)},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


class IntelState(TypedDict):
    max_per_track: int
    raw_research: Annotated[list[dict[str, Any]], operator.add]
    raw_tech: Annotated[list[dict[str, Any]], operator.add]
    selected_research: list[dict[str, Any]]
    selected_tech: list[dict[str, Any]]
    research_digest_path: str
    tech_digest_path: str
    new_cards_count: int
    new_drafts_count: int
    summary_log: str


# --- Async Parallel Fetchers (httpx) ---

async def _fetch_research_async(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=20.0, follow_redirects=True) as client:
        tasks = []

        # EuropePMC / PubMed
        for q in cfg.get("europepmc_queries", []):
            url = (
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
                f"?query={urllib.parse.quote(q['query'])}&resultType=core&pageSize=8&sort=P_PDATE_D%20desc&format=json"
            )
            tasks.append(("epmc", q, client.get(url)))

        # arXiv
        for q in cfg.get("arxiv_queries", []):
            url = f"http://export.arxiv.org/api/query?search_query={urllib.parse.quote(q['query'])}&sortBy=submittedDate&sortOrder=descending&max_results=6"
            tasks.append(("arxiv", q, client.get(url)))

        responses = await asyncio.gather(*(t[2] for t in tasks), return_exceptions=True)

        for (kind, q, _), resp in zip(tasks, responses):
            if isinstance(resp, Exception) or getattr(resp, "status_code", 500) >= 400:
                continue
            try:
                if kind == "epmc":
                    data = resp.json()
                    for it in data.get("resultList", {}).get("result", []):
                        pmid = it.get("pmid", "")
                        doi = it.get("doi", "")
                        link = (
                            f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                            if pmid
                            else (f"https://doi.org/{doi}" if doi else "")
                        )
                        abstract = str(it.get("abstractText", "")).strip()
                        if not link or not abstract:
                            continue
                        items.append({
                            "channel": "pubmed",
                            "domain": q.get("domain", "research-nursing"),
                            "title": str(it.get("title", "")).strip(),
                            "meta": f"{it.get('journalTitle') or 'PubMed'} ({it.get('pubYear','')}) | PMID: {pmid or 'N/A'} | DOI: {doi or 'N/A'}",
                            "url": link,
                            "score": 10 + int(it.get("citedByCount", 0) or 0),
                            "snippet": re.sub(r"<[^>]+>", " ", abstract)[:1200],
                        })
                elif kind == "arxiv":
                    ns = {"atom": "http://www.w3.org/2005/Atom"}
                    root = ET.fromstring(resp.text)
                    for entry in root.findall("atom:entry", ns):
                        link = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
                        title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
                        summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split())
                        pub = (entry.findtext("atom:published", default="", namespaces=ns) or "")[:10]
                        if not link or not title:
                            continue
                        items.append({
                            "channel": "arxiv",
                            "domain": q.get("domain", "ai-agents"),
                            "title": title,
                            "meta": f"arXiv ({pub})",
                            "url": link,
                            "score": 12,
                            "snippet": summary[:1200],
                        })
            except Exception:
                continue
    return items


async def _fetch_tech_async(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=20.0, follow_redirects=True) as client:
        tasks = []
        for q in cfg.get("github_queries", []):
            url = f"https://api.github.com/search/repositories?q={urllib.parse.quote(q['query'])}&sort=updated&order=desc&per_page=6"
            tasks.append(("gh", q, client.get(url)))
        for q in cfg.get("hn_queries", []):
            url = f"https://hn.algolia.com/api/v1/search_by_date?query={urllib.parse.quote(q['query'])}&tags=story&numericFilters=points>25&hitsPerPage=6"
            tasks.append(("hn", q, client.get(url)))
        for f in cfg.get("rss_feeds", []):
            tasks.append(("rss", f, client.get(f["url"])))

        responses = await asyncio.gather(*(t[2] for t in tasks), return_exceptions=True)

        for (kind, q, _), resp in zip(tasks, responses):
            if isinstance(resp, Exception) or getattr(resp, "status_code", 500) >= 400:
                continue
            try:
                if kind == "gh":
                    for r in resp.json().get("items", []):
                        url = r.get("html_url", "")
                        if not url:
                            continue
                        stars = int(r.get("stargazers_count", 0) or 0)
                        items.append({
                            "channel": "github",
                            "domain": q.get("domain", "ai-agents"),
                            "title": f"{r.get('full_name', '')} ({stars}⭐)",
                            "meta": f"GitHub | {r.get('language') or 'Multi'} | License: {(r.get('license') or {}).get('spdx_id', 'N/A')} | Updated: {(r.get('pushed_at') or '')[:10]}",
                            "url": url,
                            "score": min(stars // 20, 50) + 10,
                            "snippet": str(r.get("description") or "")[:900],
                        })
                elif kind == "hn":
                    for h in resp.json().get("hits", []):
                        url = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
                        pts = int(h.get("points", 0) or 0)
                        items.append({
                            "channel": "hackernews",
                            "domain": q.get("domain", "ai-agents"),
                            "title": str(h.get("title", "")).strip(),
                            "meta": f"Hacker News ({pts} pts, {h.get('num_comments', 0)} comments)",
                            "url": url,
                            "score": min(pts // 10, 40) + 8,
                            "snippet": f"HN Discussion: https://news.ycombinator.com/item?id={h.get('objectID')}",
                        })
                elif kind == "rss":
                    ns = {"atom": "http://www.w3.org/2005/Atom"}
                    root = ET.fromstring(resp.text)
                    for entry in root.findall("atom:entry", ns)[:5]:
                        link_el = entry.find("atom:link", ns)
                        url = link_el.attrib.get("href", "") if link_el is not None else ""
                        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                        summ = re.sub(r"<[^>]+>", " ", entry.findtext("atom:summary", default="", namespaces=ns) or "")
                        if not url or not title:
                            continue
                        items.append({
                            "channel": "blog",
                            "domain": q.get("domain", "ai-agents"),
                            "title": title,
                            "meta": f"{q.get('name', 'Engineering Blog')}",
                            "url": url,
                            "score": 15,
                            "snippet": re.sub(r"\s+", " ", summ).strip()[:900],
                        })
            except Exception:
                continue
    return items


# --- LangGraph Agent Nodes ---

def research_scout_node(state: IntelState) -> dict[str, Any]:
    write_status("running", "🔬 Research Scout Agent", 1, 5, "جاري سحب أحدث أبحاث PubMed و EuropePMC و arXiv بالتوازي...")
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8")) if SOURCES_PATH.exists() else {}
    raw = asyncio.run(_fetch_research_async(cfg))
    return {"raw_research": raw}


def tech_scout_node(state: IntelState) -> dict[str, Any]:
    write_status("running", "💻 GitHub & Tech Scout Agent", 2, 5, "جاري سحب أحدث مستودعات GitHub ونقاشات Hacker News والمدونات بالتوازي...")
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8")) if SOURCES_PATH.exists() else {}
    raw = asyncio.run(_fetch_tech_async(cfg))
    return {"raw_tech": raw}


def rank_and_dedup_node(state: IntelState) -> dict[str, Any]:
    write_status("running", "🧹 Ranker & Deduplicator Agent", 3, 5, "جاري تصفية المكرر وترتيب أقوى العناصر الجديدة...")
    seen = load_seen_urls()
    cap = int(state.get("max_per_track", 5) or 5)

    def pick_fresh(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        fresh: list[dict[str, Any]] = []
        local_seen: set[str] = set()
        for it in sorted(items, key=lambda x: x.get("score", 0), reverse=True):
            u = it.get("url", "").strip()
            if not u or u in seen or u in local_seen:
                continue
            local_seen.add(u)
            fresh.append(it)
            if len(fresh) >= cap:
                break
        return fresh

    sel_r = pick_fresh(state.get("raw_research", []))
    sel_t = pick_fresh(state.get("raw_tech", []))
    return {"selected_research": sel_r, "selected_tech": sel_t}


def _format_cards_fallback(items: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, it in enumerate(items, 1):
        blocks.append(
            f"### {idx}. {it['title']}\n"
            f"- **المصدر:** {it['meta']} ([رابط المصدر]({it['url']}))\n"
            f"- **الفكرة ببساطة:** {it['snippet'][:280]}...\n"
            f":::deep 📖 التفاصيل الكاملة والملخص الأصلي\n"
            f"- **الرابط:** {it['url']}\n"
            f"- **الملخص:** {it['snippet']}\n"
            f":::"
        )
    return "\n\n---\n\n".join(blocks)


def _write_two_layer_batch(items: list[dict[str, Any]], track_label: str) -> str:
    if not items:
        return ""
    raw_input = json.dumps(items, ensure_ascii=False, indent=2)
    prompt = (
        f"أنت محرر علمي وتقني خبير. حوّل العناصر التالية ({track_label}) إلى بطاقات Markdown عربية واضحة بنظام الطبقتين.\n"
        "قواعد صارمة:\n"
        "1. لكل عنصر اكتب عنواناً يبدأ بـ `### 1. ...` (عنوان عربي جذاب + اسم الأداة/الورقة بالإنجليزي).\n"
        "2. تحته سطر `- **المصدر:** ... ([رابط المصدر](URL))` (استخدم الرابط الدقيق كما هو).\n"
        "3. تحته `- **الفكرة ببساطة:**` جملتان بعربي سلس وواضح بدون حشو مصطلحات.\n"
        "4. تحته بلوك التفاصيل القابل للفتح بالضبط بهذه الصيغة:\n"
        ":::deep 📖 التقرير التفصيلي والأرقام وخطوات التطبيق\n"
        "- نقاط تفصيلية دسمة (الأرقام، المنهجية أو المعمارية، وكيف يستفيد المستخدم عملياً)\n"
        ":::\n"
        "5. افصل بين كل عنصر وآخر بـ `---`. أخرج الـ Markdown فقط بدون مقدمات.\n\n"
        f"العناصر:\n{raw_input}"
    )
    try:
        return call_llm(prompt)
    except Exception:
        return _format_cards_fallback(items)


def arabic_deep_writer_node(state: IntelState) -> dict[str, Any]:
    sel_r = state.get("selected_research", [])
    sel_t = state.get("selected_tech", [])
    total = len(sel_r) + len(sel_t)
    if total == 0:
        write_status("running", "✍️ Arabic Deep Writer Agent", 4, 5, "لا توجد عناصر جديدة غير مؤرشفة حالياً.")
        return {"research_digest_path": "", "tech_digest_path": "", "new_cards_count": 0}

    write_status("running", "✍️ Arabic Deep Writer Agent", 4, 5, f"جاري صياغة {total} بطاقة عميقة بنظام الطبقتين عبر Gemini...")
    today = datetime.now().strftime("%Y-%m-%d")
    stamp = datetime.now().strftime("%H%M")
    r_path_str = ""
    t_path_str = ""

    if sel_r:
        md_r = _write_two_layer_batch(sel_r, "أبحاث PubMed و arXiv")
        r_file = ROOT / "digests" / f"{today}-{stamp}-auto-research.md"
        meta = {
            "title": f"تحديث LangGraph التلقائي (أبحاث علمية) — {today} ({len(sel_r)} أبحاث جديدة)",
            "date": today,
            "platform": "research",
            "domains": ["research-nursing", "ai-agents"],
        }
        r_file.write_text(serialize_markdown(meta, md_r), encoding="utf-8")
        r_path_str = str(r_file)

    if sel_t:
        md_t = _write_two_layer_batch(sel_t, "مشاريع GitHub ونقاشات تقنية")
        t_file = ROOT / "digests" / f"{today}-{stamp}-auto-tech.md"
        meta = {
            "title": f"تحديث LangGraph التلقائي (GitHub & Tech) — {today} ({len(sel_t)} عناصر جديدة)",
            "date": today,
            "platform": "tech",
            "domains": ["ai-agents", "automation", "research-nursing"],
        }
        t_file.write_text(serialize_markdown(meta, md_t), encoding="utf-8")
        t_path_str = str(t_file)

    return {"research_digest_path": r_path_str, "tech_digest_path": t_path_str, "new_cards_count": total}


def drafts_and_publish_node(state: IntelState) -> dict[str, Any]:
    sel_r = state.get("selected_research", [])
    sel_t = state.get("selected_tech", [])
    all_new = sel_r + sel_t
    new_drafts = 0

    write_status("running", "🚀 Drafts & Publisher Agent", 5, 5, "جاري توليد مسودات محتوى وتحديث ذاكرة منع التكرار ولوحة التحكم...")

    if all_new:
        # Update seen_urls.json immediately so next run only gets brand-new items
        seen = load_seen_urls()
        for it in all_new:
            if it.get("url"):
                seen.add(it["url"])
        save_seen_urls(seen)

        # Generate 1 crisp Egyptian Arabic LinkedIn/X draft from the top newly discovered item
        top = all_new[0]
        today = datetime.now().strftime("%Y-%m-%d")
        stamp = datetime.now().strftime("%H%M%S")
        target_platform = "linkedin" if top.get("channel") in ("pubmed", "arxiv") else "x"
        target_type = "post" if target_platform == "linkedin" else "original"
        few_shot = format_few_shot_block("li_posts" if target_platform == "linkedin" else "x_posts", limit=3)
        try:
            draft_body = call_llm(
                "اكتب مسودة منشور بالعامية المصرية المهنية الذكية (زي استشاري ومهندس مصري بيتكلم مع زمايله بشكل طبيعي ومباشر) مع الحفاظ على كل المصطلحات التقنية والطبية بالإنجليزية زي ما هي (مثل RAG, AI Agents, MCP, FHIR, EHR, Guardrails).\n"
                "قواعد صارمة جداً (Zero AI Slop):\n"
                "- ابدأ بالوسم <!-- VARIANT_SHORT --> فوراً بدون أي مقدمة (ممنوع تماماً تكتب 'بالتأكيد' أو 'إليك المسودة' أو 'نسخة X').\n"
                "- ممنوع عبارات الذكاء الاصطناعي المعلّبة: 'في عالم يتسارع'، 'ثورة حقيقية'، 'يفتح آفاقاً جديدة'، 'نقلة نوعية'، 'ورقتنا الجديدة'، 'في الختام'.\n"
                "- اتكلم عن الورقة أو الأداة بصيغة قارئ/خبير بينقل الفائدة العملية ('ورقة جديدة...' أو 'أداة لطيفة شفتها النهارده...') مش كأنك مؤلفها.\n"
                "- ممنوع الإيموجي الكتير (صفر في النسخة القصيرة، وبالكتير 1 في الطويلة) وممنوع هاشتاجات جوه نص الكلام.\n\n"
                f"{few_shot}"
                "الصيغة المطلوبة بالظبط:\n"
                "<!-- VARIANT_SHORT -->\n(تغريدة قصيرة ومركّزة أقل من 240 حرف بالعامية المصرية المهنية + المصطلحات الإنجليزية)\n<!-- END_VARIANT_SHORT -->\n\n"
                "<!-- VARIANT_DEEP -->\n(منشور عملي من 4-6 سطور بالعامية المصرية المهنية فيه الزتونة + ليه الموضوع يهمنا عملياً + سؤال بسيط للنقاش)\n<!-- END_VARIANT_DEEP -->\n\n"
                f"العنوان: {top['title']}\nالمصدر: {top['url']}\nالملخص: {top['snippet'][:750]}"
            )
            # Strip any accidental AI preamble before <!-- VARIANT_SHORT -->
            idx_v = draft_body.find("<!-- VARIANT_SHORT -->")
            if idx_v > 0:
                draft_body = draft_body[idx_v:].strip()
            slug = re.sub(r"[^a-z0-9]+", "-", top["title"].lower()).strip("-")[:26] or "auto"
            d_file = ROOT / "drafts" / f"{today}-auto-{slug}-{stamp}.md"
            meta = {
                "title": f"مقترح {'LinkedIn' if target_platform == 'linkedin' else 'X'}: {top['title'][:60]}",
                "date": today,
                "platform": target_platform,
                "domain": top.get("domain", "ai-agents"),
                "type": target_type,
                "status": "pending",
                "context": top["title"][:150],
                "source": top["url"],
            }
            d_file.write_text(serialize_markdown(meta, draft_body), encoding="utf-8")
            new_drafts = 1
        except Exception:
            pass

    # Rebuild static dashboard HTML
    rebuild_dashboard()

    msg = (
        f"اكتمل التحديث الذكي بنجاح! تمت إضافة {len(all_new)} بطاقة جديدة و{new_drafts} مسودة."
        if all_new
        else "كل الأخبار والأبحاث محدثة بالكامل — لا توجد روابط جديدة غير مؤرشفة الآن."
    )
    write_status("done", "✅ Pipeline Complete", 5, 5, msg, new_cards=len(all_new), new_drafts=new_drafts)
    return {"new_drafts_count": new_drafts, "summary_log": msg}


def build_intel_graph():
    g = StateGraph(IntelState)
    g.add_node("research_scout", research_scout_node)
    g.add_node("tech_scout", tech_scout_node)
    g.add_node("rank_and_dedup", rank_and_dedup_node)
    g.add_node("arabic_deep_writer", arabic_deep_writer_node)
    g.add_node("drafts_and_publish", drafts_and_publish_node)

    # Parallel fan-out from START -> both scouts -> fan-in to rank_and_dedup
    g.add_edge(START, "research_scout")
    g.add_edge(START, "tech_scout")
    g.add_edge("research_scout", "rank_and_dedup")
    g.add_edge("tech_scout", "rank_and_dedup")
    g.add_edge("rank_and_dedup", "arabic_deep_writer")
    g.add_edge("arabic_deep_writer", "drafts_and_publish")
    g.add_edge("drafts_and_publish", END)
    return g.compile()


def run_pipeline(max_per_track: int = 4) -> dict[str, Any]:
    try:
        app = build_intel_graph()
        result = app.invoke({
            "max_per_track": max_per_track,
            "raw_research": [],
            "raw_tech": [],
            "selected_research": [],
            "selected_tech": [],
            "research_digest_path": "",
            "tech_digest_path": "",
            "new_cards_count": 0,
            "new_drafts_count": 0,
            "summary_log": "",
        })
        return {
            "ok": True,
            "new_cards": result.get("new_cards_count", 0),
            "new_drafts": result.get("new_drafts_count", 0),
            "message": result.get("summary_log", ""),
        }
    except Exception as exc:
        write_status("error", "❌ Pipeline Error", 0, 5, f"حدث خطأ: {exc}", error=str(exc))
        raise


if __name__ == "__main__":
    out = run_pipeline(max_per_track=4)
    print(json.dumps(out, ensure_ascii=False))
