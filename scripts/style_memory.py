#!/usr/bin/env python3
"""
Style Memory (Self-Learning Voice Module) for Personal AI Command Center.
Learns from user-edited and approved drafts in `state/style_memory.json` (gitignored)
and injects concise few-shot examples into LangGraph and AI Rewrite prompts.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STYLE_MEMORY_PATH = ROOT / "state" / "style_memory.json"
MAX_EXAMPLES = 24


def classify_lane(platform: str, draft_type: str) -> str:
    p = str(platform or "x").strip().lower()
    t = str(draft_type or "").strip().lower()
    if t in ("dm_reply", "email_reply", "general") or p in ("general", "gmail"):
        return "other"
    if p == "linkedin":
        return "li_comments" if t in ("comment", "reply") else "li_posts"
    return "x_replies" if t in ("reply", "quote") else "x_posts"


def extract_clean_sample(raw_text: str) -> str:
    """Extract the clean publishable text from a draft body (handles variant tags)."""
    text = str(raw_text or "").strip()
    m_short = re.search(r"<!--\s*VARIANT_SHORT\s*-->([\s\S]*?)<!--\s*END_VARIANT_SHORT\s*-->", text)
    m_deep = re.search(r"<!--\s*VARIANT_DEEP\s*-->([\s\S]*?)<!--\s*END_VARIANT_DEEP\s*-->", text)
    if m_deep and len(m_deep.group(1).strip()) > 30:
        text = m_deep.group(1).strip()
    elif m_short:
        text = m_short.group(1).strip()
    # Strip any leftover HTML comments or AI preambles
    text = re.sub(r"<!--[\s\S]*?-->", "", text).strip()
    text = re.sub(r"^(بالتأكيد[^\n]*\n+|طبعاً[^\n]*\n+|إليك[^\n]*\n+)+", "", text).strip()
    return text[:900]


def load_style_memory() -> dict[str, Any]:
    if not STYLE_MEMORY_PATH.exists():
        return {"examples": [], "updated_at": ""}
    try:
        data = json.loads(STYLE_MEMORY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("examples"), list):
            return data
    except Exception:
        pass
    return {"examples": [], "updated_at": ""}


def save_style_memory(data: dict[str, Any]) -> None:
    STYLE_MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    STYLE_MEMORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def record_style_example(
    path: str,
    platform: str,
    draft_type: str,
    text: str,
    title: str = "",
    was_edited: bool = False,
    status: str = "approved",
) -> dict[str, Any]:
    """Record or update an approved/edited draft in local Style Memory."""
    clean = extract_clean_sample(text)
    if len(clean) < 25:
        return load_style_memory()

    lane = classify_lane(platform, draft_type)
    mem = load_style_memory()
    examples: list[dict[str, Any]] = [
        ex for ex in mem.get("examples", []) if ex.get("path") != path
    ]
    examples.insert(
        0,
        {
            "path": path,
            "lane": lane,
            "platform": platform or "x",
            "type": draft_type or "original",
            "title": str(title or "")[:90],
            "text": clean,
            "was_edited": bool(was_edited),
            "status": status,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        },
    )
    mem["examples"] = examples[:MAX_EXAMPLES]
    save_style_memory(mem)
    return mem


def clear_style_memory() -> dict[str, Any]:
    mem = {"examples": [], "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    save_style_memory(mem)
    return mem


def get_style_memory_summary() -> dict[str, Any]:
    mem = load_style_memory()
    examples = mem.get("examples", [])
    by_lane: dict[str, int] = {}
    for ex in examples:
        ln = ex.get("lane", "other")
        by_lane[ln] = by_lane.get(ln, 0) + 1
    return {
        "total": len(examples),
        "edited_count": sum(1 for ex in examples if ex.get("was_edited")),
        "by_lane": by_lane,
        "updated_at": mem.get("updated_at", ""),
        "recent": examples[:8],
    }


def format_few_shot_block(lane: str, limit: int = 3) -> str:
    """Build a concise few-shot style reference block for LLM prompts."""
    mem = load_style_memory()
    examples = mem.get("examples", [])
    if not examples:
        return ""
    # Prefer same lane + human-edited examples first, then fallback to other lanes
    same_lane = [ex for ex in examples if ex.get("lane") == lane]
    other_lane = [ex for ex in examples if ex.get("lane") != lane]
    same_lane.sort(key=lambda x: (1 if x.get("was_edited") else 0), reverse=True)
    picked = (same_lane + other_lane)[:limit]
    if not picked:
        return ""

    lines = [
        "أمثلة حقيقية من أسلوب المستخدم المعتمد (التزم بنفس الروح والاختصار والمصطلحات التقنية بدون نسخ حرفي):"
    ]
    for i, ex in enumerate(picked, 1):
        lines.append(f"مثال {i} ({ex.get('lane', '')}):\n{ex.get('text', '')[:420]}")
    return "\n\n".join(lines) + "\n\n"
