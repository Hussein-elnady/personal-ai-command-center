#!/usr/bin/env python3
r"""
Official FastMCP Server for Personal AI Command Center v6.
Exposes 6 standardized MCP tools so Antigravity, Claude, or any MCP client
can orchestrate the LangGraph pipeline, search Smart Feed & Knowledge Base,
resolve APA 7th citations, create human-in-the-loop drafts, and read growth stats.

Run over stdio:
  .venv/Scripts/python.exe agents/mcp_server.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
for p in (str(ROOT), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from academic_tools import resolve_citation  # noqa: E402
from agents.intel_graph import run_pipeline  # noqa: E402
from build_dashboard import collect_data, main as rebuild_dashboard, serialize_markdown  # noqa: E402

mcp = FastMCP("personal-ai-command-center")


@mcp.tool()
def run_intel_pipeline(max_per_track: int = 4) -> dict[str, Any]:
    """Run the 5-agent parallel LangGraph intelligence pipeline (PubMed/arXiv + GitHub/HN/RSS -> Arabic 2-Layer Cards + Drafts + Dashboard rebuild)."""
    return run_pipeline(max_per_track=max(1, min(max_per_track, 8)))


@mcp.tool()
def search_smart_feed(query: str = "", unread_only: bool = True, limit: int = 10) -> list[dict[str, Any]]:
    """Search Atomic Smart Feed cards across all channels (X, LinkedIn, PubMed, arXiv, GitHub, Gmail)."""
    data = collect_data()
    q = query.strip().lower()
    out = []
    for it in data.get("atomic_items", []):
        if unread_only and it.get("read"):
            continue
        if q and q not in f"{it.get('title','')} {it.get('summary_md','')} {it.get('deep_md','')}".lower():
            continue
        out.append({
            "id": it["id"],
            "title": it["title"],
            "date": it["date"],
            "platform": it["platform"],
            "url": it["url"],
            "starred": it["starred"],
            "summary": it["summary_md"][:400],
        })
        if len(out) >= limit:
            break
    return out


@mcp.tool()
def search_knowledge(query: str = "", limit: int = 10) -> list[dict[str, Any]]:
    """Search curated Second Brain notes inside knowledge/."""
    data = collect_data()
    q = query.strip().lower()
    out = []
    for it in data.get("knowledge", []):
        if q and q not in f"{it.get('title','')} {it.get('body','')}".lower():
            continue
        out.append({"title": it["title"], "domain": it["domain"], "date": it["date"], "path": it["path"], "excerpt": it["body"][:500]})
        if len(out) >= limit:
            break
    return out


@mcp.tool()
def resolve_apa_citation(query_or_url: str) -> dict[str, Any]:
    """Resolve a PubMed PMID, arXiv ID, or DOI into exact APA 7th citation, BibTeX, and Open-Access PDF URL."""
    return resolve_citation(query_or_url)


@mcp.tool()
def create_draft(
    title: str,
    body: str,
    platform: str = "x",
    domain: str = "research-nursing",
    context: str = "",
    source: str = "",
) -> dict[str, Any]:
    """Create a new human-in-the-loop draft (status: pending, NEVER auto-posted) and rebuild the dashboard."""
    plat = platform.lower() if platform.lower() in ("x", "linkedin", "general") else "x"
    today = datetime.now().strftime("%Y-%m-%d")
    stamp = datetime.now().strftime("%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:28] or "mcp-draft"
    target = (ROOT / "drafts" / f"{today}-{plat}-{slug}-{stamp}.md").resolve()
    meta: dict[str, Any] = {"title": title, "date": today, "platform": plat, "domain": domain, "type": "post" if plat == "linkedin" else "original", "status": "pending"}
    if context:
        meta["context"] = context
    if source:
        meta["source"] = source
    target.write_text(serialize_markdown(meta, body), encoding="utf-8")
    rebuild_dashboard()
    return {"ok": True, "path": str(target), "status": "pending"}


@mcp.tool()
def get_growth_summary() -> dict[str, Any]:
    """Return Command Center KPIs, X & LinkedIn follower snapshots, and recent post performance."""
    data = collect_data()
    return {"stats": data.get("stats", {}), "growth_metrics": data.get("growth_metrics", {})}


if __name__ == "__main__":
    mcp.run()
