#!/usr/bin/env python3
r"""
Builds the self-contained v3 Command Center HTML Dashboard (dashboard/index.html)
from Markdown files and JSON configs inside d:\manager.
Works both as a static offline HTML file AND as a live interactive web app
when served via scripts/serve_dashboard.py (or Start-Manager.bat).
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import academic_tools  # noqa: E402
from academic_tools import PAPERS_DIR, extract_atomic_items  # noqa: E402
from ai_and_notify import atomic_write_text, load_public_settings  # noqa: E402
from style_memory import get_style_memory_summary  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "accounts.json"
LINKEDIN_CONFIG_PATH = ROOT / "config" / "linkedin.json"
SEEN_URLS_PATH = ROOT / "state" / "seen_urls.json"
ITEMS_STATE_PATH = ROOT / "state" / "items_state.json"
GROWTH_METRICS_PATH = ROOT / "state" / "growth_metrics.json"
SKILL_USAGE_PATH = ROOT / "state" / "skill_usage.json"
DASHBOARD_DIR = ROOT / "dashboard"
DASHBOARD_HTML = DASHBOARD_DIR / "index.html"
GLOBAL_SKILLS_DIR = Path.home() / ".gemini" / "config" / "skills"
WORKSPACE_SKILLS_DIR = ROOT / ".agents" / "skills"
DISABLED_SKILLS_DIR = ROOT / "state" / "disabled-skills"
TRASH_SKILLS_DIR = ROOT / "state" / "trash-skills"

_DEFAULT_ROOT = ROOT
_DEFAULT_CONFIG_PATH = CONFIG_PATH
_DEFAULT_LINKEDIN_CONFIG_PATH = LINKEDIN_CONFIG_PATH
_DEFAULT_SEEN_URLS_PATH = SEEN_URLS_PATH
_DEFAULT_ITEMS_STATE_PATH = ITEMS_STATE_PATH
_DEFAULT_GROWTH_METRICS_PATH = GROWTH_METRICS_PATH
_DEFAULT_SKILL_USAGE_PATH = SKILL_USAGE_PATH
_DEFAULT_DASHBOARD_DIR = DASHBOARD_DIR
_DEFAULT_DASHBOARD_HTML = DASHBOARD_HTML
_DEFAULT_WORKSPACE_SKILLS_DIR = WORKSPACE_SKILLS_DIR
_DEFAULT_DISABLED_SKILLS_DIR = DISABLED_SKILLS_DIR
_DEFAULT_TRASH_SKILLS_DIR = TRASH_SKILLS_DIR
_DEFAULT_PAPERS_DIR = PAPERS_DIR


def _path_for(current: Path, default: Path, rel: str) -> Path:
    if current != default:
        return current
    if ROOT != _DEFAULT_ROOT:
        return ROOT / rel
    return current


def _split_inline_list(inner: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    in_dq = False
    in_sq = False
    escaped = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if in_dq:
            buf.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_dq = False
            i += 1
            continue
        if in_sq:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(inner) and inner[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_sq = False
            i += 1
            continue
        if ch == '"':
            in_dq = True
            buf.append(ch)
        elif ch == "'":
            in_sq = True
            buf.append(ch)
        elif ch == ",":
            part = "".join(buf).strip()
            if part:
                items.append(part)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_yaml_scalar(val: str) -> Any:
    s = val.strip()
    if not s:
        return ""
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            parsed = json.loads(s)
            if isinstance(parsed, str):
                return parsed
        except Exception:
            pass
        inner = s[1:-1]
        esc_map = {'"': '"', "n": "\n", "r": "\r", "t": "\t", "\\": "\\"}
        return re.sub(r'\\(["nrt\\])', lambda m: esc_map[m.group(1)], inner)
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
        return [_parse_yaml_scalar(part) for part in _split_inline_list(s[1:-1])]
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?(?:0|[1-9]\d*)", s):
        return int(s)
    if re.fullmatch(r"-?(?:0|[1-9]\d*)\.\d+", s):
        return float(s)
    return s


def _fold_block_scalar(block_lines: list[str], style: str, mod: str) -> str:
    chomp = "-" if "-" in mod else ("+" if "+" in mod else "")
    digits = "".join(ch for ch in mod if ch.isdigit())
    explicit_indent = int(digits) if digits else 0

    base_indent: int | None = explicit_indent if explicit_indent > 0 else None
    if base_indent is None:
        for ln in block_lines:
            if ln.strip():
                base_indent = len(ln) - len(ln.lstrip(" "))
                break
    if base_indent is None:
        base_indent = 0

    stripped_lines: list[str] = []
    for ln in block_lines:
        if not ln.strip():
            stripped_lines.append("")
        elif len(ln) >= base_indent and ln[:base_indent] == " " * base_indent:
            stripped_lines.append(ln[base_indent:])
        else:
            stripped_lines.append(ln.lstrip(" "))

    trailing_empty = 0
    while stripped_lines and stripped_lines[-1] == "":
        stripped_lines.pop()
        trailing_empty += 1

    if not stripped_lines:
        return "\n" * trailing_empty if chomp == "+" and trailing_empty else ""

    if style == "|":
        out = "\n".join(stripped_lines)
    else:
        # Folded block scalar (>): join consecutive non-blank, unindented lines with spaces
        paragraphs: list[str] = []
        para_buf: list[str] = []
        for ln in stripped_lines:
            if ln == "":
                if para_buf:
                    paragraphs.append(" ".join(para_buf))
                    para_buf = []
                paragraphs.append("")
            elif ln.startswith(" "):
                if para_buf:
                    paragraphs.append(" ".join(para_buf))
                    para_buf = []
                paragraphs.append(ln)
            else:
                para_buf.append(ln.strip())
        if para_buf:
            paragraphs.append(" ".join(para_buf))

        # Collapse blank markers cleanly into newline breaks
        out_parts: list[str] = []
        for idx, p in enumerate(paragraphs):
            if p == "":
                out_parts.append("\n")
            else:
                if out_parts and out_parts[-1] != "\n":
                    out_parts.append("\n")
                out_parts.append(p)
        out = "".join(out_parts)

    if chomp == "-":
        return out
    if chomp == "+":
        return out + "\n" * (trailing_empty + 1)
    return out + "\n"


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML-subset frontmatter delimited by --- at top of file."""
    meta: dict[str, Any] = {}
    if not isinstance(text, str) or not text:
        return meta, "" if text is None else text

    m_empty = re.match(r"^(?:\ufeff)?---[ \t]*\r?\n---[ \t]*(?:\r?\n(.*))?$", text, re.DOTALL)
    if m_empty:
        return meta, (m_empty.group(1) or "").strip("\r\n")

    match = re.match(r"^(?:\ufeff)?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?$", text, re.DOTALL)
    if not match:
        return meta, text

    raw_meta = match.group(1).replace("\r\n", "\n")
    body = (match.group(2) or "").strip("\r\n")
    lines = raw_meta.split("\n")

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0].isspace() or ":" not in line:
            i += 1
            continue

        key, raw_val = line.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        i += 1

        if not key:
            continue

        m_block = re.match(r"^([|>])([+-]?\d*|\d*[+-]?)(?:\s+#.*)?$", val)
        if m_block:
            block_lines: list[str] = []
            while i < len(lines) and (lines[i].strip() == "" or lines[i][0] in (" ", "\t")):
                block_lines.append(lines[i])
                i += 1
            meta[key] = _fold_block_scalar(block_lines, m_block.group(1), m_block.group(2))
            continue

        if val == "":
            seq_lines: list[str] = []
            while i < len(lines) and (
                lines[i].strip() == ""
                or lines[i][0] in (" ", "\t")
                or re.match(r"^\s*-\s+", lines[i])
            ):
                seq_lines.append(lines[i])
                i += 1
            non_empty = [ln for ln in seq_lines if ln.strip()]
            if non_empty and all(re.match(r"^\s*-\s+(.*)$", ln) for ln in non_empty):
                meta[key] = [
                    _parse_yaml_scalar(re.match(r"^\s*-\s+(.*)$", ln).group(1))  # type: ignore[union-attr]
                    for ln in non_empty
                ]
            elif non_empty:
                joined = " ".join(ln.strip() for ln in non_empty)
                meta[key] = _parse_yaml_scalar(joined)
            else:
                meta[key] = ""
            continue

        # Multi-line unquoted scalar continuation
        if val[0] not in ('"', "'", "[", "{"):
            cont_parts = [val]
            while i < len(lines) and lines[i].strip() and lines[i][0] in (" ", "\t"):
                if re.match(r"^\s*-\s+", lines[i]):
                    break
                cont_parts.append(lines[i].strip())
                i += 1
            val = " ".join(cont_parts)

        meta[key] = _parse_yaml_scalar(val)

    return meta, body


def _format_yaml_scalar(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if v is None:
        return '""'
    s = str(v)
    needs_quote = (
        s == ""
        or s != s.strip()
        or any(ch in s for ch in ('\r', '\n', '\t', '"', "'", ":", "#", "[", "]", "{", "}", ",", "\\"))
        or s[0] in ("-", ">", "|", "&", "*", "!", "%", "@", "`", "?")
        or s.lower() in ("true", "false", "yes", "no", "on", "off", "null", "~")
        or bool(re.fullmatch(r"-?\d+(?:\.\d+)?", s))
    )
    if needs_quote:
        return json.dumps(s, ensure_ascii=False)
    return s


def serialize_markdown(meta: dict[str, Any], body: str) -> str:
    """Serialize frontmatter dict and body back into a safe Markdown document."""
    lines = ["---"]
    for k, v in meta.items():
        key_str = str(k)
        if (
            not key_str
            or key_str != key_str.strip()
            or any(ch in key_str for ch in "\r\n:")
            or key_str.startswith(("-", "#", "---"))
        ):
            raise ValueError(f"Unsafe frontmatter key: {key_str!r}")
        if isinstance(v, list):
            if any(isinstance(x, (dict, list)) for x in v):
                lines.append(f"{key_str}: {json.dumps(v, ensure_ascii=False)}")
            else:
                lines.append(f"{key_str}: [{', '.join(_format_yaml_scalar(x) for x in v)}]")
        elif isinstance(v, dict):
            lines.append(f"{key_str}: {json.dumps(v, ensure_ascii=False)}")
        else:
            lines.append(f"{key_str}: {_format_yaml_scalar(v)}")
    lines.append("---")
    clean_body = str(body or "").replace("\r\n", "\n").strip()
    if clean_body:
        lines.append("")
        lines.append(clean_body)
    lines.append("")
    return "\n".join(lines)


def _meta_str(meta: dict[str, Any], key: str, default: str = "") -> str:
    val = meta.get(key)
    if val is None:
        return default
    return str(val)


def load_markdown_folder(folder: Path, default_domain: str = "") -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not folder.exists():
        return items

    default_status = "open" if folder.name.lower() == "inbox" else "pending"
    try:
        candidates = sorted(folder.rglob("*.md"), reverse=True)
    except OSError:
        return items

    for path in candidates:
        try:
            if not path.is_file():
                continue
        except OSError:
            continue
        if path.name.lower() == "readme.md":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        meta, body = parse_frontmatter(text)
        try:
            rel_path = path.relative_to(ROOT).as_posix()
        except ValueError:
            rel_path = path.relative_to(folder).as_posix()

        domain = _meta_str(meta, "domain", default_domain).strip()
        if not domain and len(path.relative_to(folder).parts) > 1:
            domain = path.relative_to(folder).parts[0]

        title = _meta_str(meta, "title", "").strip()
        if not title:
            heading = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
            title = heading.group(1).strip() if heading else path.stem

        m_date = re.match(r"^(\d{4}-\d{2}-\d{2})(?:$|[-_])", path.stem)
        date_val = _meta_str(meta, "date", "").strip() or (m_date.group(1) if m_date else "")

        raw_domains = meta.get("domains")
        if isinstance(raw_domains, list):
            domains_list = [str(d).strip() for d in raw_domains if d is not None and str(d).strip()]
        elif isinstance(raw_domains, str) and raw_domains.strip():
            domains_list = [raw_domains.strip()]
        else:
            domains_list = [domain] if domain else []

        raw_tags = meta.get("tags")
        if isinstance(raw_tags, list):
            tags_list = [str(t).strip() for t in raw_tags if t is not None and str(t).strip()]
        elif isinstance(raw_tags, str) and raw_tags.strip():
            tags_list = [raw_tags.strip()]
        else:
            tags_list = []

        sec_raw = meta.get("security_checked")
        sec_checked = (
            sec_raw if isinstance(sec_raw, bool)
            else str(sec_raw if sec_raw is not None else "false").strip().lower() == "true"
        )

        items.append(
            {
                "id": rel_path,
                "path": rel_path,
                "filename": path.name,
                "title": title,
                "date": date_val,
                "week": _meta_str(meta, "week", ""),
                "domain": domain,
                "domains": domains_list,
                "platform": (_meta_str(meta, "platform", "x") or "x").lower(),
                "status": _meta_str(meta, "status", default_status) or default_status,
                "sender": _meta_str(meta, "sender", ""),
                "priority": _meta_str(meta, "priority", "medium") or "medium",
                "type": _meta_str(meta, "type", ""),
                "context": _meta_str(meta, "context", "").strip(),
                "action_type": (_meta_str(meta, "action_type", "playbook") or "playbook").strip(),
                "proposal_type": _meta_str(meta, "proposal_type", "new_skill") or "new_skill",
                "skill_name": _meta_str(meta, "skill_name", ""),
                "security_checked": sec_checked,
                "source": _meta_str(meta, "source", ""),
                "tags": tags_list,
                "meta": meta,
                "body": body.strip(),
            }
        )
    items.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("path") or "")), reverse=True)
    return items


def load_accounts() -> dict[str, Any]:
    default_cfg: dict[str, Any] = {"owner_handle": "", "muted_accounts": [], "domains": {}}
    cfg_path = _path_for(CONFIG_PATH, _DEFAULT_CONFIG_PATH, "config/accounts.json")
    if not cfg_path.exists():
        return default_cfg
    try:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return default_cfg
    if not isinstance(loaded, dict):
        return default_cfg
    if not isinstance(loaded.get("muted_accounts"), list):
        loaded["muted_accounts"] = []
    if not isinstance(loaded.get("domains"), dict):
        loaded["domains"] = {}
    return loaded


def load_linkedin_config() -> dict[str, Any]:
    default_cfg: dict[str, Any] = {"owner_name": "", "owner_profile_url": "", "domains": {}}
    li_path = _path_for(LINKEDIN_CONFIG_PATH, _DEFAULT_LINKEDIN_CONFIG_PATH, "config/linkedin.json")
    if not li_path.exists():
        return default_cfg
    try:
        loaded = json.loads(li_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return default_cfg
    if not isinstance(loaded, dict):
        return default_cfg
    if not isinstance(loaded.get("domains"), dict):
        loaded["domains"] = {}
    return loaded


def load_seen_urls_count() -> int:
    seen_path = _path_for(SEEN_URLS_PATH, _DEFAULT_SEEN_URLS_PATH, "state/seen_urls.json")
    if not seen_path.exists():
        return 0
    try:
        loaded = json.loads(seen_path.read_text(encoding="utf-8-sig"))
        if isinstance(loaded, dict) and isinstance(loaded.get("urls"), list):
            return len(loaded["urls"])
        if isinstance(loaded, list):
            return len(loaded)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    return 0


def load_items_state() -> dict[str, Any]:
    items_path = _path_for(ITEMS_STATE_PATH, _DEFAULT_ITEMS_STATE_PATH, "state/items_state.json")
    if not items_path.exists():
        return {}
    try:
        loaded = json.loads(items_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


def load_growth_metrics() -> dict[str, Any]:
    default_gm: dict[str, Any] = {"snapshots": [], "posts": []}
    gm_path = _path_for(GROWTH_METRICS_PATH, _DEFAULT_GROWTH_METRICS_PATH, "state/growth_metrics.json")
    if not gm_path.exists():
        return default_gm
    try:
        loaded = json.loads(gm_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return default_gm
        if not isinstance(loaded.get("snapshots"), list):
            loaded["snapshots"] = []
        if not isinstance(loaded.get("posts"), list):
            loaded["posts"] = []
        return loaded
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return default_gm


def load_downloaded_papers() -> list[dict[str, Any]]:
    if PAPERS_DIR != _DEFAULT_PAPERS_DIR:
        papers_dir = PAPERS_DIR
    elif academic_tools.PAPERS_DIR != _DEFAULT_PAPERS_DIR:
        papers_dir = academic_tools.PAPERS_DIR
    elif ROOT != _DEFAULT_ROOT:
        papers_dir = ROOT / "papers"
    else:
        papers_dir = PAPERS_DIR
    if not papers_dir.is_dir():
        return []
    out = []
    try:
        pdf_paths = sorted(papers_dir.glob("*.pdf"), reverse=True)
    except OSError:
        return []
    for p in pdf_paths:
        try:
            if not p.is_file():
                continue
            size_kb = round(p.stat().st_size / 1024, 1)
        except OSError:
            continue
        out.append({"filename": p.name, "size_kb": size_kb, "path": str(p)})
    return out


def _read_skill_dir(skill_dir: Path, scope: str, state: str) -> dict[str, Any] | None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return None
    try:
        raw = skill_md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    meta, body = parse_frontmatter(raw)
    return {
        "name": skill_dir.name,
        "display_name": _meta_str(meta, "name", skill_dir.name) or skill_dir.name,
        "description": _meta_str(meta, "description", "").strip(),
        "scope": scope,
        "state": state,
        "path": str(skill_md),
        "raw": raw,
        "body": body.strip(),
    }


def load_installed_skills() -> list[dict[str, Any]]:
    skills: list[dict[str, Any]] = []
    ws_skills = _path_for(WORKSPACE_SKILLS_DIR, _DEFAULT_WORKSPACE_SKILLS_DIR, ".agents/skills")
    dis_skills = _path_for(DISABLED_SKILLS_DIR, _DEFAULT_DISABLED_SKILLS_DIR, "state/disabled-skills")
    trash_skills = _path_for(TRASH_SKILLS_DIR, _DEFAULT_TRASH_SKILLS_DIR, "state/trash-skills")
    sources = [
        (GLOBAL_SKILLS_DIR, "global", "active"),
        (ws_skills, "workspace", "active"),
        (dis_skills / "global", "global", "disabled"),
        (dis_skills / "workspace", "workspace", "disabled"),
        (trash_skills / "global", "global", "trashed"),
        (trash_skills / "workspace", "workspace", "trashed"),
    ]
    for base_dir, scope, state in sources:
        if not base_dir.is_dir():
            continue
        try:
            entries = sorted(base_dir.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_dir:
                item = _read_skill_dir(entry, scope, state)
                if item:
                    skills.append(item)
    return skills


def ensure_initialized() -> None:
    """Idempotent first-run bootstrap creating runtime folders and default config files."""
    for subdir in (
        ROOT / "config",
        ROOT / "state",
        ROOT / "digests",
        ROOT / "weekly",
        ROOT / "playbooks",
        ROOT / "papers",
        ROOT / "inbox",
        ROOT / "drafts",
        ROOT / "knowledge",
        ROOT / "knowledge" / "ai-agents",
        ROOT / "knowledge" / "research-nursing",
        ROOT / "knowledge" / "automation",
        ROOT / "skill-proposals",
        ROOT / "carousels",
        _path_for(DASHBOARD_DIR, _DEFAULT_DASHBOARD_DIR, "dashboard"),
    ):
        subdir.mkdir(parents=True, exist_ok=True)

    cfg_dir = ROOT / "config"
    for src_name, dst_name in [
        ("accounts.example.json", "accounts.json"),
        ("linkedin.example.json", "linkedin.json"),
        ("sources.example.json", "sources.json"),
        ("persona.example.md", "persona.md"),
    ]:
        src = cfg_dir / src_name
        dst = cfg_dir / dst_name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)

    default_json_configs: list[tuple[Path, dict[str, Any]]] = [
        (
            _path_for(CONFIG_PATH, _DEFAULT_CONFIG_PATH, "config/accounts.json"),
            {"owner_handle": "", "muted_accounts": [], "domains": {}},
        ),
        (
            _path_for(LINKEDIN_CONFIG_PATH, _DEFAULT_LINKEDIN_CONFIG_PATH, "config/linkedin.json"),
            {"owner_name": "", "owner_profile_url": "", "domains": {}},
        ),
        (
            cfg_dir / "sources.json",
            {"rss_feeds": [], "arxiv_queries": [], "pubmed_queries": [], "github_queries": []},
        ),
    ]
    for cfg_file, default_data in default_json_configs:
        if not cfg_file.exists():
            atomic_write_text(cfg_file, json.dumps(default_data, ensure_ascii=False, indent=2) + "\n")


def _filter_muted_atomic_items(
    items: list[dict[str, Any]], muted_accounts: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    handles: list[str] = []
    for m in (muted_accounts or []):
        if isinstance(m, dict):
            h = str(m.get("handle") or "").strip().lstrip("@").lower()
            if h:
                handles.append(h)
    if not handles:
        return items
    patterns = [re.compile(rf"(?:(?:^|[^a-z0-9_])@|/(?:in/)?){re.escape(h)}(?:$|[^a-z0-9_])", re.IGNORECASE) for h in handles]
    out: list[dict[str, Any]] = []
    for it in items:
        hay = f"{it.get('title', '')}\n{it.get('url', '')}\n{it.get('summary_md', '')}"
        if any(p.search(hay) for p in patterns):
            continue
        out.append(it)
    return out


def collect_data() -> dict[str, Any]:
    ensure_initialized()
    accounts_cfg = load_accounts()
    linkedin_cfg = load_linkedin_config()
    digests = load_markdown_folder(ROOT / "digests")
    weekly = load_markdown_folder(ROOT / "weekly")
    playbooks = load_markdown_folder(ROOT / "playbooks")
    drafts = load_markdown_folder(ROOT / "drafts")
    knowledge = load_markdown_folder(ROOT / "knowledge")
    proposals = load_markdown_folder(ROOT / "skill-proposals")
    carousels = load_markdown_folder(ROOT / "carousels")
    inbox = load_markdown_folder(ROOT / "inbox")
    installed_skills = load_installed_skills()
    items_state = load_items_state()
    atomic_items = _filter_muted_atomic_items(
        extract_atomic_items(digests, items_state),
        accounts_cfg.get("muted_accounts", []),
    )
    for _it in atomic_items:
        _st = items_state.get(_it.get("id", ""), {})
        if isinstance(_st, dict):
            if "pinned" in _st:
                _it["pinned"] = bool(_st.get("pinned"))
            if "unarchived" in _st:
                _it["unarchived"] = bool(_st.get("unarchived"))

    try:
        import topic_engine
        _topic_bundle = topic_engine.enrich_items_and_build_dossiers(
            atomic_items,
            drafts=drafts,
            root=ROOT,
        )
    except Exception:
        _topic_bundle = {
            "pillars": [],
            "dossiers": [],
            "editorial_calendar": {"week_id": "", "start_date": "", "end_date": "", "today": "", "is_upcoming": False, "slots": []},
            "archive_policy": {"enabled": True, "after_days": 7, "min_signal_score": 55, "archived_count": 0},
        }
    growth_metrics = load_growth_metrics()
    papers = load_downloaded_papers()
    public_settings = load_public_settings()
    style_memory = get_style_memory_summary()
    skill_usage: dict[str, dict[str, Any]] = {"skills": {}, "mcp": {}}
    usage_path = _path_for(SKILL_USAGE_PATH, _DEFAULT_SKILL_USAGE_PATH, "state/skill_usage.json")
    if usage_path.exists():
        try:
            loaded_u = json.loads(usage_path.read_text(encoding="utf-8"))
            if isinstance(loaded_u, dict):
                skill_usage["skills"] = loaded_u.get("skills", {}) if isinstance(loaded_u.get("skills"), dict) else {}
                skill_usage["mcp"] = loaded_u.get("mcp", {}) if isinstance(loaded_u.get("mcp"), dict) else {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass

    total_accounts = sum(
        len(d.get("accounts", []))
        for d in accounts_cfg.get("domains", {}).values()
        if isinstance(d, dict) and isinstance(d.get("accounts"), list)
    ) + sum(
        len(d.get("accounts", []))
        for d in linkedin_cfg.get("domains", {}).values()
        if isinstance(d, dict) and isinstance(d.get("accounts"), list)
    )

    try:
        import ingestion_ledger
        ledger_summary = ingestion_ledger.get_ledger_summary()
    except Exception:
        ledger_summary = {"total": 0, "processed": 0, "retry_pending": 0, "quarantined": 0, "discovered": 0, "sources": []}

    # Propagate pinned / unarchived flags from state/items_state.json
    for _it in atomic_items:
        _st = items_state.get(_it.get("id", ""), {})
        if isinstance(_st, dict):
            _it["pinned"] = bool(_st.get("pinned", False))
            _it["unarchived"] = bool(_st.get("unarchived", False))
        else:
            _it["pinned"] = False
            _it["unarchived"] = False

    try:
        import topic_engine
        topic_bundle = topic_engine.enrich_items_and_build_dossiers(atomic_items, drafts=drafts, root=ROOT)
    except Exception:
        topic_bundle = {
            "pillars": [],
            "dossiers": [],
            "editorial_calendar": {"week_id": "", "start_date": "", "end_date": "", "today": "", "is_upcoming": False, "slots": []},
            "archive_policy": {"enabled": True, "after_days": 7, "min_signal_score": 55, "archived_count": 0},
        }

    # Phase 1 Smart Assistant: Adaptive Ranking + Morning Brief + Semantic cache stats
    try:
        import adaptive_ranker
        ranking_profile = adaptive_ranker.apply_adaptive_ranking(atomic_items, root=ROOT)
    except Exception:
        ranking_profile = {"updated_at": "", "total_events": 0, "dismissed_count": 0, "pillars": [], "platforms": [], "terms": [], "recent_events": []}

    try:
        import semantic_index
        semantic_stats = semantic_index.get_cache_stats(root=ROOT)
    except Exception:
        semantic_stats = {"model": "gemini-embedding-001", "updated_at": "", "cached_vectors": 0, "gemini_key_configured": False}

    try:
        import copilot as _cp_nudges
        import decisions_service as _ds_nudges
        _dec_list = _ds_nudges.list_decisions()
    except Exception:
        _dec_list = []

    _brief_input = {
        "atomic_items": atomic_items,
        "editorial_calendar": topic_bundle.get("editorial_calendar", {}),
        "inbox": inbox,
    }
    try:
        import adaptive_ranker as _ar_brief
        morning_brief = _ar_brief.build_morning_brief(_brief_input)
    except Exception:
        morning_brief = {"generated_at": "", "actions": [], "telegram_text": ""}

    try:
        import copilot as _cp_nudges
        proactive_nudges = _cp_nudges.compute_proactive_nudges(
            {
                "dossiers": topic_bundle["dossiers"],
                "drafts": drafts,
                "inbox": inbox,
                "playbooks": playbooks,
            },
            decisions=_dec_list,
        )
    except Exception:
        proactive_nudges = []

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "accounts_config": accounts_cfg,
        "linkedin_config": linkedin_cfg,
        "public_settings": public_settings,
        "style_memory": style_memory,
        "skill_usage": skill_usage,
        "growth_metrics": growth_metrics,
        "papers": papers,
        "ledger_summary": ledger_summary,
        "pillars": topic_bundle["pillars"],
        "dossiers": topic_bundle["dossiers"],
        "editorial_calendar": topic_bundle["editorial_calendar"],
        "archive_policy": topic_bundle["archive_policy"],
        "ranking_profile": ranking_profile,
        "semantic_stats": semantic_stats,
        "morning_brief": morning_brief,
        "proactive_nudges": proactive_nudges,
        "stats": {
            "digests": len(digests),
            "atomic_unread": sum(1 for a in atomic_items if not a.get("read") and not a.get("auto_archived")),
            "atomic_starred": sum(1 for a in atomic_items if a.get("starred")),
            "atomic_archived": sum(1 for a in atomic_items if a.get("auto_archived")),
            "atomic_total": len(atomic_items),
            "dossiers": len(topic_bundle["dossiers"]),
            "dossiers_hot": sum(1 for d in topic_bundle["dossiers"] if d.get("status") == "hot"),
            "weekly": len(weekly),
            "playbooks": len(playbooks),
            "open_inbox": sum(1 for i in inbox if i.get("status", "open") == "open"),
            "pending_drafts": sum(1 for d in drafts if d.get("status", "pending") == "pending"),
            "total_drafts": len(drafts),
            "knowledge": len(knowledge),
            "pending_proposals": sum(1 for p in proposals if p.get("status", "pending") == "pending"),
            "total_proposals": len(proposals),
            "active_skills": sum(1 for s in installed_skills if s.get("state") == "active"),
            "total_skills": len(installed_skills),
            "papers": len(papers),
            "accounts": total_accounts,
            "muted": len(accounts_cfg.get("muted_accounts", [])),
            "seen_urls": load_seen_urls_count(),
        },
        "atomic_items": atomic_items,
        "digests": digests,
        "weekly": weekly,
        "playbooks": playbooks,
        "inbox": inbox,
        "drafts": drafts,
        "knowledge": knowledge,
        "proposals": proposals,
        "carousels": carousels,
        "installed_skills": installed_skills,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Personal AI Command Center v5</title>
  <style>
    :root {
      --bg: #090d16;
      --sidebar: #0f1524;
      --surface: #131b2e;
      --surface-2: #1b253d;
      --border: #253352;
      --text: #e6edf7;
      --muted: #94a3b8;
      --accent: #6366f1;
      --accent-soft: rgba(99, 102, 241, 0.16);
      --green: #10b981;
      --amber: #f59e0b;
      --red: #ef4444;
      --radius: 12px;
    }
    body.light {
      --bg: #f3f6fb;
      --sidebar: #ffffff;
      --surface: #ffffff;
      --surface-2: #f1f5f9;
      --border: #dce3ef;
      --text: #0f172a;
      --muted: #475569;
      --accent: #4f46e5;
      --accent-soft: rgba(79, 70, 229, 0.1);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", "Cairo", Tahoma, Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }
    a { color: #818cf8; text-decoration: none; }
    a:hover { text-decoration: underline; }
    body.light a { color: #4338ca; }

    .layout {
      display: grid;
      grid-template-columns: 265px 1fr;
      min-height: 100vh;
    }
    @media (max-width: 920px) {
      .layout { grid-template-columns: 1fr; }
      .sidebar { position: static !important; height: auto !important; border-inline-end: none !important; border-bottom: 1px solid var(--border); }
    }

    .sidebar {
      background: var(--sidebar);
      border-inline-end: 1px solid var(--border);
      padding: 20px 14px;
      position: sticky;
      top: 0;
      height: 100vh;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .brand { padding: 4px 8px 12px; border-bottom: 1px solid var(--border); }
    .brand h1 { margin: 0; font-size: 1.18rem; display: flex; align-items: center; gap: 8px; }
    .brand p { margin: 4px 0 0; color: var(--muted); font-size: 0.78rem; }

    .nav-list { display: flex; flex-direction: column; gap: 5px; }
    .nav-btn {
      width: 100%;
      background: transparent;
      color: var(--muted);
      border: 1px solid transparent;
      padding: 10px 12px;
      border-radius: 10px;
      cursor: pointer;
      font-family: inherit;
      font-size: 0.9rem;
      font-weight: 600;
      display: flex;
      align-items: center;
      justify-content: space-between;
      transition: 0.15s ease;
      text-align: right;
    }
    .nav-btn:hover { background: var(--surface-2); color: var(--text); }
    .nav-btn.active { background: var(--accent); color: #fff; }
    .nav-count {
      font-size: 0.74rem;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(255,255,255,0.12);
    }
    .nav-btn:not(.active) .nav-count { background: var(--surface-2); color: var(--muted); }

    .sidebar-footer {
      margin-top: auto;
      padding-top: 12px;
      border-top: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }

    .main { padding: 24px 26px 64px; max-width: 1120px; width: 100%; margin: 0 auto; }

    .topbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 20px;
    }
    .topbar h2 { margin: 0; font-size: 1.35rem; }
    .mode-pill {
      font-size: 0.78rem;
      padding: 5px 11px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--muted);
    }
    .mode-pill.live {
      background: rgba(16, 185, 129, 0.16);
      border-color: rgba(16, 185, 129, 0.45);
      color: #6ee7b7;
    }
    body.light .mode-pill.live { color: #065f46; }

    .btn {
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 7px 12px;
      border-radius: 8px;
      cursor: pointer;
      font-size: 0.84rem;
      font-family: inherit;
      transition: 0.15s ease;
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }
    .btn:hover { border-color: var(--accent); }
    .btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
    .btn-success { background: rgba(16,185,129,0.18); border-color: rgba(16,185,129,0.5); color: #6ee7b7; }
    .btn-danger { background: rgba(239,68,68,0.18); border-color: rgba(239,68,68,0.45); color: #fca5a5; }
    body.light .btn-success { color: #065f46; }
    body.light .btn-danger { color: #991b1b; }
    .btn-sm { padding: 5px 10px; font-size: 0.78rem; }

    .stats-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 12px;
      margin-bottom: 22px;
    }
    .stat-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 14px 16px;
      transition: 0.15s ease;
    }
    .stat-card.clickable { cursor: pointer; }
    .stat-card.clickable:hover { border-color: var(--accent); transform: translateY(-2px); }
    .quick-bar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 16px;
      padding: 12px 14px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      align-items: center;
      justify-content: space-between;
    }
    .stat-label { color: var(--muted); font-size: 0.8rem; }
    .stat-value { font-size: 1.55rem; font-weight: 700; margin-top: 3px; }

    .toolbar { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 18px; }
    .input, select, textarea {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 12px;
      font-family: inherit;
      font-size: 0.89rem;
    }
    .input { flex: 1; min-width: 210px; }
    textarea { width: 100%; min-height: 120px; resize: vertical; line-height: 1.65; }

    .cards { display: grid; gap: 15px; }
    .today-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }
    @media (max-width: 980px) { .today-grid { grid-template-columns: 1fr; } }

    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px 20px;
    }
    .card-header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }
    .card-title { margin: 0; font-size: 1.06rem; }
    .badges, .card-actions { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .card-actions {
      margin-top: 14px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
    }

    .badge {
      font-size: 0.74rem;
      padding: 3px 9px;
      border-radius: 999px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      color: var(--muted);
    }
    .badge.ai-agents { background: rgba(99,102,241,0.18); color: #a5b4fc; border-color: rgba(99,102,241,0.4); }
    .badge.research-nursing { background: rgba(16,185,129,0.18); color: #6ee7b7; border-color: rgba(16,185,129,0.4); }
    .badge.automation, .badge.pending { background: rgba(245,158,11,0.18); color: #fcd34d; border-color: rgba(245,158,11,0.4); }
    .badge.approved, .badge.posted, .badge.done { background: rgba(16,185,129,0.18); color: #6ee7b7; border-color: rgba(16,185,129,0.4); }
    .badge.discarded, .badge.rejected, .badge.overlimit { background: rgba(239,68,68,0.18); color: #fca5a5; border-color: rgba(239,68,68,0.4); }
    body.light .badge.ai-agents { color: #3730a3; }
    body.light .badge.research-nursing, body.light .badge.approved, body.light .badge.posted, body.light .badge.done { color: #065f46; }
    body.light .badge.automation, body.light .badge.pending { color: #92400e; }
    body.light .badge.discarded, body.light .badge.rejected, body.light .badge.overlimit { color: #991b1b; }

    .md-content h1, .md-content h2, .md-content h3 { margin: 13px 0 7px; }
    .md-content h2 { font-size: 1.02rem; border-bottom: 1px solid var(--border); padding-bottom: 4px; }
    .md-content h3 { font-size: 0.95rem; color: #a5b4fc; }
    body.light .md-content h3 { color: #4338ca; }
    .md-content p { margin: 7px 0; }
    .md-content ul, .md-content ol { padding-inline-start: 20px; margin: 7px 0; }
    .md-content li { margin: 4px 0; }
    .md-content code {
      background: var(--surface-2);
      padding: 2px 6px;
      border-radius: 5px;
      font-family: Consolas, Monaco, monospace;
      font-size: 0.85em;
      direction: ltr;
      unicode-bidi: isolate;
    }
    .md-content pre {
      background: #070b13;
      color: #e2e8f0;
      padding: 12px 14px;
      border-radius: 8px;
      overflow-x: auto;
      direction: ltr;
      text-align: left;
      font-size: 0.82rem;
    }
    .md-content pre code { background: transparent; padding: 0; color: inherit; }
    .md-content blockquote {
      margin: 10px 0;
      padding: 8px 14px;
      border-inline-start: 3px solid var(--accent);
      background: var(--surface-2);
      border-radius: 6px;
    }
    .deep-box {
      margin: 10px 0 16px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-inline-start: 3px solid var(--accent);
      border-radius: 9px;
      padding: 8px 14px;
    }
    .deep-box summary {
      cursor: pointer;
      font-weight: 600;
      font-size: 0.88rem;
      color: #a5b4fc;
      padding: 3px 0;
      user-select: none;
    }
    body.light .deep-box summary { color: #4338ca; }
    .deep-box[open] summary {
      margin-bottom: 8px;
      padding-bottom: 6px;
      border-bottom: 1px dashed var(--border);
    }
    .md-table-wrap { overflow-x: auto; margin: 10px 0; }
    .md-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.86rem;
    }
    .md-table th, .md-table td {
      border: 1px solid var(--border);
      padding: 8px 11px;
      text-align: right;
    }
    .md-table th { background: var(--surface-2); font-weight: 700; }

    .accounts-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 15px; }
    .account-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 8px 10px;
      background: var(--surface-2);
      border-radius: 8px;
      margin-top: 8px;
      gap: 8px;
    }
    .handle { direction: ltr; font-weight: 600; color: #93c5fd; }
    body.light .handle { color: #1d4ed8; }

    .inline-form {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 15px 17px;
      margin-bottom: 16px;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 10px;
      align-items: end;
    }
    .inline-form label { display: block; font-size: 0.78rem; color: var(--muted); margin-bottom: 4px; }
    .inline-form input, .inline-form select { width: 100%; }

    .empty {
      text-align: center;
      padding: 40px 20px;
      color: var(--muted);
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: var(--radius);
    }

    .toast {
      position: fixed;
      bottom: 20px;
      left: 20px;
      background: var(--accent);
      color: #fff;
      padding: 10px 16px;
      border-radius: 8px;
      font-size: 0.87rem;
      opacity: 0;
      pointer-events: none;
      transition: 0.2s ease;
      z-index: 999;
    }
    .toast.show { opacity: 1; }
  </style>
</head>
<body>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <h1>⚡ Command Center</h1>
        <p id="meta-line">Personal AI Command Center</p>
      </div>

      <nav class="nav-list" id="nav-list"></nav>

      <div class="sidebar-footer">
        <span class="mode-pill" id="mode-pill">📄 وضع القراءة</span>
        <div style="display:flex;gap:8px;">
          <button class="btn" id="refresh-btn" style="display:none;flex:1;justify-content:center;">🔄 تحديث</button>
          <button class="btn" id="theme-toggle" style="flex:1;justify-content:center;">🌓 المظهر</button>
        </div>
      </div>
    </aside>

    <main class="main">
      <div class="topbar">
        <h2 id="page-title">⚡ لوحة اليوم (Today)</h2>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <button class="btn btn-sm" id="toggle-all-deep" onclick="toggleAllDeep()">📖 فتح كل التفاصيل العميقة</button>
          <span class="badge" id="dedup-badge">🛡️ الروابط المؤرشفة لمنع التكرار: 0</span>
        </div>
      </div>

      <div id="sync-progress-bar" class="card" style="display:none;margin-bottom:16px;border-color:var(--accent);padding:12px 16px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <strong id="sync-agent-label">🚀 جاري تشغيل LangGraph Multi-Agent...</strong>
          <span id="sync-step-badge" class="badge ai-agents">1 / 5</span>
        </div>
        <div id="sync-message" style="font-size:0.84rem;color:var(--muted);margin-bottom:8px;">جاري البدء...</div>
        <div style="height:7px;background:var(--surface-2);border-radius:999px;overflow:hidden;">
          <div id="sync-fill" style="height:100%;width:15%;background:var(--accent);transition:width 0.35s ease;"></div>
        </div>
      </div>

      <section class="toolbar" id="toolbar" style="display:none;">
        <input type="text" id="search-input" class="input" placeholder="ابحث في العناوين والمحتوى والأبحاث والأدوات..." />
        <select id="platform-filter">
          <option value="all">كل المصادر (7 قنوات)</option>
          <option value="x">𝕏 X (Twitter)</option>
          <option value="linkedin">in LinkedIn</option>
          <option value="gmail">📧 Gmail</option>
          <option value="research">🔬 أبحاث (PubMed / arXiv)</option>
          <option value="tech">💻 كود ومدونات (GitHub / Tech)</option>
          <option value="general">📝 عام / مقال</option>
        </select>
        <select id="domain-filter">
          <option value="all">كل المجالات</option>
          <option value="ai-agents">AI & Agents</option>
          <option value="research-nursing">البحث العلمي والمعلوماتية الصحية</option>
          <option value="automation">الإنتاجية والأتمتة</option>
        </select>
        <select id="status-filter" style="display:none;">
          <option value="all">كل الحالات</option>
          <option value="pending">بانتظار المراجعة (pending)</option>
          <option value="approved">معتمد (approved)</option>
          <option value="posted">تم النشر (posted)</option>
          <option value="discarded">مرفوض/مؤرشف (discarded)</option>
          <option value="rejected">مرفوض (rejected)</option>
        </select>
        <select id="skill-state-filter" style="display:none;">
          <option value="active">🟢 المهارات المفعّلة (Active)</option>
          <option value="disabled">⏸️ المهارات المعطّلة مؤقتاً</option>
          <option value="trashed">🗑️ سلة المهملات (Trash)</option>
          <option value="all">الكل</option>
        </select>
      </section>

      <div id="content"></div>
    </main>
  </div>

  <div class="toast" id="toast">تم!</div>

  <script>
    let DATA = __DASHBOARD_DATA__;
    const IS_LIVE = location.protocol === "http:" || location.protocol === "https:";
    let activeTab = "today";
    let editingDraftPath = null;
    let editingSkillKey = null;
    let draftStatusTab = "pending";
    let draftLaneTab = "all";
    let showStyleMemory = false;
    let skillRunnerKey = "";
    let skillRunnerInput = "";
    let skillRunnerOutput = "";
    let skillRunnerBusy = false;
    let mcpTestTool = "search_smart_feed";
    let mcpTestArg = "FHIR";
    let mcpTestResult = null;
    let mcpTestBusy = false;
    let feedFilterTab = "unread";
    let feedPlatform = "all";
    let feedDomain = "all";
    let feedDateRange = "all";
    let feedTopic = "";
    let feedSort = "newest";
    let lastFeedFilteredUnreadIds = [];
    let playbookTypeFilter = "all";
    let playbookStatusFilter = "all";
    let showNewPlaybookForm = false;
    let playbookGenBusy = false;
    let showNewDraftForm = false;
    let carouselTheme = "indigo";
    let carouselRatio = "1/1";
    let carouselFontScale = "md";
    let carouselMode = "carousel";
    let carouselGenBusy = false;
    let carouselTopic = "";
    let carouselContext = "";
    let carouselBrandBadge = "";
    let carouselRawText = "عنوان الـ Carousel الرئيسي\nملخص عملي من رصد اليوم\n@kpi 86% | انخفاض الإرهاق\n@kpi 3x | سرعة التوثيق\n---\n1. النقطة الأولى\nاشرح الفكرة الرئيسية في سطرين واضحين.\n---\n2. مقارنة سريعة\n@vs النص الحر : هلوسة أعلى | Ontology : دقة ثابتة\n---\nالخلاصة\nخطوة عملية واضحة لمتابعيك.";
    let citationModalData = null;
    let quickUrlSummary = null;
    const selectedVariants = {};

    const DOMAIN_LABELS = {
      "ai-agents": "AI & Agents",
      "research-nursing": "المعلوماتية الصحية والبحث",
      "automation": "الإنتاجية والأتمتة"
    };

    const TYPE_LABELS = {
      "reply": "رد ذكي (X)",
      "original": "تغريدة أصلية",
      "quote": "اقتباس (X)",
      "thread": "ثريد (X)",
      "comment": "تعليق مهني (LinkedIn)",
      "post": "منشور (LinkedIn)",
      "dm_reply": "رد رسالة خاصة (DM)",
      "email_reply": "رد بريد إلكتروني (Gmail)",
      "general": "محتوى / مقال / رسالة"
    };

    const TAB_TITLES = {
      "today": "⚡ لوحة اليوم (Today Cockpit)",
      "feed": "🔥 الخلاصة الذكية بالبطاقات المستقلة (Smart Feed)",
      "playbooks": "🛠️ مختبر المشاريع والمقارنات (Action Lab)",
      "carousel": "🎨 استوديو الـ Carousel والانفوجرافيك",
      "growth": "📈 نمو حسابي وتحليلات المنشورات (My Growth)",
      "digests": "📰 التقارير الكاملة المجمّعة",
      "weekly": "🗓️ رادار الاتجاهات وتقويم المحتوى",
      "inbox": "📩 تنبيهات الرسائل (Inbox)",
      "drafts": "✍️ مسودات للمراجعة والنشر",
      "knowledge": "🧠 قاعدة المعرفة (Second Brain)",
      "skills": "🧩 مهاراتي المثبّتة (Skills Manager)",
      "proposals": "⚡ مقترحات المهارات والـ MCP",
      "accounts": "👥 الحسابات والقوائم والكتم",
      "settings": "⚙️ الإعدادات والذكاء الاصطناعي والأتمتة"
    };

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function safeHref(url) {
      const raw = String(url || "").trim();
      if (!raw || /[\s\x00-\x1f\x7f"'<>`]/.test(raw)) return "";
      if (/^https?:\/\/[^/\s]+/i.test(raw)) return raw;
      return "";
    }

    function jsStr(str) {
      return escapeHtml(
        String(str || "")
          .replace(/\\/g, "\\\\")
          .replace(/'/g, "\\'")
          .replace(/\r/g, "\\r")
          .replace(/\n/g, "\\n")
          .replace(/\u2028/g, "\\u2028")
          .replace(/\u2029/g, "\\u2029")
      );
    }

    function renderInline(md) {
      if (!md) return "";
      const codePlaceholders = [];
      let text = escapeHtml(md);
      text = text.replace(/`([^`\n]+)`/g, (_, code) => {
        const idx = codePlaceholders.length;
        codePlaceholders.push(`<code>${code}</code>`);
        return `\x00INLINECODE${idx}\x00`;
      });
      const linkPlaceholders = [];
      text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, rawUrl) => {
        const unescapedUrl = rawUrl.replace(/&amp;/g, "&");
        const clean = safeHref(unescapedUrl);
        if (!clean) return label;
        const idx = linkPlaceholders.length;
        linkPlaceholders.push(`<a href="${escapeHtml(clean)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
        return `\x00INLINELINK${idx}\x00`;
      });
      text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
      text = text.replace(/\*([^*]+)\*/g, "<em>$1</em>");
      text = text.replace(/\x00INLINELINK(\d+)\x00/g, (_, i) => linkPlaceholders[Number(i)] || "");
      text = text.replace(/\x00INLINECODE(\d+)\x00/g, (_, i) => codePlaceholders[Number(i)] || "");
      return text;
    }

    function platformBadge(p) {
      if (p === "linkedin") return `<span class="badge" style="background:rgba(10,102,194,0.22);color:#7dd3fc;border-color:rgba(10,102,194,0.5);">in LinkedIn</span>`;
      if (p === "gmail") return `<span class="badge" style="background:rgba(234,67,53,0.2);color:#fca5a5;border-color:rgba(234,67,53,0.5);">📧 Gmail</span>`;
      if (p === "research") return `<span class="badge" style="background:rgba(16,185,129,0.2);color:#6ee7b7;border-color:rgba(16,185,129,0.5);">🔬 PubMed / arXiv</span>`;
      if (p === "tech") return `<span class="badge" style="background:rgba(245,158,11,0.2);color:#fcd34d;border-color:rgba(245,158,11,0.5);">💻 GitHub / Tech</span>`;
      if (p === "general") return `<span class="badge" style="background:rgba(168,85,247,0.2);color:#d8b4fe;border-color:rgba(168,85,247,0.45);">📝 عام</span>`;
      return `<span class="badge">𝕏 X</span>`;
    }

    function parseDraftVariants(body) {
      const raw = String(body || "");
      const mShort = raw.match(/<!--\s*VARIANT_SHORT\s*-->([\s\S]*?)<!--\s*END_VARIANT_SHORT\s*-->/);
      const mDeep = raw.match(/<!--\s*VARIANT_DEEP\s*-->([\s\S]*?)<!--\s*END_VARIANT_DEEP\s*-->/);
      if (mShort && mDeep) {
        return { hasVariants: true, short: mShort[1].trim(), deep: mDeep[1].trim() };
      }
      return { hasVariants: false, short: raw.trim(), deep: raw.trim() };
    }

    function getActiveDraftText(it) {
      const v = parseDraftVariants(it.body);
      if (!v.hasVariants) return v.short;
      const choice = selectedVariants[it.path] || "short";
      return choice === "deep" ? v.deep : v.short;
    }

    function charCountBadge(it, customText = null) {
      const text = customText !== null ? customText : getActiveDraftText(it);
      const len = String(text || "").trim().length;
      if ((it.platform || "x") === "x" && it.type !== "thread") {
        const over = len > 280;
        return `<span class="badge ${over ? "overlimit" : ""}" title="حد التغريدة العادية على X هو 280 حرف">${len} / 280 حرف${over ? " ⚠️" : ""}</span>`;
      }
      return `<span class="badge">${len} حرف</span>`;
    }

    function renderMarkdown(md) {
      if (!md) return "";
      const codePlaceholders = [];
      let text = escapeHtml(md);
      text = text.replace(/```(\w*)\r?\n([\s\S]*?)```/g, (_, lang, code) => {
        const idx = codePlaceholders.length;
        codePlaceholders.push(`<pre><code>${code}</code></pre>`);
        return `\x00CODEBLOCK${idx}\x00`;
      });
      text = text.replace(/`([^`\n]+)`/g, (_, code) => {
        const idx = codePlaceholders.length;
        codePlaceholders.push(`<code>${code}</code>`);
        return `\x00CODEBLOCK${idx}\x00`;
      });
      text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, rawUrl) => {
        const unescapedUrl = rawUrl.replace(/&amp;/g, "&");
        const clean = safeHref(unescapedUrl);
        if (!clean) return label;
        return `<a href="${escapeHtml(clean)}" target="_blank" rel="noopener">${label}</a>`;
      });
      text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
      text = text.replace(/\*([^*]+)\*/g, "<em>$1</em>");
      text = text.replace(/\x00CODEBLOCK(\d+)\x00/g, (_, i) => codePlaceholders[Number(i)] || "");

      const lines = text.split(/\r?\n/);
      let out = [];
      let inUl = false;
      let inPre = false;
      let tableRows = [];

      function flushTable() {
        if (!tableRows.length) return;
        const parsed = tableRows.map(r => r.replace(/^\||\|$/g, "").split("|").map(c => c.trim()));
        if (parsed.length >= 2) {
          const head = parsed[0].map(h => `<th>${h}</th>`).join("");
          const bodyRows = parsed.slice(1).filter(r => !r.every(c => /^[-:\s]+$/.test(c)));
          const bodyHtml = bodyRows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("");
          out.push(`<div class="md-table-wrap"><table class="md-table"><thead><tr>${head}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`);
        }
        tableRows = [];
      }

      for (const line of lines) {
        if (line.includes("<pre>")) inPre = true;
        if (inPre) {
          out.push(line);
          if (line.includes("</pre>")) inPre = false;
          continue;
        }
        const trimmed = line.trim();
        if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
          if (inUl) { out.push("</ul>"); inUl = false; }
          tableRows.push(trimmed);
          continue;
        } else {
          flushTable();
        }
        if (/^:::deep(?:\s+(.*))?$/.test(trimmed)) {
          if (inUl) { out.push("</ul>"); inUl = false; }
          const customTitle = trimmed.replace(/^:::deep\s*/, "").trim() || "📖 التقرير التفصيلي + خطوات التطبيق والأرقام والأكواد";
          out.push(`<details class="deep-box"><summary>${customTitle}</summary><div class="deep-body">`);
          continue;
        }
        if (trimmed === ":::") {
          if (inUl) { out.push("</ul>"); inUl = false; }
          out.push(`</div></details>`);
          continue;
        }
        if (/^[-*]\s+/.test(trimmed)) {
          if (!inUl) { out.push("<ul>"); inUl = true; }
          out.push(`<li>${trimmed.replace(/^[-*]\s+/, "")}</li>`);
          continue;
        } else if (inUl) {
          out.push("</ul>");
          inUl = false;
        }
        if (trimmed === "---") out.push(`<hr style="border:none;border-top:1px solid var(--border);margin:14px 0;" />`);
        else if (trimmed.startsWith("### ")) out.push(`<h3>${trimmed.slice(4)}</h3>`);
        else if (trimmed.startsWith("## ")) out.push(`<h2>${trimmed.slice(3)}</h2>`);
        else if (trimmed.startsWith("# ")) out.push(`<h1>${trimmed.slice(2)}</h1>`);
        else if (trimmed.startsWith("&gt; ")) out.push(`<blockquote>${trimmed.slice(5)}</blockquote>`);
        else if (trimmed === "") out.push("");
        else out.push(`<p>${line}</p>`);
      }
      flushTable();
      if (inUl) out.push("</ul>");
      return out.join("\n");
    }

    let _toastTimer = null;
    function showToast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.classList.add("show");
      if (_toastTimer) clearTimeout(_toastTimer);
      _toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
    }

    function copyText(txt, msg = "تم النسخ للحافظة!") {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => showToast(msg)).catch(() => showToast("تعذر النسخ للحافظة."));
      } else {
        showToast("الحافظة غير متاحة.");
      }
    }

    async function apiPost(url, payload) {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "حدث خطأ غير متوقع");
      if (data.data) DATA = data.data;
      renderSidebar();
      render();
      return data;
    }

    async function refreshData() {
      if (!IS_LIVE) return;
      const res = await fetch("/api/data");
      DATA = await res.json();
      renderSidebar();
      render();
      showToast("تم تحديث البيانات!");
    }

    function renderSidebar() {
      const s = DATA.stats;
      const ownerHandle = DATA.accounts_config.owner_handle || "@your_handle";
      const brandTag = DATA.accounts_config.brand_tagline || "Personal AI Command Center";
      document.getElementById("meta-line").textContent = `${ownerHandle} • تحديث ${DATA.generated_at}`;
      document.getElementById("dedup-badge").textContent = `🛡️ الروابط المؤرشفة لمنع التكرار: ${s.seen_urls || 0} • مكتوم: ${s.muted || 0}`;

      const navItems = [
        { id: "today", label: "⚡ اليوم (Today)", count: (s.open_inbox || 0) + (s.pending_drafts || 0) },
        { id: "feed", label: "🔥 الخلاصة الذكية (بطاقات)", count: s.atomic_unread || 0 },
        { id: "playbooks", label: "🛠️ مختبر المشاريع والمقارنات", count: s.playbooks || 0 },
        { id: "drafts", label: "✍️ مسودات للمراجعة", count: s.pending_drafts || 0 },
        { id: "carousel", label: "🎨 استوديو الـ Carousel", count: "PDF" },
        { id: "growth", label: "📈 نمو حسابي وتحليلاته", count: (DATA.growth_metrics && DATA.growth_metrics.posts ? DATA.growth_metrics.posts.length : 0) },
        { id: "weekly", label: "🗓️ رادار الاتجاهات والتقويم", count: s.weekly || 0 },
        { id: "inbox", label: "📩 تنبيهات الرسائل (Inbox)", count: s.open_inbox || 0 },
        { id: "digests", label: "📰 التقارير الكاملة", count: s.digests || 0 },
        { id: "knowledge", label: "🧠 قاعدة المعرفة", count: s.knowledge || 0 },
        { id: "skills", label: "🧩 مهاراتي المثبّتة", count: s.active_skills || 0 },
        { id: "proposals", label: "⚡ مقترحات المهارات", count: s.pending_proposals || 0 },
        { id: "accounts", label: "👥 الحسابات والكتم", count: s.accounts || 0 },
        { id: "settings", label: "⚙️ الإعدادات والأتمتة", count: s.papers || 0 }
      ];

      document.getElementById("nav-list").innerHTML = navItems.map(n => `
        <button class="nav-btn ${activeTab === n.id ? "active" : ""}" onclick="switchTab('${n.id}')">
          <span>${n.label}</span>
          <span class="nav-count">${n.count}</span>
        </button>
      `).join("");
    }

    window.switchTab = function(tab) {
      activeTab = tab;
      editingDraftPath = null;
      editingSkillKey = null;
      if (tab === "proposals") {
        document.getElementById("status-filter").value = "pending";
      } else if (tab === "drafts") {
        document.getElementById("status-filter").value = "all";
      }
      renderSidebar();
      render();
    };

    function filterItems(items) {
      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const plat = document.getElementById("platform-filter").value;
      const dom = document.getElementById("domain-filter").value;
      const st = document.getElementById("status-filter").value;

      return items.filter(it => {
        if (plat !== "all" && (it.platform || "x") !== plat) return false;
        if (dom !== "all") {
          const doms = [it.domain, ...(it.domains || [])].filter(Boolean);
          if (!doms.includes(dom)) return false;
        }
        if ((activeTab === "drafts" || activeTab === "proposals") && st !== "all") {
          if ((it.status || "pending") !== st) return false;
        }
        if (q) {
          const hay = `${it.title} ${it.body} ${(it.tags || []).join(" ")} ${it.source} ${it.sender || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    }

    function renderToday() {
      const s = DATA.stats;
      const openInbox = (DATA.inbox || []).filter(i => (i.status || "open") === "open");
      const pendingProposals = (DATA.proposals || []).filter(p => (p.status || "pending") === "pending");
      const unreadFeed = (DATA.atomic_items || []).filter(i => !i.read).slice(0, 5);
      const starredFeed = (DATA.atomic_items || []).filter(i => i.starred).slice(0, 3);
      const pendingDrafts = (DATA.drafts || []).filter(d => (d.status || "pending") === "pending").slice(0, 4);
      const topPlaybooks = (DATA.playbooks || []).slice(0, 3);
      const gm = DATA.growth_metrics || { snapshots: [] };
      const liSnap = (gm.snapshots || []).find(x => x.platform === "linkedin");
      const xSnap = (gm.snapshots || []).find(x => x.platform === "x");

      const quickBar = `
        <div class="quick-bar">
          <div style="font-size:0.88rem;font-weight:700;color:var(--muted);">⚡ روتين الـ 5 دقائق الصباحي — إجراءات فورية:</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${IS_LIVE ? `<button class="btn btn-sm btn-primary" onclick="syncExternalNow()">🔄 اسحب الجديد الآن</button>` : ""}
            <button class="btn btn-sm btn-success" onclick="showNewDraftForm=true;switchTab('drafts');">➕ مسودة جديدة</button>
            <button class="btn btn-sm" onclick="switchTab('carousel')">🎨 استوديو الـ Carousel</button>
            <button class="btn btn-sm" onclick="feedFilterTab='research';switchTab('feed');">📚 جلب مرجع APA</button>
          </div>
        </div>
      `;

      const kpis = `
        <div class="stats-grid">
          <div class="stat-card clickable" onclick="feedFilterTab='unread';switchTab('feed');">
            <div class="stat-label">🔥 بطاقات غير مقروءة</div>
            <div class="stat-value">${s.atomic_unread || 0}</div>
          </div>
          <div class="stat-card clickable" onclick="draftStatusTab='pending';switchTab('drafts');">
            <div class="stat-label">✍️ مسودات جاهزة للنشر</div>
            <div class="stat-value">${s.pending_drafts || 0}</div>
          </div>
          <div class="stat-card clickable" onclick="switchTab('proposals');">
            <div class="stat-label">⚡ مقترحات مهارات معلّقة</div>
            <div class="stat-value">${s.pending_proposals || 0}</div>
          </div>
          <div class="stat-card clickable" onclick="switchTab('playbooks');">
            <div class="stat-label">🛠️ مشاريع Action Lab</div>
            <div class="stat-value">${s.playbooks || 0}</div>
          </div>
          <div class="stat-card clickable" onclick="switchTab('growth');">
            <div class="stat-label">📈 نمو LinkedIn & X</div>
            <div class="stat-value" style="font-size:1.15rem;margin-top:8px;">in ${liSnap ? liSnap.followers : "—"} • 𝕏 ${xSnap ? xSnap.followers : "—"}</div>
          </div>
        </div>
      `;

      // Pipeline Health Banner (shown when any source failed/rate-limited or items await retry/quarantine)
      const ledgerSum = DATA.ledger_summary || { sources: [], retry_pending: 0, quarantined: 0 };
      const unhealthySources = (ledgerSum.sources || []).filter(src => src.status === "error" || src.status === "rate_limited");
      let healthBanner = "";
      if (unhealthySources.length || (ledgerSum.retry_pending || 0) > 0 || (ledgerSum.quarantined || 0) > 0) {
        const srcRows = unhealthySources.map(src => `
          <div class="account-item">
            <span><strong>⚠️ ${escapeHtml(src.source_channel)}</strong> — ${escapeHtml(src.status)}${src.error_message ? `: ${escapeHtml(src.error_message)}` : ""}</span>
            <span class="badge discarded">${escapeHtml(src.recorded_at || "")}</span>
          </div>
        `).join("");
        healthBanner = `
          <div class="card" style="margin-bottom:16px;border-color:rgba(239,68,68,0.5);">
            <div class="card-header">
              <h3 class="card-title">🩺 صحة مسار الرصد (Pipeline Health)</h3>
              <div class="badges">
                ${(ledgerSum.retry_pending || 0) > 0 ? `<span class="badge pending">إعادة محاولة: ${ledgerSum.retry_pending}</span>` : ""}
                ${(ledgerSum.quarantined || 0) > 0 ? `<span class="badge discarded">معزول: ${ledgerSum.quarantined}</span>` : ""}
              </div>
            </div>
            ${srcRows || `<p style="color:var(--muted);font-size:0.86rem;">توجد عناصر بانتظار إعادة المعالجة في سجل الاستيعاب (Ingestion Ledger).</p>`}
          </div>
        `;
      }

      // Conditional Attention Banner (only shown if Inbox alerts OR Pending Skill Proposals exist)
      let attentionBanner = "";
      if (openInbox.length || pendingProposals.length) {
        const inboxRows = openInbox.map(it => `
          <div class="account-item">
            <div>
              <strong>📩 ${escapeHtml(it.title)}</strong>
              <span class="badge discarded" style="margin-inline-start:6px;">${it.priority === "high" ? "عاجل" : "رسالة"}</span>
            </div>
            <div style="display:flex;gap:6px;">
              ${safeHref(it.source) ? `<a href="${escapeHtml(safeHref(it.source))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-primary">فتح ↗</a>` : ""}
              ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="updateInboxStatus('${jsStr(it.path)}', 'done')">✅ تم</button>` : ""}
            </div>
          </div>
        `).join("");

        const propRows = pendingProposals.map(p => `
          <div class="account-item">
            <div>
              <strong>⚡ مقترح مهارة: <code>${escapeHtml(p.skill_name || p.title)}</code></strong>
              <span class="badge pending" style="margin-inline-start:6px;">بانتظار الاعتماد</span>
            </div>
            <div style="display:flex;gap:6px;">
              <button class="btn btn-sm" onclick="switchTab('proposals')">مراجعة</button>
              ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="handleProposal('${jsStr(p.path)}', 'approve')">⚡ اعتماد وتثبيت</button>` : ""}
            </div>
          </div>
        `).join("");

        attentionBanner = `
          <div class="card" style="margin-bottom:16px;border-color:rgba(245,158,11,0.55);">
            <div class="card-header" style="margin-bottom:6px;">
              <h3 class="card-title">🔔 يحتاج قرارك الآن (${openInbox.length + pendingProposals.length})</h3>
            </div>
            ${inboxRows}${propRows}
          </div>
        `;
      }

      const feedPanel = `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">🔥 أهم 5 بطاقات غير مقروءة</h3>
            <button class="btn btn-sm" onclick="feedFilterTab='unread';switchTab('feed');">عرض الكل (${s.atomic_unread || 0})</button>
          </div>
          ${unreadFeed.length ? unreadFeed.map(it => `
            <div class="account-item" style="flex-direction:column;align-items:stretch;">
              <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
                <strong style="font-size:0.88rem;">${escapeHtml(it.title)}</strong>
                ${platformBadge(it.platform)}
              </div>
              <div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap;">
                ${IS_LIVE ? `
                  <button class="btn btn-sm ${it.starred ? "btn-primary" : ""}" onclick="toggleItemState('${it.id}', 'starred', ${!it.starred})">${it.starred ? "⭐" : "☆"}</button>
                  <button class="btn btn-sm" onclick="toggleItemState('${it.id}', 'read', true)">✓ مقروء</button>
                  <button class="btn btn-sm" onclick="promoteItem('${it.id}', 'draft')">✍️ لمسودة</button>
                ` : ""}
                ${safeHref(it.url) ? `<a href="${escapeHtml(safeHref(it.url))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-primary">المصدر ↗</a>` : ""}
              </div>
            </div>
          `).join("") : `<p style="color:var(--muted);">ممتاز! قرأت كل البطاقات الجديدة 🎉</p>`}
        </div>
      `;

      const allPending = (DATA.drafts || []).filter(d => (d.status || "pending") === "pending");
      const todayLaneBtns = DRAFT_LANES.slice(0, 4).map(l => {
        const cnt = allPending.filter(d => classifyDraftLane(d) === l.key).length;
        return `<button class="btn btn-sm" style="border-inline-start:3px solid ${l.accent};" onclick="draftStatusTab='pending';draftLaneTab='${l.key}';switchTab('drafts');">${l.short} (${cnt})</button>`;
      }).join("");

      const draftsPanel = `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">✍️ طابور النشر السريع (جاهز الآن)</h3>
            <button class="btn btn-sm" onclick="draftStatusTab='pending';draftLaneTab='all';switchTab('drafts');">كل المسودات (${s.pending_drafts})</button>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;">
            ${todayLaneBtns}
          </div>
          ${pendingDrafts.length ? pendingDrafts.map(it => {
            const lane = DRAFT_LANES.find(l => l.key === classifyDraftLane(it)) || DRAFT_LANES[0];
            return `
            <div class="account-item" style="flex-direction:column;align-items:stretch;border-inline-start:3px solid ${lane.accent};">
              <div style="display:flex;justify-content:space-between;gap:6px;align-items:center;flex-wrap:wrap;">
                <strong style="font-size:0.88rem;">${escapeHtml(it.title)}</strong>
                <div class="badges"><span class="badge" style="background:${lane.accent}22;color:${lane.accent};border-color:${lane.accent}55;">${lane.badge}</span>${charCountBadge(it)}</div>
              </div>
              <div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap;">
                <button class="btn btn-sm btn-primary" onclick="copyAndOpenByPath('${jsStr(it.path)}')">📋 نسخ وفتح المصدر ↗</button>
                <button class="btn btn-sm" onclick="sendToCarouselByPath('${jsStr(it.path)}')">🎨 Carousel</button>
                ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="updateDraftStatus('${jsStr(it.path)}', 'posted')">🚀 تم النشر</button>` : ""}
              </div>
            </div>
          `; }).join("") : `<p style="color:var(--muted);">لا توجد مسودات معلّقة حالياً.</p>`}
        </div>
      `;

      const playbooksMini = `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">🛠️ أبرز مشاريع وأدلة Action Lab</h3>
            <button class="btn btn-sm btn-primary" onclick="switchTab('playbooks')">فتح المختبر (${s.playbooks || 0})</button>
          </div>
          ${topPlaybooks.length ? topPlaybooks.map(pb => `
            <div class="account-item">
              <strong style="font-size:0.86rem;">${escapeHtml(pb.title)}</strong>
              <span class="badge ai-agents">${pb.action_type === "project" ? "🚀 مشروع" : (pb.action_type === "comparison" ? "⚖️ مقارنة" : "📋 دليل")}</span>
            </div>
          `).join("") : `<p style="color:var(--muted);">لا توجد أدلة عملية بعد.</p>`}
        </div>
      `;

      const starredAndPlanMini = `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">⭐ مفضلتك وخطة الأسبوع المختصرة</h3>
            <button class="btn btn-sm" onclick="switchTab('weekly')">فتح الرادار والتقويم</button>
          </div>
          ${starredFeed.length ? starredFeed.map(st => `
            <div class="account-item">
              <span style="font-size:0.85rem;">⭐ ${escapeHtml(st.title)}</span>
              ${safeHref(st.url) ? `<a href="${escapeHtml(safeHref(st.url))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm">فتح ↗</a>` : ""}
            </div>
          `).join("") : `
            <div class="account-item" style="flex-direction:column;align-items:flex-start;">
              <strong style="font-size:0.86rem;">🎯 تركيز الأسبوع (W48):</strong>
              <span style="font-size:0.83rem;color:var(--muted);">1) Clinical Ontologies + FHIR RAG • 2) أمان الـ Ambient AI والجرعات • 3) النماذج الطبية المحلية</span>
              <span style="font-size:0.8rem;color:#a5b4fc;margin-top:4px;">اضغط ☆ على أي بطاقة مهمة لتظهر هنا دائماً في مفضلتك.</span>
            </div>
          `}
        </div>
      `;

      const ownerHandle = (DATA.accounts_config && DATA.accounts_config.owner_handle) || "";
      const needsSetup = !ownerHandle || ownerHandle === "@your_handle";
      const setupWizard = (IS_LIVE && needsSetup) ? `
        <form class="card" style="margin-bottom:16px;border-color:var(--accent);" onsubmit="saveProfileForm(event, 'wiz')">
          <h3 class="card-title" style="margin-bottom:8px;">🚀 أهلاً بك! معالج الإعداد السريع (خطوة واحدة بدون تعديل أي ملف JSON)</h3>
          <p style="font-size:0.85rem;color:var(--muted);margin-top:0;">أدخل بياناتك الأساسية ليتم تخصيص الداشبورد والـ Carousel ومصادر الرصد باسمك وهويتك فوراً:</p>
          <div class="inline-form" style="border:none;padding:0;margin-bottom:8px;">
            <div><label>الاسم</label><input id="wiz-name" placeholder="مثال: Ahmed Ali" required /></div>
            <div><label>حساب X (@handle)</label><input id="wiz-handle" placeholder="@your_handle" required /></div>
            <div><label>التخصص / الشعار (Tagline)</label><input id="wiz-tagline" placeholder="AI, Research & Automation" required /></div>
            <div><label>رابط LinkedIn (اختياري)</label><input id="wiz-li" placeholder="https://www.linkedin.com/in/..." /></div>
            <div><button type="submit" class="btn btn-primary" style="width:100%;">✨ حفظ والبدء الآن</button></div>
          </div>
        </form>
      ` : "";

      return setupWizard + quickBar + kpis + healthBanner + attentionBanner + `<div class="today-grid">${feedPanel}${draftsPanel}</div>` + `<div class="today-grid">${playbooksMini}${starredAndPlanMini}</div>`;
    }

    function classifyDraftLane(d) {
      const p = String(d.platform || "x").toLowerCase();
      const t = String(d.type || "").toLowerCase();
      if (t === "dm_reply" || t === "email_reply" || t === "general" || p === "general" || p === "gmail") {
        return "other";
      }
      if (p === "linkedin") {
        return (t === "comment" || t === "reply") ? "li_comments" : "li_posts";
      }
      return (t === "reply" || t === "quote") ? "x_replies" : "x_posts";
    }

    const DRAFT_LANES = [
      { key: "x_replies",   label: "💬 ردود واقتباسات X",      short: "ردود X",           accent: "#38bdf8", badge: "𝕏 رد / اقتباس",       rewriteStyle: "x_reply" },
      { key: "x_posts",     label: "✍️ بوستات وثريدات X",      short: "بوستات X",         accent: "#818cf8", badge: "𝕏 منشور / ثريد مقترح", rewriteStyle: "x_post" },
      { key: "li_comments", label: "💬 تعليقات LinkedIn",      short: "تعليقات LinkedIn", accent: "#0ea5e9", badge: "in تعليق مقترح",      rewriteStyle: "li_comment" },
      { key: "li_posts",    label: "📝 منشورات LinkedIn",      short: "منشورات LinkedIn", accent: "#10b981", badge: "in منشور مقترح",      rewriteStyle: "linkedin" },
      { key: "other",       label: "✉️ رسائل خاصة / عام",      short: "رسائل / عام",      accent: "#a855f7", badge: "✉️ رسالة / عام",      rewriteStyle: "li_comment" }
    ];

    function renderDraftCard(it, cardIdx) {
      const lane = DRAFT_LANES.find(l => l.key === classifyDraftLane(it)) || DRAFT_LANES[0];
      const isEditing = editingDraftPath === it.path;
      const variants = parseDraftVariants(it.body);
      const curVar = selectedVariants[it.path] || "short";
      const activeText = variants.hasVariants ? (curVar === "deep" ? variants.deep : variants.short) : variants.short;

      const domainBadges = (it.domains || []).filter(Boolean).map(d =>
        `<span class="badge ${d}">${DOMAIN_LABELS[d] || d}</span>`
      ).join("");
      const laneBadge = `<span class="badge" style="background:${lane.accent}22;color:${lane.accent};border-color:${lane.accent}66;font-weight:700;">${lane.badge}</span>`;

      const contextBox = it.context ? `
        <div style="background:var(--surface-2);border-inline-start:3px solid ${lane.accent};padding:7px 12px;border-radius:6px;margin-bottom:10px;font-size:0.84rem;color:var(--muted);">
          <strong style="color:var(--text);">📌 السياق / بترد على إيه:</strong> ${escapeHtml(it.context)}
        </div>
      ` : "";

      const variantToggle = (!isEditing && variants.hasVariants) ? `
        <div style="display:flex;gap:6px;margin-bottom:10px;">
          <button class="btn btn-sm ${curVar === "short" ? "btn-primary" : ""}" onclick="setDraftVariant('${jsStr(it.path)}', 'short')">⚡ قصير وسريع</button>
          <button class="btn btn-sm ${curVar === "deep" ? "btn-primary" : ""}" onclick="setDraftVariant('${jsStr(it.path)}', 'deep')">🧠 أعمق شوية</button>
        </div>
      ` : "";

      const bodyHtml = isEditing
        ? `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
             <span style="font-size:0.8rem;color:var(--muted);">تعديل النص مباشرة</span>
             <span id="edit-counter-${cardIdx}">${charCountBadge(it, it.body)}</span>
           </div>
           <textarea id="draft-editor-${cardIdx}" oninput="updateEditCounter(${cardIdx}, '${jsStr(it.platform || "x")}', '${jsStr(it.type || "")}')">${escapeHtml(it.body)}</textarea>
           <div style="margin-top:8px;display:flex;gap:8px;">
             <button class="btn btn-sm btn-primary" onclick="saveDraftEdit('${jsStr(it.path)}', ${cardIdx})">💾 حفظ التعديل</button>
             <button class="btn btn-sm" onclick="cancelDraftEdit()">إلغاء</button>
           </div>`
        : `${variantToggle}<div class="md-content">${renderMarkdown(activeText)}</div>`;

      const isPrivateDraft = (it.type === "dm_reply" || it.type === "email_reply" || (it.platform || "") === "gmail" || it.privacy === "private");
      const liveControls = IS_LIVE ? `
        <button class="btn btn-sm" onclick="startDraftEdit('${jsStr(it.path)}')">✏️ تعديل</button>
        ${isPrivateDraft ? "" : `<button class="btn btn-sm" onclick="aiRewriteDraft('${jsStr(it.path)}', '${jsStr(lane.rewriteStyle)}')">🪄 أعد الصياغة (عامية مصرية)</button>`}
        ${isPrivateDraft ? "" : `<button class="btn btn-sm" onclick="sendToCarouselByPath('${jsStr(it.path)}')">🎨 لـ Carousel</button>`}
        <button class="btn btn-sm btn-success" onclick="updateDraftStatus('${jsStr(it.path)}', 'approved')">✅ اعتماد</button>
        <button class="btn btn-sm btn-success" onclick="updateDraftStatus('${jsStr(it.path)}', 'posted')">🚀 تم النشر</button>
        <button class="btn btn-sm btn-danger" onclick="updateDraftStatus('${jsStr(it.path)}', 'discarded')">🗑️ رفض</button>
      ` : "";

      return `
        <article class="card" style="border-inline-start:4px solid ${lane.accent};">
          <div class="card-header">
            <h2 class="card-title">${escapeHtml(it.title)}</h2>
            <div class="badges">
              ${laneBadge}
              ${charCountBadge(it, activeText)}
              ${domainBadges}
              <span class="badge ${it.status || "pending"}">${it.status || "pending"}</span>
            </div>
          </div>
          ${contextBox}
          ${bodyHtml}
          <div class="card-actions">
            <button class="btn btn-sm btn-primary" onclick="openPublishComposer('${jsStr(it.path)}')">🚀 افتح نافذة النشر الجاهزة ${variants.hasVariants ? (curVar === "deep" ? "(الأعمق)" : "(القصير)") : ""} ↗</button>
            <button class="btn btn-sm" onclick="copyByPath('${jsStr(it.path)}')">📋 نسخ فقط</button>
            ${liveControls}
          </div>
        </article>
      `;
    }

    function renderDrafts() {
      const allDrafts = DATA.drafts || [];
      const counts = {
        pending: allDrafts.filter(d => (d.status || "pending") === "pending").length,
        approved: allDrafts.filter(d => d.status === "approved").length,
        posted: allDrafts.filter(d => d.status === "posted").length,
        discarded: allDrafts.filter(d => d.status === "discarded").length,
        all: allDrafts.length
      };

      const baseItems = draftStatusTab === "all"
        ? allDrafts
        : allDrafts.filter(d => (d.status || "pending") === draftStatusTab);
      const filteredBase = filterItems(baseItems);

      const laneCounts = {};
      DRAFT_LANES.forEach(l => { laneCounts[l.key] = 0; });
      filteredBase.forEach(d => { laneCounts[classifyDraftLane(d)] = (laneCounts[classifyDraftLane(d)] || 0) + 1; });

      const statusBar = `
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;margin-bottom:12px;">
          <div style="display:flex;flex-wrap:wrap;gap:6px;">
            <button class="btn btn-sm ${draftStatusTab === "pending" ? "btn-primary" : ""}" onclick="setDraftStatusTab('pending')">⏳ بانتظار المراجعة (${counts.pending})</button>
            <button class="btn btn-sm ${draftStatusTab === "approved" ? "btn-primary" : ""}" onclick="setDraftStatusTab('approved')">✅ معتمد (${counts.approved})</button>
            <button class="btn btn-sm ${draftStatusTab === "posted" ? "btn-primary" : ""}" onclick="setDraftStatusTab('posted')">🚀 تم النشر (${counts.posted})</button>
            <button class="btn btn-sm ${draftStatusTab === "discarded" ? "btn-primary" : ""}" onclick="setDraftStatusTab('discarded')">🗑️ مرفوض (${counts.discarded})</button>
            <button class="btn btn-sm ${draftStatusTab === "all" ? "btn-primary" : ""}" onclick="setDraftStatusTab('all')">الكل (${counts.all})</button>
          </div>
          ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="toggleNewDraftForm()">${showNewDraftForm ? "✕ إغلاق المحرر" : "➕ مسودة جديدة (X / LinkedIn)"}</button>` : ""}
        </div>
      `;

      const sm = DATA.style_memory || { total: 0, edited_count: 0, recent: [] };
      const styleMemBar = `
        <div style="margin-bottom:12px;padding:10px 14px;background:var(--surface);border:1px solid var(--border);border-inline-start:4px solid #10b981;border-radius:10px;">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;">
            <div style="font-size:0.84rem;color:var(--text);">
              🧠 <strong>ذاكرة الأسلوب (Self-Learning Voice):</strong>
              <span class="badge" style="background:rgba(16,185,129,0.18);color:#6ee7b7;border-color:rgba(16,185,129,0.45);margin-inline-start:6px;">${sm.total || 0} أمثلة متعلّمة</span>
              ${sm.edited_count ? `<span class="badge" style="margin-inline-start:4px;">✏️ ${sm.edited_count} معدّل بيدك</span>` : ""}
              <span style="color:var(--muted);font-size:0.78rem;margin-inline-start:6px;">أي تعديل أو اعتماد لمسودة بيتحفظ تلقائياً عشان الـ AI يكتب بنفس أسلوبك المصري المرة الجاية.</span>
            </div>
            <div style="display:flex;gap:6px;">
              ${(sm.total || 0) > 0 ? `<button class="btn btn-sm" onclick="toggleStyleMemoryPreview()">${showStyleMemory ? "إخفاء الأمثلة" : "عرض الأمثلة"}</button>` : ""}
              ${(IS_LIVE && (sm.total || 0) > 0) ? `<button class="btn btn-sm btn-danger" onclick="clearStyleMemory()">🗑️ تصفير</button>` : ""}
            </div>
          </div>
          ${(showStyleMemory && (sm.recent || []).length) ? `
            <div style="margin-top:10px;display:grid;gap:6px;border-top:1px solid var(--border);padding-top:10px;">
              ${sm.recent.map(ex => `
                <div style="font-size:0.8rem;padding:7px 10px;background:var(--surface-2);border-radius:8px;color:var(--muted);">
                  <strong style="color:var(--text);">${escapeHtml(ex.title || ex.lane)}</strong>
                  <span class="badge" style="margin-inline-start:6px;">${escapeHtml(ex.lane)}</span>
                  ${ex.was_edited ? `<span class="badge" style="margin-inline-start:4px;">✏️ معدّل</span>` : ""}
                  <div style="margin-top:4px;color:var(--text);white-space:pre-line;">${escapeHtml((ex.text || "").slice(0, 220))}${(ex.text || "").length > 220 ? "..." : ""}</div>
                </div>
              `).join("")}
            </div>
          ` : ""}
        </div>
      `;

      const laneBar = `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:8px;margin-bottom:18px;padding:10px;background:var(--surface);border:1px solid var(--border);border-radius:12px;">
          <button class="btn btn-sm ${draftLaneTab === "all" ? "btn-primary" : ""}" style="justify-content:center;padding:9px 10px;" onclick="setDraftLaneTab('all')">
            📋 الكل مقسّم (${filteredBase.length})
          </button>
          ${DRAFT_LANES.filter(l => l.key !== "other" || laneCounts[l.key] > 0).map(l => `
            <button class="btn btn-sm ${draftLaneTab === l.key ? "btn-primary" : ""}" style="justify-content:center;padding:9px 10px;border-inline-start:3px solid ${l.accent};" onclick="setDraftLaneTab('${l.key}')">
              ${l.label} (${laneCounts[l.key] || 0})
            </button>
          `).join("")}
        </div>
      `;

      const newForm = (IS_LIVE && showNewDraftForm) ? `
        <form class="card" style="margin-bottom:18px;" onsubmit="createNewDraft(event)">
          <h3 class="card-title" style="margin-bottom:12px;">➕ إنشاء مسودة جديدة</h3>
          <div class="inline-form" style="border:none;padding:0;margin-bottom:10px;">
            <div>
              <label>المنصة</label>
              <select id="nd-platform" onchange="updateNewDraftCounter()">
                <option value="x">𝕏 X (Twitter)</option>
                <option value="linkedin">in LinkedIn</option>
                <option value="general">📝 عام / رسالة</option>
              </select>
            </div>
            <div>
              <label>النوع</label>
              <select id="nd-type" onchange="updateNewDraftCounter()">
                <option value="reply">رد على تغريدة (X)</option>
                <option value="original">بوست / تغريدة أصلية (X)</option>
                <option value="thread">ثريد (X)</option>
                <option value="comment">تعليق على منشور (LinkedIn)</option>
                <option value="post">منشور مقترح (LinkedIn)</option>
                <option value="general">محتوى / رسالة عامة</option>
              </select>
            </div>
            <div>
              <label>المجال</label>
              <select id="nd-domain">
                <option value="research-nursing">المعلوماتية الصحية والبحث</option>
                <option value="ai-agents">AI & Agents</option>
                <option value="automation">الإنتاجية والأتمتة</option>
              </select>
            </div>
            <div><label>العنوان</label><input id="nd-title" placeholder="عنوان مختصر للمسودة..." required /></div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;">
            <div><label style="font-size:0.78rem;color:var(--muted);">سياق المنشور الأصلي (اختياري)</label><input id="nd-context" class="input" style="width:100%;" placeholder="بترد على إيه؟ (سطر واحد)" /></div>
            <div><label style="font-size:0.78rem;color:var(--muted);">رابط المصدر (اختياري)</label><input id="nd-source" class="input" style="width:100%;" placeholder="https://..." /></div>
          </div>
          <label style="font-size:0.78rem;color:var(--muted);display:flex;justify-content:space-between;margin-bottom:4px;">
            <span>نص المسودة (عامية مصرية مهنية + مصطلحات تقنية)</span>
            <span id="nd-counter" class="badge">0 / 280 حرف</span>
          </label>
          <textarea id="nd-body" required oninput="updateNewDraftCounter()" placeholder="اكتب فكرتك هنا بشكل طبيعي..."></textarea>
          <div style="margin-top:10px;display:flex;gap:8px;">
            <button type="submit" class="btn btn-primary">💾 حفظ المسودة</button>
            <button type="button" class="btn" onclick="toggleNewDraftForm()">إلغاء</button>
          </div>
        </form>
      ` : "";

      if (!filteredBase.length) return statusBar + styleMemBar + laneBar + newForm + `<div class="empty">لا توجد مسودات في هذا القسم حالياً.</div>`;

      let globalIdx = 0;
      if (draftLaneTab === "all") {
        const sections = DRAFT_LANES.map(lane => {
          const group = filteredBase.filter(d => classifyDraftLane(d) === lane.key);
          if (!group.length) return "";
          return `
            <section style="margin-bottom:26px;">
              <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 14px;margin-bottom:12px;background:var(--surface);border:1px solid var(--border);border-inline-start:5px solid ${lane.accent};border-radius:10px;">
                <h3 style="margin:0;font-size:1rem;color:var(--text);">${lane.label}</h3>
                <span class="badge" style="background:${lane.accent}22;color:${lane.accent};border-color:${lane.accent}55;">${group.length} مسودة</span>
              </div>
              <div class="cards">${group.map(it => renderDraftCard(it, globalIdx++)).join("")}</div>
            </section>
          `;
        }).join("");
        return statusBar + styleMemBar + laneBar + newForm + sections;
      }

      const items = filteredBase.filter(d => classifyDraftLane(d) === draftLaneTab);
      if (!items.length) return statusBar + styleMemBar + laneBar + newForm + `<div class="empty">لا توجد مسودات في هذا المسار حالياً.</div>`;
      return statusBar + styleMemBar + laneBar + newForm + `<div class="cards">${items.map(it => renderDraftCard(it, globalIdx++)).join("")}</div>`;
    }

    function renderInbox() {
      const topBar = IS_LIVE ? `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:14px;">
          <span style="font-size:0.84rem;color:var(--muted);">يسحب أحدث رسائل Gmail مباشرة عبر IMAP (باستخدام Gmail و App Password من الإعدادات).</span>
          <button class="btn btn-sm btn-success" onclick="syncImapNow()">📧 سحب أحدث الإيميلات الآن (Gmail IMAP)</button>
        </div>
      ` : "";
      const items = filterItems(DATA.inbox || []);
      if (!items.length) return topBar + `<div class="empty">لا توجد تنبيهات رسائل حالياً.</div>`;

      return topBar + `<div class="cards">${items.map(it => {
        const prioBadge = it.priority === "high"
          ? `<span class="badge discarded">🔥 أولوية عالية</span>`
          : `<span class="badge">متوسطة</span>`;
        const statusCls = it.status === "done" ? "done" : (it.status === "archived" ? "discarded" : "pending");
        const liveBtns = IS_LIVE ? `
          <button class="btn btn-sm btn-success" onclick="updateInboxStatus('${jsStr(it.path)}', 'done')">✅ تم التنفيذ</button>
          <button class="btn btn-sm" onclick="updateInboxStatus('${jsStr(it.path)}', 'archived')">📦 أرشفة</button>
        ` : "";

        return `
          <article class="card">
            <div class="card-header">
              <h2 class="card-title">${escapeHtml(it.title)}</h2>
              <div class="badges">
                ${platformBadge(it.platform)}
                ${prioBadge}
                ${it.sender ? `<span class="badge">👤 ${escapeHtml(it.sender)}</span>` : ""}
                <span class="badge ${statusCls}">${escapeHtml(it.status || "open")}</span>
              </div>
            </div>
            <div class="md-content">${renderMarkdown(it.body)}</div>
            <div class="card-actions">
              ${safeHref(it.source) ? `<a href="${escapeHtml(safeHref(it.source))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-primary">فتح المحادثة ↗</a>` : ""}
              ${liveBtns}
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    function renderSkills() {
      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const stateFilter = document.getElementById("skill-state-filter").value;
      const allSkills = DATA.installed_skills || [];
      const activeSkills = allSkills.filter(sk => sk.state === "active");
      const usageMap = (DATA.skill_usage && DATA.skill_usage.skills) ? DATA.skill_usage.skills : {};

      if (!skillRunnerKey && activeSkills.length) {
        skillRunnerKey = `${activeSkills[0].scope}:${activeSkills[0].state}:${activeSkills[0].name}`;
      }

      const runnerPanel = IS_LIVE ? `
        <div id="skill-runner-box" class="card" style="margin-bottom:20px;border-inline-start:4px solid var(--accent);">
          <div class="card-header" style="margin-bottom:10px;">
            <h3 class="card-title">⚡ معمل تشغيل المهارات الحي (Live Skill Runner)</h3>
            <span class="badge approved">تطبيق فعلي لقواعد SKILL.md عبر AI</span>
          </div>
          <p style="margin:0 0 12px;font-size:0.84rem;color:var(--muted);">اختار أي مهارة مثبّتة، الصق نص أو مسودة أو ملخص ورقة بحثية، وشغّلها فوراً عشان تتأكد إنها شغالة وتستفيد منها عملياً.</p>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;">
            <div>
              <label style="font-size:0.78rem;color:var(--muted);display:block;margin-bottom:4px;">1) اختار المهارة النشطة</label>
              <select id="sr-skill" class="input" style="width:100%;" onchange="skillRunnerKey=this.value;">
                ${activeSkills.map(sk => {
                  const k = `${sk.scope}:${sk.state}:${sk.name}`;
                  return `<option value="${escapeHtml(k)}" ${skillRunnerKey === k ? "selected" : ""}>${escapeHtml(sk.name)} (${sk.scope === "global" ? "عالمية" : "المشروع"})</option>`;
                }).join("")}
              </select>
            </div>
            <div>
              <label style="font-size:0.78rem;color:var(--muted);display:block;margin-bottom:4px;">أو اسحب نص من مسوداتك الحالية (اختياري)</label>
              <select id="sr-draft-pick" class="input" style="width:100%;" onchange="loadDraftIntoSkillRunner(this.value)">
                <option value="">— اختر مسودة لتجربة المهارة عليها —</option>
                ${(DATA.drafts || []).slice(0, 15).map(d => `<option value="${escapeHtml(d.path)}">${escapeHtml((d.title || "").slice(0, 65))}</option>`).join("")}
              </select>
            </div>
          </div>
          <textarea id="sr-input" placeholder="الصق هنا النص، المسودة، ملخص الورقة، أو المعمارية اللي عايز تطبّق عليها المهارة..." oninput="skillRunnerInput=this.value" style="min-height:110px;">${escapeHtml(skillRunnerInput)}</textarea>
          <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap;align-items:center;">
            <button class="btn btn-primary" onclick="runSkillLive()" ${skillRunnerBusy ? "disabled" : ""}>${skillRunnerBusy ? "⏳ جاري تشغيل المهارة..." : "⚡ تشغيل المهارة الآن"}</button>
            ${skillRunnerOutput ? `
              <button class="btn btn-sm" onclick="copyText(skillRunnerOutput, 'تم نسخ نتيجة المهارة!')">📋 نسخ النتيجة</button>
              <button class="btn btn-sm btn-success" onclick="saveSkillOutput('draft')">✍️ حفظ كمسودة</button>
              <button class="btn btn-sm" onclick="saveSkillOutput('knowledge')">🧠 حفظ في قاعدة المعرفة</button>
            ` : ""}
          </div>
          ${skillRunnerOutput ? `
            <div style="margin-top:14px;padding:14px;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;">
              <div style="font-size:0.8rem;color:#6ee7b7;margin-bottom:6px;font-weight:700;">✅ نتيجة تشغيل المهارة:</div>
              <div class="md-content">${renderMarkdown(skillRunnerOutput)}</div>
            </div>
          ` : ""}
        </div>
      ` : "";

      const items = allSkills.filter(sk => {
        if (stateFilter !== "all" && sk.state !== stateFilter) return false;
        if (q) {
          const hay = `${sk.name} ${sk.display_name} ${sk.description} ${sk.body}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      if (!items.length) return runnerPanel + `<div class="empty">لا توجد مهارات في هذا التصنيف حالياً.</div>`;

      return runnerPanel + `<div class="cards">${items.map((sk, idx) => {
        const key = `${sk.scope}:${sk.state}:${sk.name}`;
        const isEditing = editingSkillKey === key;
        const u = usageMap[sk.name] || { uses: 0, last_used: "" };
        const usageBadge = u.uses > 0
          ? `<span class="badge approved" title="آخر تشغيل: ${escapeHtml(u.last_used)}">🔥 استُخدمت ${u.uses} مرة</span>`
          : `<span class="badge">⚪ لم تُجرّب بعد</span>`;
        const scopeBadge = sk.scope === "global"
          ? `<span class="badge ai-agents">🌍 عالمية (كل المشاريع)</span>`
          : `<span class="badge research-nursing">📁 مشروع d:\\manager</span>`;
        const stateBadge = sk.state === "active"
          ? `<span class="badge approved">🟢 مفعّلة</span>`
          : (sk.state === "disabled" ? `<span class="badge pending">⏸️ معطّلة مؤقتاً</span>` : `<span class="badge discarded">🗑️ في سلة المهملات</span>`);

        const bodyHtml = isEditing
          ? `<textarea id="skill-editor-${idx}" style="min-height:240px;direction:ltr;text-align:left;font-family:Consolas,monospace;font-size:0.84rem;">${escapeHtml(sk.raw)}</textarea>
             <div style="margin-top:8px;display:flex;gap:8px;">
               <button class="btn btn-sm btn-primary" onclick="saveSkillEdit('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', ${idx})">💾 حفظ SKILL.md</button>
               <button class="btn btn-sm" onclick="cancelSkillEdit()">إلغاء</button>
             </div>`
          : `<p style="color:var(--muted);margin-top:0;">${escapeHtml(sk.description || "—")}</p>
             <details style="margin-top:8px;">
               <summary style="cursor:pointer;color:#a5b4fc;font-size:0.86rem;">عرض محتوى SKILL.md الكامل</summary>
               <div class="md-content" style="margin-top:10px;">${renderMarkdown(sk.body)}</div>
             </details>`;

        let liveBtns = "";
        if (IS_LIVE) {
          if (sk.state === "active") {
            liveBtns = `
              <button class="btn btn-sm btn-success" onclick="selectSkillForRunner('${jsStr(key)}')">⚡ جرّبها الآن</button>
              <button class="btn btn-sm" onclick="startSkillEdit('${jsStr(key)}')">✏️ تعديل SKILL.md</button>
              <button class="btn btn-sm" onclick="skillAction('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', 'disable')">⏸️ تعطيل مؤقت</button>
              <button class="btn btn-sm btn-danger" onclick="skillAction('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', 'trash')">🗑️ نقل للمهملات</button>
            `;
          } else if (sk.state === "disabled") {
            liveBtns = `
              <button class="btn btn-sm btn-success" onclick="skillAction('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', 'enable')">▶️ إعادة تفعيل</button>
              <button class="btn btn-sm" onclick="startSkillEdit('${jsStr(key)}')">✏️ تعديل</button>
              <button class="btn btn-sm btn-danger" onclick="skillAction('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', 'trash')">🗑️ نقل للمهملات</button>
            `;
          } else if (sk.state === "trashed") {
            liveBtns = `
              <button class="btn btn-sm btn-success" onclick="skillAction('${jsStr(sk.scope)}', '${jsStr(sk.state)}', '${jsStr(sk.name)}', 'restore')">♻️ استرجاع وتفعيل</button>
              <button class="btn btn-sm btn-danger" onclick="purgeSkill('${jsStr(sk.scope)}', '${jsStr(sk.name)}')">❌ حذف نهائي</button>
            `;
          }
        }

        return `
          <article class="card">
            <div class="card-header">
              <h2 class="card-title"><code>${escapeHtml(sk.name)}</code></h2>
              <div class="badges">${usageBadge}${scopeBadge}${stateBadge}</div>
            </div>
            ${bodyHtml}
            <div class="card-actions">
              <button class="btn btn-sm btn-primary" onclick="copyText('استخدم مهارة ${jsStr(sk.name)} لتنفيذ: ', 'تم نسخ أمر الاستدعاء! الصقه في الشات')">📋 نسخ أمر الاستخدام</button>
              ${liveBtns}
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    function renderProposals() {
      const mcpUsage = (DATA.skill_usage && DATA.skill_usage.mcp) ? DATA.skill_usage.mcp : {};
      const mcpTester = IS_LIVE ? `
        <div class="card" style="margin-bottom:20px;border-inline-start:4px solid #10b981;">
          <div class="card-header" style="margin-bottom:10px;">
            <h3 class="card-title">🔌 اختبار حي لسيرفر Command Center MCP (<code>agents/mcp_server.py</code>)</h3>
            <span class="badge approved">🟢 مسجّل في Antigravity MCP</span>
          </div>
          <p style="margin:0 0 12px;font-size:0.84rem;color:var(--muted);">جرّب أدوات سيرفر الـ MCP مباشرة من هنا وشوف الاستجابة الفعلية وسرعتها بالمللي ثانية عشان تتأكد إن الـ MCP شغّال فعلاً.</p>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;">
            ${["search_smart_feed", "search_knowledge", "get_growth_summary", "resolve_apa_citation", "run_intel_pipeline", "create_draft"].map(t => {
              const cnt = (mcpUsage[t] && mcpUsage[t].uses) ? mcpUsage[t].uses : 0;
              return `<span class="badge ${cnt > 0 ? "approved" : ""}"><code>${t}</code>${cnt > 0 ? ` (${cnt})` : ""}</span>`;
            }).join("")}
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end;">
            <div>
              <label style="font-size:0.78rem;color:var(--muted);display:block;margin-bottom:4px;">أداة الـ MCP</label>
              <select id="mcp-tool" class="input" style="width:100%;" onchange="mcpTestTool=this.value;">
                <option value="search_smart_feed" ${mcpTestTool === "search_smart_feed" ? "selected" : ""}>search_smart_feed (بحث في الخلاصة الذكية)</option>
                <option value="search_knowledge" ${mcpTestTool === "search_knowledge" ? "selected" : ""}>search_knowledge (بحث في قاعدة المعرفة)</option>
                <option value="get_growth_summary" ${mcpTestTool === "get_growth_summary" ? "selected" : ""}>get_growth_summary (إحصائيات النمو والمنشورات)</option>
                <option value="resolve_apa_citation" ${mcpTestTool === "resolve_apa_citation" ? "selected" : ""}>resolve_apa_citation (توثيق APA 7th + BibTeX)</option>
              </select>
            </div>
            <div>
              <label style="font-size:0.78rem;color:var(--muted);display:block;margin-bottom:4px;">كلمة البحث أو الـ DOI / arXiv ID</label>
              <input id="mcp-arg" class="input" style="width:100%;" value="${escapeHtml(mcpTestArg)}" oninput="mcpTestArg=this.value" placeholder="مثلاً: FHIR أو SNOMED أو 2611.36616" />
            </div>
            <button class="btn btn-primary" onclick="runMcpToolTest()" ${mcpTestBusy ? "disabled" : ""}>${mcpTestBusy ? "⏳ جاري الاختبار..." : "🔌 اختبر الأداة الآن"}</button>
          </div>
          ${mcpTestResult ? `
            <div style="margin-top:12px;padding:12px;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:0.8rem;">
                <strong style="color:#6ee7b7;">✅ استجابة الأداة <code>${escapeHtml(mcpTestResult.tool)}</code></strong>
                <span class="badge approved">⚡ ${mcpTestResult.latency_ms} ms</span>
              </div>
              <pre style="margin:0;direction:ltr;text-align:left;max-height:260px;overflow:auto;font-size:0.78rem;color:var(--text);white-space:pre-wrap;">${escapeHtml(JSON.stringify(mcpTestResult.result, null, 2))}</pre>
            </div>
          ` : ""}
        </div>
      ` : "";

      const items = filterItems(DATA.proposals);
      if (!items.length) return mcpTester + `<div class="empty">لا توجد مقترحات مهارات حالياً.</div>`;

      const pLabels = {
        "new_skill": "مهارة جديدة",
        "upgrade_skill": "تحسين مهارة حالية",
        "mcp_integration": "تكامل MCP + مهارة"
      };

      return mcpTester + `<div class="cards">${items.map(it => {
        const pType = pLabels[it.proposal_type] || "مهارة جديدة";
        const secBadge = it.security_checked
          ? `<span class="badge approved">🛡️ مفحوص أمنياً</span>`
          : `<span class="badge pending">⚠️ لم يُفحص أمنياً</span>`;
        const liveBtns = IS_LIVE && it.status !== "approved"
          ? `<button class="btn btn-sm btn-success" onclick="handleProposal('${jsStr(it.path)}', 'approve')">⚡ اعتماد وتثبيت عالمياً</button>
             <button class="btn btn-sm btn-danger" onclick="handleProposal('${jsStr(it.path)}', 'reject')">❌ رفض</button>`
          : `<button class="btn btn-sm btn-primary" onclick="copyText('اعتمد مقترح المهارة: ${jsStr(it.filename)}', 'تم نسخ أمر الاعتماد!')">📋 نسخ أمر الاعتماد</button>`;
        const safeSrc = safeHref(it.source);

        return `
          <article class="card">
            <div class="card-header">
              <h2 class="card-title">${escapeHtml(it.title)}</h2>
              <div class="badges">
                ${platformBadge(it.platform)}
                <span class="badge">${pType}</span>
                ${it.skill_name ? `<span class="badge"><code>${escapeHtml(it.skill_name)}</code></span>` : ""}
                ${secBadge}
                <span class="badge ${it.status || "pending"}">${it.status || "pending"}</span>
              </div>
            </div>
            <div class="md-content">${renderMarkdown(it.body)}</div>
            <div class="card-actions">
              ${liveBtns}
              ${safeSrc ? `<a href="${escapeHtml(safeSrc)}" target="_blank" rel="noopener" class="btn btn-sm">المصدر ↗</a>` : ""}
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    function renderSmartFeed() {
      const all = DATA.atomic_items || [];
      const counts = {
        unread: all.filter(i => !i.read).length,
        starred: all.filter(i => i.starred).length,
        research: all.filter(i => i.is_research).length,
        all: all.length
      };

      const quickTools = IS_LIVE ? `
        <div class="today-grid" style="margin-bottom:14px;">
          <form class="card" style="padding:12px 14px;" onsubmit="quickSummarizeUrl(event)">
            <div style="font-size:0.86rem;font-weight:700;margin-bottom:6px;">🔗 تلخيص فوري لأي رابط بالـ AI</div>
            <div style="display:flex;gap:6px;">
              <input id="quick-url-input" class="input" placeholder="الصق رابط مقال أو GitHub أو ورقة علمية..." required />
              <button type="submit" class="btn btn-sm btn-primary">🪄 لخّص الآن</button>
            </div>
          </form>
          <form class="card" style="padding:12px 14px;" onsubmit="quickResolveCitation(event)">
            <div style="font-size:0.86rem;font-weight:700;margin-bottom:6px;">📚 استخراج مرجع APA 7th + BibTeX + PDF</div>
            <div style="display:flex;gap:6px;">
              <input id="quick-cite-input" class="input" placeholder="أدخل PMID أو arXiv ID أو DOI أو رابط..." required />
              <button type="submit" class="btn btn-sm btn-success">📚 جلب المرجع</button>
            </div>
          </form>
        </div>
        <details class="card" style="padding:12px 14px;margin-bottom:14px;border-inline-start:4px solid #38bdf8;">
          <summary style="cursor:pointer;font-weight:700;font-size:0.88rem;">🌐 سحب من X (تويتر) و LinkedIn و Gmail مباشرة (بدون Antigravity)</summary>
          <div style="margin-top:12px;display:grid;gap:12px;">
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
              <a class="btn btn-sm btn-primary" href="${escapeHtml(getClipperBookmarkletHref())}" onclick="event.preventDefault();showToast('اسحب الزر ده بالماوس لـ شريط المفضلة (Bookmarks Bar)، واضغط عليه وأنت فاتح X أو LinkedIn!');" title="اسحب الزر لشريط المفضلة في المتصفح">📌 X / LinkedIn Clipper (اسحبه لشريط المفضلة)</a>
              <button type="button" class="btn btn-sm btn-success" onclick="syncImapNow()">📧 سحب الإيميلات الآن (Gmail IMAP)</button>
              <span style="font-size:0.78rem;color:var(--muted);">افتح X أو LinkedIn في متصفحك، واضغط على زر الـ Clipper من شريط المفضلة ليبعت البوستات فوراً هنا ويولّد لك بطاقات ومسودات ردود!</span>
            </div>
            <form onsubmit="submitManualSocialImport(event)" style="display:grid;gap:8px;border-top:1px solid var(--border);padding-top:10px;">
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <span style="font-size:0.8rem;font-weight:700;">أو الصق منشورات نسختها يدوياً:</span>
                <select id="imp-plat" class="input" style="width:auto;">
                  <option value="x">𝕏 X (Twitter)</option>
                  <option value="linkedin">in LinkedIn</option>
                </select>
              </div>
              <textarea id="imp-raw" style="min-height:76px;" placeholder="الصق هنا تغريدات أو منشورات من X أو LinkedIn (افصل بين كل منشور والتاني بـ --- لو أكتر من منشور)..." required></textarea>
              <div><button type="submit" class="btn btn-sm btn-primary">🪄 استيراد وتحويل لبطاقات ومسودات</button></div>
            </form>
          </div>
        </details>
      ` : "";

      const summaryPanel = quickUrlSummary ? `
        <div class="card" style="margin-bottom:14px;border-color:var(--accent);">
          <div class="card-header">
            <h3 class="card-title">🪄 ملخص الرابط الفوري: ${escapeHtml(quickUrlSummary.title)}</h3>
            <button class="btn btn-sm" onclick="quickUrlSummary=null;render();">✕ إغلاق</button>
          </div>
          <div class="md-content">${renderMarkdown(quickUrlSummary.summary)}</div>
        </div>
      ` : "";

      const citePanel = citationModalData ? `
        <div class="card" style="margin-bottom:14px;border-color:var(--green);">
          <div class="card-header">
            <h3 class="card-title">📚 المرجع الأكاديمي الجاهز: ${escapeHtml(citationModalData.title)}</h3>
            <button class="btn btn-sm" onclick="citationModalData=null;render();">✕ إغلاق</button>
          </div>
          <div style="background:var(--surface-2);padding:10px 12px;border-radius:8px;margin-bottom:8px;direction:ltr;text-align:left;font-size:0.86rem;">
            <strong>APA 7th:</strong><br/>${escapeHtml(citationModalData.apa7)}
          </div>
          <pre style="margin:6px 0;font-size:0.79rem;"><code>${escapeHtml(citationModalData.bibtex)}</code></pre>
          <div class="card-actions">
            <button class="btn btn-sm btn-primary" onclick="copyText(citationModalData.apa7, 'تم نسخ مرجع APA 7th!')">📋 نسخ APA 7th</button>
            <button class="btn btn-sm" onclick="copyText(citationModalData.bibtex, 'تم نسخ BibTeX!')">📋 نسخ BibTeX</button>
            ${citationModalData.pdf_url && IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="downloadPaperPdf(citationModalData.pdf_url, citationModalData.title)">📥 تحميل PDF إلى papers/</button>` : ""}
            ${safeHref(citationModalData.pdf_url) ? `<a href="${escapeHtml(safeHref(citationModalData.pdf_url))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm">فتح PDF ↗</a>` : `<span class="badge">لا يتوفر PDF مفتوح مباشر</span>`}
          </div>
        </div>
      ` : "";

      let base = all;
      if (feedFilterTab === "unread") base = all.filter(i => !i.read);
      else if (feedFilterTab === "starred") base = all.filter(i => i.starred);
      else if (feedFilterTab === "research") base = all.filter(i => i.is_research);

      const platCounts = {
        all: base.length,
        research: base.filter(i => (i.platform || "x") === "research").length,
        tech: base.filter(i => (i.platform || "x") === "tech").length,
        x: base.filter(i => (i.platform || "x") === "x").length,
        linkedin: base.filter(i => (i.platform || "x") === "linkedin").length,
        gmail: base.filter(i => (i.platform || "x") === "gmail").length,
        general: base.filter(i => (i.platform || "x") === "general").length
      };

      const _nowLocal = new Date();
      const todayStr = `${_nowLocal.getFullYear()}-${String(_nowLocal.getMonth() + 1).padStart(2, "0")}-${String(_nowLocal.getDate()).padStart(2, "0")}`;
      const todayMidnightMs = new Date(_nowLocal.getFullYear(), _nowLocal.getMonth(), _nowLocal.getDate()).getTime();
      function matchDateRange(dStr) {
        if (feedDateRange === "all") return true;
        if (!dStr || typeof dStr !== "string") return false;
        const cleanDate = dStr.trim().slice(0, 10);
        if (feedDateRange === "today") return cleanDate === todayStr;
        const m = cleanDate.match(/^(\d{4})-(\d{2})-(\d{2})$/);
        if (!m) return false;
        const t = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).getTime();
        if (Number.isNaN(t)) return false;
        const diffDays = (todayMidnightMs - t) / (1000 * 60 * 60 * 24);
        if (feedDateRange === "48h") return diffDays >= 0 && diffDays <= 2;
        if (feedDateRange === "7d") return diffDays >= 0 && diffDays <= 7;
        return true;
      }

      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const topPlat = document.getElementById("platform-filter").value;
      const topDom = document.getElementById("domain-filter").value;
      const effPlat = feedPlatform !== "all" ? feedPlatform : topPlat;
      const effDom = feedDomain !== "all" ? feedDomain : topDom;
      const topicQ = feedTopic.trim().toLowerCase();

      let items = base.filter(it => {
        if (effPlat !== "all" && (it.platform || "x") !== effPlat) return false;
        const itemDomains = (Array.isArray(it.domains) && it.domains.length) ? it.domains : (it.domain ? [it.domain] : []);
        if (effDom !== "all" && !itemDomains.includes(effDom)) return false;
        if (!matchDateRange(it.date)) return false;
        const hay = `${it.title} ${it.summary_md} ${it.deep_md} ${it.url}`.toLowerCase();
        if (q && !hay.includes(q)) return false;
        if (topicQ && !hay.includes(topicQ)) return false;
        return true;
      });

      if (feedSort === "oldest") {
        items = [...items].sort((a, b) => String(a.date || "").localeCompare(String(b.date || "")));
      } else {
        items = [...items].sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
      }

      lastFeedFilteredUnreadIds = items.filter(i => !i.read).map(i => i.id);
      const hasActiveFeedFilters = feedPlatform !== "all" || feedDomain !== "all" || feedDateRange !== "all" || feedTopic !== "" || feedSort !== "newest" || q !== "" || topPlat !== "all" || topDom !== "all";

      const TOPICS = ["FHIR", "SNOMED", "AI Agents", "LangGraph", "Clinical AI", "Guardrails", "RAG"];
      const filterBar = `
        <div class="card" style="padding:12px 14px;margin-bottom:14px;">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;">
            <div style="display:flex;flex-wrap:wrap;gap:6px;">
              <button class="btn btn-sm ${feedFilterTab==="unread"?"btn-primary":""}" onclick="feedFilterTab='unread';render();">⏳ غير مقروء (${counts.unread})</button>
              <button class="btn btn-sm ${feedFilterTab==="starred"?"btn-primary":""}" onclick="feedFilterTab='starred';render();">⭐ المفضلة (${counts.starred})</button>
              <button class="btn btn-sm ${feedFilterTab==="research"?"btn-primary":""}" onclick="feedFilterTab='research';render();">🔬 أبحاث علمية (${counts.research})</button>
              <button class="btn btn-sm ${feedFilterTab==="all"?"btn-primary":""}" onclick="feedFilterTab='all';render();">الكل (${counts.all})</button>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
              <span class="badge">النتائج: ${items.length}</span>
              ${(IS_LIVE && lastFeedFilteredUnreadIds.length > 0) ? `<button class="btn btn-sm" onclick="markFilteredFeedRead()">✓ تحديد الظاهر كمقروء (${lastFeedFilteredUnreadIds.length})</button>` : ""}
              ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="syncExternalNow()">🔄 اسحب الجديد الآن</button>` : ""}
            </div>
          </div>

          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px;padding-top:8px;border-top:1px solid var(--border);">
            <span style="font-size:0.78rem;color:var(--muted);">المصدر:</span>
            <button class="btn btn-sm ${feedPlatform==="all"?"btn-primary":""}" onclick="feedPlatform='all';render();">الكل (${platCounts.all})</button>
            <button class="btn btn-sm ${feedPlatform==="research"?"btn-primary":""}" onclick="feedPlatform='research';render();">🔬 PubMed / arXiv (${platCounts.research})</button>
            <button class="btn btn-sm ${feedPlatform==="tech"?"btn-primary":""}" onclick="feedPlatform='tech';render();">💻 GitHub / Tech (${platCounts.tech})</button>
            <button class="btn btn-sm ${feedPlatform==="x"?"btn-primary":""}" onclick="feedPlatform='x';render();">𝕏 X (${platCounts.x})</button>
            <button class="btn btn-sm ${feedPlatform==="linkedin"?"btn-primary":""}" onclick="feedPlatform='linkedin';render();">in LinkedIn (${platCounts.linkedin})</button>
            <button class="btn btn-sm ${feedPlatform==="gmail"?"btn-primary":""}" onclick="feedPlatform='gmail';render();">📧 Gmail (${platCounts.gmail})</button>
            <button class="btn btn-sm ${feedPlatform==="general"?"btn-primary":""}" onclick="feedPlatform='general';render();">📝 عام / General (${platCounts.general})</button>
          </div>

          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px;">
            <select class="input" style="width:auto;min-width:170px;" onchange="feedDomain=this.value;render();">
              <option value="all" ${feedDomain==="all"?"selected":""}>🌐 كل المجالات</option>
              <option value="research-nursing" ${feedDomain==="research-nursing"?"selected":""}>🏥 المعلوماتية الصحية والبحث</option>
              <option value="ai-agents" ${feedDomain==="ai-agents"?"selected":""}>🤖 AI & Agents</option>
              <option value="automation" ${feedDomain==="automation"?"selected":""}>⚡ الإنتاجية والأتمتة</option>
            </select>
            <select class="input" style="width:auto;min-width:140px;" onchange="feedDateRange=this.value;render();">
              <option value="all" ${feedDateRange==="all"?"selected":""}>📅 كل التواريخ</option>
              <option value="today" ${feedDateRange==="today"?"selected":""}>📌 النهارده فقط</option>
              <option value="48h" ${feedDateRange==="48h"?"selected":""}>🕒 آخر 48 ساعة</option>
              <option value="7d" ${feedDateRange==="7d"?"selected":""}>🗓️ آخر 7 أيام</option>
            </select>
            <select class="input" style="width:auto;min-width:130px;" onchange="feedSort=this.value;render();">
              <option value="newest" ${feedSort==="newest"?"selected":""}>⬇️ الأحدث أولاً</option>
              <option value="oldest" ${feedSort==="oldest"?"selected":""}>⬆️ الأقدم أولاً</option>
            </select>
            ${hasActiveFeedFilters ? `<button class="btn btn-sm btn-danger" onclick="resetSmartFeedFilters()">✕ تصفير الفلاتر</button>` : ""}
          </div>

          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
            <span style="font-size:0.78rem;color:var(--muted);">مواضيع سريعة:</span>
            ${TOPICS.map(tp => `<button class="btn btn-sm ${feedTopic===tp?"btn-primary":""}" style="padding:3px 9px;font-size:0.75rem;" onclick="feedTopic=(feedTopic==='${tp}'?'':'${tp}');render();"># ${tp}</button>`).join("")}
          </div>
        </div>
      `;

      if (!items.length) return quickTools + summaryPanel + citePanel + filterBar + `<div class="empty">لا توجد بطاقات مطابقة في هذا التصنيف.</div>`;

      return quickTools + summaryPanel + citePanel + filterBar + `<div class="cards">${items.map(it => {
        const resIds = it.research_ids || {};
        const citeQuery = resIds.pmid || resIds.arxiv || resIds.doi || "";
        const deepBlock = it.deep_md ? `
          <details class="deep-box">
            <summary>📖 التقرير التفصيلي + خطوات التطبيق والأرقام والأكواد</summary>
            <div class="md-content">${renderMarkdown(it.deep_md)}</div>
          </details>
        ` : "";
        return `
          <article class="card" style="${it.read ? "opacity:0.74;" : ""}">
            <div class="card-header">
              <h2 class="card-title">${escapeHtml(it.title)}</h2>
              <div class="badges">
                ${platformBadge(it.platform)}
                ${it.starred ? `<span class="badge pending">⭐ مفضلة</span>` : ""}
                ${it.date ? `<span class="badge">📅 ${escapeHtml(it.date)}</span>` : ""}
              </div>
            </div>
            <div class="md-content">${renderMarkdown(it.summary_md)}</div>
            ${deepBlock}
            <div class="card-actions">
              ${IS_LIVE ? `
                <button class="btn btn-sm ${it.starred ? "btn-primary" : ""}" onclick="toggleItemState('${it.id}', 'starred', ${!it.starred})">${it.starred ? "⭐ محفوظة" : "☆ مفضلة"}</button>
                <button class="btn btn-sm" onclick="toggleItemState('${it.id}', 'read', ${!it.read})">${it.read ? "↩️ غير مقروء" : "✓ تم القراءة"}</button>
                <button class="btn btn-sm" onclick="promoteItem('${it.id}', 'draft')">✍️ حوّل لمسودة</button>
                <button class="btn btn-sm" onclick="promoteItem('${it.id}', 'knowledge')">🧠 لقاعدة المعرفة</button>
                <button class="btn btn-sm" onclick="sendItemToCarousel('${it.id}')">🎨 لـ Carousel</button>
              ` : ""}
              ${citeQuery && IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="resolveCitationByQuery('${jsStr(citeQuery)}')">📚 APA 7th & PDF</button>` : ""}
              ${safeHref(it.url) ? `<a href="${escapeHtml(safeHref(it.url))}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-primary">المصدر ↗</a>` : ""}
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    const CAROUSEL_THEMES = {
      indigo:  { name: "🌌 Indigo Tech",     bg: "linear-gradient(135deg,#0f172a 0%,#1e1b4b 100%)", flatBg: "#131736", text: "#f8fafc", accent: "#818cf8", border: "#312e81", pill: "rgba(129,140,248,0.16)" },
      emerald: { name: "🏥 Clinical Emerald",bg: "linear-gradient(135deg,#06241f 0%,#064e3b 100%)", flatBg: "#063b2f", text: "#ecfdf5", accent: "#34d399", border: "#065f46", pill: "rgba(52,211,153,0.16)" },
      ocean:   { name: "🌊 Ocean Health",    bg: "linear-gradient(135deg,#082f49 0%,#0f172a 100%)", flatBg: "#0c334f", text: "#f0f9ff", accent: "#38bdf8", border: "#0369a1", pill: "rgba(56,189,248,0.16)" },
      gold:    { name: "🖤 Midnight Gold",   bg: "linear-gradient(135deg,#111111 0%,#272112 100%)", flatBg: "#18150f", text: "#fafaf9", accent: "#fbbf24", border: "#78350f", pill: "rgba(251,191,36,0.16)" },
      light:   { name: "📄 Clean Light",     bg: "linear-gradient(135deg,#ffffff 0%,#f1f5f9 100%)", flatBg: "#ffffff", text: "#0f172a", accent: "#4f46e5", border: "#cbd5e1", pill: "rgba(79,70,229,0.1)" }
    };

    function formatSlideBodyHtml(rest, t, scale, isExport = false) {
      const sz = isExport ? "32px" : (scale === "sm" ? "0.82rem" : (scale === "lg" ? "1.02rem" : "0.9rem"));
      const kpiNumSz = isExport ? "52px" : "1.35rem";
      const kpiLblSz = isExport ? "22px" : "0.75rem";
      const padSm = isExport ? "18px 20px" : "8px 10px";
      const lines = String(rest || "").split("\n");
      const out = [];
      let kpiBuf = [];

      const flushKpis = () => {
        if (!kpiBuf.length) return;
        const cols = kpiBuf.length >= 3 ? 3 : kpiBuf.length;
        out.push(`<div style="display:grid;grid-template-columns:repeat(${cols},1fr);gap:${isExport ? "18px" : "8px"};margin:${isExport ? "14px 0" : "6px 0"};">` +
          kpiBuf.map(k => `<div style="background:${t.pill};border:1px solid ${t.border};border-radius:${isExport ? "18px" : "10px"};padding:${padSm};text-align:center;"><div style="font-size:${kpiNumSz};font-weight:800;color:${t.accent};line-height:1.15;">${escapeHtml(k.val)}</div><div style="font-size:${kpiLblSz};opacity:0.9;margin-top:4px;">${escapeHtml(k.lbl)}</div></div>`).join("") +
          `</div>`);
        kpiBuf = [];
      };

      lines.forEach(ln => {
        const s = ln.trim();
        if (s.startsWith("@kpi ")) {
          const parts = s.slice(5).split("|").map(x => x.trim());
          kpiBuf.push({ val: parts[0] || "—", lbl: parts[1] || "" });
          return;
        }
        flushKpis();
        if (!s) { out.push(`<div style="height:${isExport ? "14px" : "6px"};"></div>`); return; }

        if (s.startsWith("@chart ")) {
          const parts = s.slice(7).split("|").map(x => x.trim());
          const lbl = parts[0] || "";
          const rawVal = parts[1] || "50%";
          const num = parseFloat(rawVal.replace(/[^0-9.]/g, "")) || 0;
          const pct = Math.max(5, Math.min(100, num));
          out.push(`<div style="margin:${isExport ? "14px 0" : "6px 0"};">
            <div style="display:flex;justify-content:space-between;font-size:${isExport ? "26px" : "0.78rem"};margin-bottom:4px;"><span>${escapeHtml(lbl)}</span><strong style="color:${t.accent};">${escapeHtml(rawVal)}</strong></div>
            <div style="height:${isExport ? "22px" : "10px"};background:${t.pill};border-radius:999px;overflow:hidden;border:1px solid ${t.border};"><div style="height:100%;width:${pct}%;background:${t.accent};border-radius:999px;"></div></div>
          </div>`);
          return;
        }

        if (s.startsWith("@vs ")) {
          const sides = s.slice(4).split("|").map(x => x.trim());
          const parseSide = (raw) => {
            const idx = raw.indexOf(":");
            return idx > 0 ? { h: raw.slice(0, idx).trim(), b: raw.slice(idx + 1).trim() } : { h: "خيار", b: raw };
          };
          const L = parseSide(sides[0] || "");
          const R = parseSide(sides[1] || "");
          out.push(`<div style="display:grid;grid-template-columns:1fr 1fr;gap:${isExport ? "18px" : "8px"};margin:${isExport ? "14px 0" : "6px 0"};text-align:start;">
            <div style="background:${t.pill};border:1px solid ${t.border};border-radius:${isExport ? "16px" : "10px"};padding:${padSm};"><div style="font-size:${isExport ? "24px" : "0.78rem"};font-weight:800;color:${t.accent};margin-bottom:4px;">${escapeHtml(L.h)}</div><div style="font-size:${isExport ? "24px" : "0.78rem"};line-height:1.45;">${escapeHtml(L.b)}</div></div>
            <div style="background:${t.pill};border:1px solid ${t.accent};border-radius:${isExport ? "16px" : "10px"};padding:${padSm};"><div style="font-size:${isExport ? "24px" : "0.78rem"};font-weight:800;color:${t.accent};margin-bottom:4px;">${escapeHtml(R.h)}</div><div style="font-size:${isExport ? "24px" : "0.78rem"};line-height:1.45;">${escapeHtml(R.b)}</div></div>
          </div>`);
          return;
        }

        let html = escapeHtml(s)
          .replace(/\*\*(.+?)\*\*/g, `<strong style="color:${t.accent};">$1</strong>`)
          .replace(/`([^`]+)`/g, `<code style="background:${t.pill};color:${t.accent};padding:1px 6px;border-radius:4px;font-size:0.86em;">$1</code>`);
        if (s.startsWith(">")) {
          out.push(`<div style="background:${t.pill};border-inline-start:3px solid ${t.accent};padding:${padSm};border-radius:8px;margin:6px 0;font-size:${sz};line-height:1.55;">${html.replace(/^&gt;\s*/, "")}</div>`);
        } else if (/^[-•*]\s+/.test(s)) {
          out.push(`<div style="display:flex;gap:7px;align-items:flex-start;margin:4px 0;font-size:${sz};line-height:1.55;"><span style="color:${t.accent};font-weight:700;">●</span><span>${html.replace(/^[-•*]\s+/, "")}</span></div>`);
        } else {
          out.push(`<div style="font-size:${sz};line-height:1.6;margin:3px 0;">${html}</div>`);
        }
      });
      flushKpis();
      return out.join("");
    }

    function buildCarouselGridHtml() {
      const t = CAROUSEL_THEMES[carouselTheme] || CAROUSEL_THEMES.indigo;
      const slides = carouselRawText.split(/\n---\n/).map(s => s.trim()).filter(Boolean);
      const ownerHandle = DATA.accounts_config.owner_handle || "@your_handle";
      const brandTag = DATA.accounts_config.brand_tagline || "Personal AI Command Center";
      const badgeTxt = (carouselBrandBadge || ownerHandle.replace("@", "").slice(0, 2).toUpperCase());
      const ratioCss = carouselRatio === "4/5" ? "4/5" : (carouselRatio === "9/16" ? "9/16" : "1/1");
      const hSize = carouselFontScale === "sm" ? "1.05rem" : (carouselFontScale === "lg" ? "1.32rem" : "1.18rem");

      return slides.map((sl, i) => {
        const lines = sl.split("\n");
        const heading = (lines[0] || "").replace(/^#+\s*/, "");
        const rest = lines.slice(1).join("\n");
        const isCover = slides.length > 1 && i === 0;
        const isLast = slides.length > 1 && i === slides.length - 1;
        const roleTag = isCover ? "COVER" : (isLast ? "CTA / SUMMARY" : `${i + 1} / ${slides.length}`);

        return `
          <div style="aspect-ratio:${ratioCss};background:${t.bg};color:${t.text};border:1px solid ${t.border};border-radius:16px;padding:22px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:0 8px 24px rgba(0,0,0,0.22);overflow:hidden;">
            <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.74rem;opacity:0.9;">
              <span style="display:inline-flex;align-items:center;gap:6px;font-weight:600;">
                <span style="background:${t.accent};color:#090d16;padding:2px 7px;border-radius:6px;font-weight:800;font-size:0.7rem;">${escapeHtml(badgeTxt)}</span>
                ${escapeHtml(ownerHandle)}
              </span>
              <span style="background:${t.pill};color:${t.accent};padding:2px 9px;border-radius:999px;font-weight:700;">${roleTag}</span>
            </div>
            <div style="${isCover ? "text-align:center;margin:auto 0;" : ""}">
              <h3 style="margin:0 0 12px;font-size:${isCover ? "1.35rem" : hSize};color:${t.accent};line-height:1.38;">${escapeHtml(heading)}</h3>
              <div>${formatSlideBodyHtml(rest, t, carouselFontScale)}</div>
            </div>
            <div style="font-size:0.72rem;opacity:0.78;border-top:1px solid ${t.border};padding-top:8px;display:flex;justify-content:space-between;">
              <span>${escapeHtml(brandTag)}</span>
              <span>${isCover ? "⬅️ اسحب للتفاصيل" : (isLast ? "💬 شاركنا رأيك" : `${i + 1}/${slides.length}`)}</span>
            </div>
          </div>
        `;
      }).join("");
    }

    function renderCarouselStudio() {
      const slides = carouselRawText.split(/\n---\n/).map(s => s.trim()).filter(Boolean);
      const draftOptions = (DATA.drafts || []).map((d, i) => `<option value="d:${i}">[مسودة] ${escapeHtml(d.title)}</option>`).join("");
      const pbOptions = (DATA.playbooks || []).map((p, i) => `<option value="p:${i}">[Action Lab] ${escapeHtml(p.title)}</option>`).join("");
      const feedOptions = (DATA.atomic_items || []).slice(0, 15).map((a, i) => `<option value="f:${i}">[Smart Feed] ${escapeHtml((a.title || "").slice(0, 60))}</option>`).join("");

      const aiArchitect = IS_LIVE ? `
        <form class="card" style="margin-bottom:14px;border-inline-start:4px solid var(--accent);" onsubmit="generateCarouselAi(event)">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;">
            <h3 class="card-title" style="margin:0;">🤖 مصمم الـ Carousel والانفوجرافيك بالذكاء الاصطناعي</h3>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn btn-sm ${carouselMode==="carousel"?"btn-primary":""}" onclick="carouselMode='carousel';render();">🎠 Carousel (5-6 شرائح)</button>
              <button type="button" class="btn btn-sm ${carouselMode==="infographic"?"btn-primary":""}" onclick="carouselMode='infographic';carouselRatio='9/16';render();">📊 انفوجرافيك شريحة واحدة</button>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:end;">
            <div>
              <label style="font-size:0.76rem;color:var(--muted);display:block;margin-bottom:4px;">موضوع الشرائح / الانفوجرافيك</label>
              <input id="car-ai-topic" class="input" style="width:100%;" value="${escapeHtml(carouselTopic)}" oninput="carouselTopic=this.value" placeholder="مثلاً: 5 أخطاء في توثيق الـ Ambient AI بالمستشفيات..." />
            </div>
            <div>
              <label style="font-size:0.76rem;color:var(--muted);display:block;margin-bottom:4px;">أو اسحب محتوى من بطاقة / مسودة / دليل</label>
              <select class="input" style="width:100%;" onchange="loadIntoCarousel(this.value)">
                <option value="">📥 استيراد سريع من النظام...</option>
                ${feedOptions}${draftOptions}${pbOptions}
              </select>
            </div>
            <button type="submit" class="btn btn-primary" ${carouselGenBusy ? "disabled" : ""}>${carouselGenBusy ? "⏳ جاري التصميم..." : "🪄 صمّم بالـ AI"}</button>
          </div>
        </form>
      ` : "";

      const savedCarousels = DATA.carousels || [];
      const savedLib = savedCarousels.length ? `
        <details class="card" style="margin-bottom:14px;padding:12px 14px;">
          <summary style="cursor:pointer;font-weight:700;font-size:0.88rem;">🗂️ مكتبة التصاميم المحفوظة (${savedCarousels.length})</summary>
          <div style="margin-top:10px;display:grid;gap:8px;">
            ${savedCarousels.map((c, idx) => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 10px;background:var(--surface-2);border-radius:8px;flex-wrap:wrap;">
                <div>
                  <strong style="font-size:0.86rem;">${escapeHtml(c.title)}</strong>
                  <span class="badge" style="margin-inline-start:6px;">${escapeHtml(c.theme || "indigo")} · ${escapeHtml(c.ratio || "1/1")}</span>
                  <span class="badge">${escapeHtml(c.date || "")}</span>
                </div>
                <div style="display:flex;gap:6px;">
                  <button class="btn btn-sm btn-primary" onclick="loadSavedCarousel(${idx})">📂 فتح</button>
                  ${IS_LIVE ? `<button class="btn btn-sm btn-danger" onclick="deleteSavedCarousel('${jsStr(c.path)}')">🗑️</button>` : ""}
                </div>
              </div>
            `).join("")}
          </div>
        </details>
      ` : "";

      return aiArchitect + savedLib + `
        <div class="card" style="margin-bottom:16px;">
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:10px;">
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              ${Object.entries(CAROUSEL_THEMES).map(([k, th]) => `
                <button class="btn btn-sm ${carouselTheme===k?"btn-primary":""}" onclick="carouselTheme='${k}';render();">${th.name}</button>
              `).join("")}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              ${IS_LIVE ? `<button class="btn btn-sm" onclick="saveCurrentCarousel()">💾 حفظ التصميم</button>` : ""}
              <button id="export-carousel-png-btn" class="btn btn-sm btn-success" onclick="exportCarouselPngs()">🖼️ تحميل PNGs (${slides.length})</button>
              <button id="export-carousel-btn" class="btn btn-sm btn-primary" onclick="exportCarouselPdf()">🖨️ تصدير PDF (${slides.length} شرائح)</button>
            </div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;padding-top:8px;border-top:1px solid var(--border);">
            <span style="font-size:0.78rem;color:var(--muted);">المقاس:</span>
            <button class="btn btn-sm ${carouselRatio==="1/1"?"btn-primary":""}" onclick="carouselRatio='1/1';render();">⬛ 1:1</button>
            <button class="btn btn-sm ${carouselRatio==="4/5"?"btn-primary":""}" onclick="carouselRatio='4/5';render();">📱 4:5</button>
            <button class="btn btn-sm ${carouselRatio==="9/16"?"btn-primary":""}" onclick="carouselRatio='9/16';render();">📊 9:16</button>
            <span style="font-size:0.78rem;color:var(--muted);margin-inline-start:6px;">الخط:</span>
            <button class="btn btn-sm ${carouselFontScale==="sm"?"btn-primary":""}" onclick="carouselFontScale='sm';render();">S</button>
            <button class="btn btn-sm ${carouselFontScale==="md"?"btn-primary":""}" onclick="carouselFontScale='md';render();">M</button>
            <button class="btn btn-sm ${carouselFontScale==="lg"?"btn-primary":""}" onclick="carouselFontScale='lg';render();">L</button>
            <span style="font-size:0.78rem;color:var(--muted);margin-inline-start:6px;">شارة الشعار:</span>
            <input class="input" style="width:95px;padding:4px 8px;font-size:0.78rem;" value="${escapeHtml(carouselBrandBadge)}" oninput="carouselBrandBadge=this.value;renderCarouselPreview();" placeholder="HE / 🩺" />
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px;">
            <span style="font-size:0.78rem;color:var(--muted);">إدراج بلوك انفوجرافيك:</span>
            <button type="button" class="btn btn-sm" onclick="insertCarouselSnippet('\\n@kpi 86% | نسبة التحسن')">+ 📊 KPI Card</button>
            <button type="button" class="btn btn-sm" onclick="insertCarouselSnippet('\\n@chart دقة التوثيق | 92%')">+ 📈 Bar Chart</button>
            <button type="button" class="btn btn-sm" onclick="insertCarouselSnippet('\\n@vs النص الحر : هلوسة أعلى | Ontology : دقة ثابتة')">+ ⚖️ مقارنة 2-عمود</button>
            <button type="button" class="btn btn-sm" onclick="insertCarouselSnippet('\\n---\\nعنوان الشريحة الجديدة\\n- النقطة الأولى')">+ 📑 شريحة جديدة</button>
          </div>
          <label style="font-size:0.8rem;color:var(--muted);display:block;margin-bottom:4px;">محرر الشرائح (افصل بين الشرائح بـ <code>---</code>، يدعم <code>**عريض**</code> و <code>- نقاط</code> و <code>&gt; مربع تمييز</code>):</label>
          <textarea id="carousel-textarea" style="min-height:175px;" oninput="carouselRawText=this.value;renderCarouselPreview();">${escapeHtml(carouselRawText)}</textarea>
        </div>
        <div id="carousel-preview-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(275px,1fr));gap:16px;">
          ${buildCarouselGridHtml()}
        </div>
      `;
    }

    function renderGrowth() {
      const gm = DATA.growth_metrics || { snapshots: [], posts: [] };
      const xSnap = (gm.snapshots || []).find(s => s.platform === "x");
      const liSnap = (gm.snapshots || []).find(s => s.platform === "linkedin");
      const postedCount = (DATA.drafts || []).filter(d => d.status === "posted").length;

      const kpis = `
        <div class="stats-grid">
          <div class="stat-card"><div class="stat-label">𝕏 متابعو X</div><div class="stat-value">${xSnap ? xSnap.followers : "—"}</div></div>
          <div class="stat-card"><div class="stat-label">in متابعو LinkedIn</div><div class="stat-value">${liSnap ? liSnap.followers : "—"}</div></div>
          <div class="stat-card"><div class="stat-label">🚀 مسودات تم نشرها</div><div class="stat-value">${postedCount}</div></div>
          <div class="stat-card"><div class="stat-label">📄 أبحاث PDF محمّلة</div><div class="stat-value">${(DATA.papers || []).length}</div></div>
        </div>
      `;

      const logForm = IS_LIVE ? `
        <form class="inline-form" onsubmit="logGrowthPost(event)">
          <div><label>المنصة</label><select id="gp-platform"><option value="linkedin">in LinkedIn</option><option value="x">𝕏 X</option></select></div>
          <div><label>عنوان المنشور</label><input id="gp-title" placeholder="ملخص المنشور..." required /></div>
          <div><label>المشاهدات</label><input id="gp-views" type="number" value="0" /></div>
          <div><label>الإعجابات</label><input id="gp-likes" type="number" value="0" /></div>
          <div><label>التعليقات</label><input id="gp-comments" type="number" value="0" /></div>
          <div><button type="submit" class="btn btn-primary" style="width:100%;">➕ تسجيل منشور</button></div>
        </form>
        <form class="inline-form" onsubmit="logGrowthSnapshot(event)" style="margin-top:8px;">
          <div><label>المنصة (Snapshot)</label><select id="gs-platform"><option value="x">𝕏 X</option><option value="linkedin">in LinkedIn</option></select></div>
          <div><label>عدد المتابعين (Followers)</label><input id="gs-followers" name="followers" type="number" min="0" placeholder="مثلاً: 1500" required /></div>
          <div><button type="submit" class="btn btn-success" style="width:100%;">📈 تحديث لقطة المتابعين (Snapshot)</button></div>
        </form>
      ` : "";

      const postsTable = (gm.posts || []).length ? `
        <div class="card">
          <h3 class="card-title" style="margin-bottom:10px;">📊 أداء أحدث منشوراتك على X و LinkedIn</h3>
          <div class="md-table-wrap">
            <table class="md-table">
              <thead><tr><th>التاريخ</th><th>المنصة</th><th>المنشور</th><th>👁️ مشاهدات</th><th>❤️ إعجابات</th><th>💬 تعليقات</th></tr></thead>
              <tbody>
                ${gm.posts.map(p => `<tr><td>${escapeHtml(p.date)}</td><td>${platformBadge(p.platform)}</td><td>${safeHref(p.url) ? `<a href="${escapeHtml(safeHref(p.url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(p.title)}</a>` : escapeHtml(p.title)}</td><td>${p.views}</td><td>${p.likes}</td><td>${p.comments}</td></tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : `<div class="empty">لا توجد منشورات مسجلة بعد في سجل النمو.</div>`;

      const publishedTable = (gm.published_log || []).length ? `
        <div class="card" style="margin-top:16px;">
          <h3 class="card-title" style="margin-bottom:10px;">🚀 سجل المسودات المنشورة من لوحة التحكم</h3>
          <div class="md-table-wrap">
            <table class="md-table">
              <thead><tr><th>التاريخ</th><th>المنصة</th><th>النوع</th><th>العنوان</th></tr></thead>
              <tbody>
                ${gm.published_log.map(p => `<tr><td>${escapeHtml(p.posted_at || "")}</td><td>${platformBadge(p.platform)}</td><td><span class="badge">${escapeHtml(p.type || "post")}</span></td><td>${escapeHtml(p.title || "")}</td></tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : "";

      return kpis + logForm + postsTable + publishedTable;
    }

    function renderSettings() {
      const s = DATA.public_settings || {};
      const papers = DATA.papers || [];
      return `
        <div class="today-grid">
          <form class="card" onsubmit="saveSettingsForm(event)">
            <h3 class="card-title" style="margin-bottom:12px;">🤖 إعدادات الذكاء الاصطناعي الحي داخل الداشبورد</h3>
            <div style="display:grid;gap:10px;">
              <div>
                <label style="font-size:0.8rem;color:var(--muted);">المزود النشط</label>
                <select id="set-provider" style="width:100%;">
                  <option value="gemini" ${s.ai_provider==="gemini"?"selected":""}>Gemini API (Google AI Studio — سريع ومجاني)</option>
                  <option value="local" ${s.ai_provider==="local"?"selected":""}>نموذج محلي (Ollama / KLLM / OpenAI-Compatible)</option>
                </select>
              </div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Gemini API Key ${s.has_gemini_api_key ? "✅ (محفوظ)" : ""}</label><input id="set-gemini-key" class="input" style="width:100%;" value="${escapeHtml(s.gemini_api_key || "")}" placeholder="AIza..." /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Gemini Model</label><input id="set-gemini-model" class="input" style="width:100%;" value="${escapeHtml(s.gemini_model || "gemini-2.5-flash")}" /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Local Base URL (Ollama / KLLM)</label><input id="set-local-url" class="input" style="width:100%;" value="${escapeHtml(s.local_base_url || "http://127.0.0.1:11434/v1")}" /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Local API Key (<code>local_api_key</code>) ${s.has_local_api_key ? "✅ (محفوظ)" : ""}</label><input id="set-local-api-key" name="local_api_key" class="input" style="width:100%;" value="${escapeHtml(s.local_api_key || "")}" placeholder="ollama" /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Local Model Name</label><input id="set-local-model" class="input" style="width:100%;" value="${escapeHtml(s.local_model || "qwen2.5:14b")}" /></div>
              <hr style="border:none;border-top:1px solid var(--border);" />
              <h3 class="card-title" style="margin:0;">📲 إشعارات الموبايل وقراءة البريد (Telegram & Gmail IMAP/SMTP)</h3>
              <div><label style="font-size:0.8rem;color:var(--muted);">Telegram Bot Token ${s.has_telegram_bot_token ? "✅" : ""}</label><input id="set-tg-token" class="input" style="width:100%;" value="${escapeHtml(s.telegram_bot_token || "")}" placeholder="123456:ABC-DEF..." /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Telegram Chat ID</label><input id="set-tg-chat" class="input" style="width:100%;" value="${escapeHtml(s.telegram_chat_id || "")}" placeholder="123456789" /></div>
              <div style="display:grid;grid-template-columns:2fr 1fr;gap:8px;">
                <div><label style="font-size:0.8rem;color:var(--muted);">SMTP Host (<code>smtp_host</code>)</label><input id="set-smtp-host" name="smtp_host" class="input" style="width:100%;" value="${escapeHtml(s.smtp_host || "smtp.gmail.com")}" placeholder="smtp.gmail.com" /></div>
                <div><label style="font-size:0.8rem;color:var(--muted);">SMTP Port (<code>smtp_port</code>)</label><input id="set-smtp-port" name="smtp_port" type="number" min="1" max="65535" class="input" style="width:100%;" value="${escapeHtml(String(s.smtp_port || 587))}" placeholder="587" /></div>
              </div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Gmail Address (للإرسال وقراءة الوارد)</label><input id="set-smtp-user" class="input" style="width:100%;" value="${escapeHtml(s.smtp_user || "")}" placeholder="yourname@gmail.com" /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">Gmail App Password ${s.has_smtp_password ? "✅ (محفوظ)" : "(16 حرف من Google App Passwords)"}</label><input id="set-smtp-pass" class="input" style="width:100%;" value="${escapeHtml(s.smtp_password || "")}" placeholder="xxxx xxxx xxxx xxxx" /></div>
              <div><label style="font-size:0.8rem;color:var(--muted);">البريد المستلم (Email To — اختياري)</label><input id="set-email-to" class="input" style="width:100%;" value="${escapeHtml(s.email_to || "")}" placeholder="you@gmail.com" /></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px;">
                ${IS_LIVE ? `<button type="submit" class="btn btn-primary">💾 حفظ الإعدادات</button>
                <button type="button" class="btn btn-success" onclick="testNotify('telegram')">📲 اختبار Telegram</button>
                <button type="button" class="btn" onclick="testNotify('email')">📧 اختبار إرسال Email</button>
                <button type="button" class="btn btn-success" onclick="syncImapNow()">📥 سحب الوارد الآن (IMAP)</button>` : `<span class="badge">افتح عبر Start-Manager.bat للتعديل</span>`}
              </div>
            </div>
          </form>

          <div style="display:flex;flex-direction:column;gap:16px;">
            <form class="card" onsubmit="saveProfileForm(event, 'prof')">
              <h3 class="card-title" style="margin-bottom:10px;">👤 هويتي وإعدادات البروفايل (بدون تعديل ملفات JSON)</h3>
              <div style="display:grid;gap:8px;">
                <div><label style="font-size:0.8rem;color:var(--muted);">الاسم</label><input id="prof-name" class="input" style="width:100%;" value="${escapeHtml((DATA.accounts_config && DATA.accounts_config.owner_name) || "")}" placeholder="Your Name" /></div>
                <div><label style="font-size:0.8rem;color:var(--muted);">حساب X (@handle)</label><input id="prof-handle" class="input" style="width:100%;" value="${escapeHtml((DATA.accounts_config && DATA.accounts_config.owner_handle) || "")}" placeholder="@your_handle" /></div>
                <div><label style="font-size:0.8rem;color:var(--muted);">التخصص / شعار الـ Carousel</label><input id="prof-tagline" class="input" style="width:100%;" value="${escapeHtml((DATA.accounts_config && DATA.accounts_config.brand_tagline) || "")}" placeholder="AI & Knowledge Command Center" /></div>
                <div><label style="font-size:0.8rem;color:var(--muted);">رابط LinkedIn</label><input id="prof-li" class="input" style="width:100%;" value="${escapeHtml((DATA.linkedin_config && DATA.linkedin_config.owner_profile_url) || "")}" placeholder="https://www.linkedin.com/in/..." /></div>
                <div><label style="font-size:0.8rem;color:var(--muted);">كلمة بحث مخصصة لـ GitHub (اختياري)</label><input id="prof-gh" class="input" style="width:100%;" placeholder="مثال: ai-agent stars:>50" /></div>
                ${IS_LIVE ? `<button type="submit" class="btn btn-primary" style="margin-top:4px;">💾 حفظ الهوية</button>` : ""}
              </div>
            </form>

            <div class="card">
              <h3 class="card-title" style="margin-bottom:8px;">🔄 التشغيل الذاتي والجدولة اليومية</h3>
              <p style="font-size:0.86rem;color:var(--muted);">يمكنك تغيير موعد السحب اليومي مباشرةً من هنا ليتم تحديث <strong>Antigravity Automation</strong> وشبكة أمان <strong>Windows Task Scheduler (StartWhenAvailable)</strong> معًا.</p>
              <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px;padding:10px;border-radius:10px;background:rgba(148,163,184,0.08);border:1px solid var(--border);">
                <label for="sched-time-input" style="font-size:0.84rem;font-weight:600;">⏰ وقت السحب اليومي:</label>
                <input type="time" id="sched-time-input" class="input" style="width:130px;direction:ltr;" value="09:00" />
                <label style="display:flex;align-items:center;gap:6px;font-size:0.8rem;color:var(--muted);cursor:pointer;">
                  <input type="checkbox" id="sched-update-win" checked />
                  تحديث Windows (يعمل فور فتح اللاب)
                </label>
                ${IS_LIVE ? `<button type="button" class="btn btn-primary btn-sm" onclick="saveScheduleTime()">💾 حفظ وتطبيق الوقت</button>` : `<span class="badge">افتح عبر Start-Manager.bat للتعديل</span>`}
              </div>
              <div id="sched-status-line" style="font-size:0.78rem;color:var(--muted);margin-top:6px;">التوقيت الافتراضي: <strong>09:00</strong> بتوقيت <code>Africa/Cairo</code></div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;">
                ${IS_LIVE ? `<button class="btn btn-primary" onclick="syncExternalNow()">🔄 اسحب الأبحاث والكود الآن</button>` : ""}
                <button class="btn" onclick="copyText('powershell -ExecutionPolicy Bypass -File d:\\\\manager\\\\scripts\\\\set_intel_time.ps1 -Time &quot;' + ((document.getElementById('sched-time-input')||{}).value || '09:00') + '&quot;', 'تم نسخ أمر تعديل الوقت!')">📋 نسخ أمر PowerShell</button>
              </div>
            </div>

            <div class="card">
              <h3 class="card-title" style="margin-bottom:8px;">📄 مكتبة ملفات الـ PDF المحمّلة (<code>d:\\manager\\papers\\</code>)</h3>
              ${papers.length ? papers.map(p => `<div class="account-item"><span>📄 ${escapeHtml(p.filename)}</span><span class="badge">${p.size_kb} KB</span></div>`).join("") : `<p style="color:var(--muted);font-size:0.86rem;">لم يتم تحميل ملفات PDF بعد. اضغط «📚 APA 7th & PDF» على أي بطاقة بحث في الخلاصة الذكية لتحميلها.</p>`}
            </div>
          </div>
        </div>
      `;
    }

    function extractPlaybookProgress(body) {
      const lines = String(body || "").split(/\r?\n/);
      let total = 0, done = 0;
      lines.forEach(ln => {
        const m = ln.match(/^\s*[-*]\s+\[([ xX])\]\s+/);
        if (m) { total++; if (m[1].toLowerCase() === "x") done++; }
      });
      return { total, done };
    }

    function renderPlaybookBodyInteractive(pb) {
      const raw = String(pb.body || "");
      const lines = raw.split(/\r?\n/);
      let taskIdx = 0;
      let htmlParts = [];
      let mdBuf = [];
      const flushMd = () => {
        if (mdBuf.length) {
          htmlParts.push(`<div class="md-content">${renderMarkdown(mdBuf.join("\n"))}</div>`);
          mdBuf = [];
        }
      };
      lines.forEach(ln => {
        const m = ln.match(/^\s*[-*]\s+\[([ xX])\]\s+(.*)$/);
        if (m) {
          flushMd();
          const checked = m[1].toLowerCase() === "x";
          const curIdx = taskIdx++;
          htmlParts.push(`
            <label style="display:flex;align-items:flex-start;gap:8px;padding:6px 10px;margin:4px 0;background:var(--surface-2);border-radius:8px;cursor:pointer;${checked ? "opacity:0.65;text-decoration:line-through;" : ""}">
              <input type="checkbox" ${checked ? "checked" : ""} ${IS_LIVE ? "" : "disabled"} onchange="togglePlaybookTask('${jsStr(pb.path)}', ${curIdx}, this.checked)" style="margin-top:4px;accent-color:var(--green);" />
              <span style="font-size:0.88rem;line-height:1.5;">${renderInline(m[2])}</span>
            </label>
          `);
        } else {
          mdBuf.push(ln);
        }
      });
      flushMd();
      return htmlParts.join("");
    }

    function renderPlaybooks() {
      const allPb = filterItems(DATA.playbooks || []);
      const typeCounts = {
        all: allPb.length,
        project: allPb.filter(x => x.action_type === "project").length,
        comparison: allPb.filter(x => x.action_type === "comparison").length,
        playbook: allPb.filter(x => !x.action_type || x.action_type === "playbook").length
      };
      const statusCounts = {
        all: allPb.length,
        idea: allPb.filter(x => (x.status || "idea") === "idea").length,
        in_progress: allPb.filter(x => x.status === "in_progress").length,
        shipped: allPb.filter(x => x.status === "shipped").length
      };

      const toolbar = `
        <div class="card" style="padding:12px 14px;margin-bottom:16px;">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;">
            <div style="display:flex;flex-wrap:wrap;gap:6px;">
              <button class="btn btn-sm ${playbookTypeFilter==="all"?"btn-primary":""}" onclick="playbookTypeFilter='all';render();">الكل (${typeCounts.all})</button>
              <button class="btn btn-sm ${playbookTypeFilter==="project"?"btn-primary":""}" onclick="playbookTypeFilter='project';render();">🚀 مشاريع عملية (${typeCounts.project})</button>
              <button class="btn btn-sm ${playbookTypeFilter==="comparison"?"btn-primary":""}" onclick="playbookTypeFilter='comparison';render();">⚖️ مقارنات أدوات (${typeCounts.comparison})</button>
              <button class="btn btn-sm ${playbookTypeFilter==="playbook"?"btn-primary":""}" onclick="playbookTypeFilter='playbook';render();">📋 أدلة تطبيق (${typeCounts.playbook})</button>
            </div>
            ${IS_LIVE ? `<button class="btn btn-sm btn-success" onclick="showNewPlaybookForm=!showNewPlaybookForm;render();">${showNewPlaybookForm ? "✕ إغلاق المولّد" : "➕ أنشئ مشروع / مقارنة بالـ AI"}</button>` : ""}
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding-top:8px;border-top:1px solid var(--border);">
            <span style="font-size:0.78rem;color:var(--muted);">حالة التنفيذ:</span>
            <button class="btn btn-sm ${playbookStatusFilter==="all"?"btn-primary":""}" onclick="playbookStatusFilter='all';render();">الكل (${statusCounts.all})</button>
            <button class="btn btn-sm ${playbookStatusFilter==="idea"?"btn-primary":""}" onclick="playbookStatusFilter='idea';render();">💡 فكرة (${statusCounts.idea})</button>
            <button class="btn btn-sm ${playbookStatusFilter==="in_progress"?"btn-primary":""}" onclick="playbookStatusFilter='in_progress';render();">⚙️ قيد التنفيذ (${statusCounts.in_progress})</button>
            <button class="btn btn-sm ${playbookStatusFilter==="shipped"?"btn-primary":""}" onclick="playbookStatusFilter='shipped';render();">✅ مكتمل (${statusCounts.shipped})</button>
          </div>
        </div>
      `;

      const genForm = (IS_LIVE && showNewPlaybookForm) ? `
        <form class="card" style="margin-bottom:18px;border-inline-start:4px solid var(--accent);" onsubmit="generatePlaybookAi(event)">
          <h3 class="card-title" style="margin-bottom:10px;">⚡ مولّد المشاريع والمقارنات بالذكاء الاصطناعي</h3>
          <div class="inline-form" style="border:none;padding:0;margin-bottom:10px;">
            <div>
              <label>النوع</label>
              <select id="pb-type">
                <option value="project">🚀 مخطط مشروع عملي (Blueprint)</option>
                <option value="comparison">⚖️ مقارنة أدوات / نماذج</option>
                <option value="playbook">📋 دليل تنفيذ خطوة بخطوة</option>
              </select>
            </div>
            <div>
              <label>المجال</label>
              <select id="pb-domain">
                <option value="ai-agents">🤖 AI & Agents</option>
                <option value="research-nursing">🏥 المعلوماتية الصحية والبحث</option>
                <option value="automation">⚡ الإنتاجية والأتمتة</option>
              </select>
            </div>
            <div>
              <label>أو استلهم من بطاقة Smart Feed (اختياري)</label>
              <select id="pb-feed-pick" onchange="pickFeedForPlaybook(this.value)">
                <option value="">— اختر بطاقة حديثة —</option>
                ${(DATA.atomic_items || []).slice(0, 15).map(a => `<option value="${escapeHtml(a.id)}">${escapeHtml((a.title || "").slice(0, 65))}</option>`).join("")}
              </select>
            </div>
          </div>
          <div style="margin-bottom:8px;">
            <label style="font-size:0.78rem;color:var(--muted);">عنوان المشروع أو المقارنة</label>
            <input id="pb-topic" class="input" style="width:100%;" placeholder="مثلاً: مقارنة بين LangGraph و CrewAI لمشاريع الرعاية الصحية..." required />
          </div>
          <div style="margin-bottom:10px;">
            <label style="font-size:0.78rem;color:var(--muted);">تفاصيل أو سياق إضافي (اختياري)</label>
            <textarea id="pb-context" style="min-height:70px;" placeholder="أضف متطلباتك أو قيودك (مثلاً: تشغيل محلي بدون تكلفة API)..."></textarea>
          </div>
          <div style="display:flex;gap:8px;">
            <button type="submit" class="btn btn-primary" ${playbookGenBusy ? "disabled" : ""}>${playbookGenBusy ? "⏳ جاري الإنشاء..." : "🪄 أنشئ المخطط الآن"}</button>
            <button type="button" class="btn" onclick="showNewPlaybookForm=false;render();">إلغاء</button>
          </div>
        </form>
      ` : "";

      const items = allPb.filter(it => {
        const typ = it.action_type || "playbook";
        const st = it.status || "idea";
        if (playbookTypeFilter !== "all" && typ !== playbookTypeFilter) return false;
        if (playbookStatusFilter !== "all" && st !== playbookStatusFilter) return false;
        return true;
      });

      if (!items.length) return toolbar + genForm + `<div class="empty">لا توجد مشاريع أو مقارنات مطابقة حالياً.</div>`;

      const actionLabels = {
        "project": "🚀 مشروع عملي",
        "comparison": "⚖️ مقارنة أدوات",
        "playbook": "📋 دليل تطبيق"
      };
      const statusLabels = {
        "idea": { text: "💡 فكرة", cls: "pending" },
        "in_progress": { text: "⚙️ قيد التنفيذ", cls: "ai-agents" },
        "shipped": { text: "✅ مكتمل", cls: "approved" },
        "archived": { text: "📦 مؤرشف", cls: "discarded" }
      };

      return toolbar + genForm + `<div class="cards">${items.map(it => {
        const domainBadges = (it.domains || []).filter(Boolean).map(d =>
          `<span class="badge ${d}">${DOMAIN_LABELS[d] || d}</span>`
        ).join("");
        const actBadge = `<span class="badge ai-agents">${actionLabels[it.action_type] || "📋 دليل تطبيق"}</span>`;
        const curStatus = it.status || "idea";
        const stInfo = statusLabels[curStatus] || statusLabels.idea;
        const prog = extractPlaybookProgress(it.body);
        const pct = prog.total ? Math.round((prog.done / prog.total) * 100) : 0;
        const progressHtml = prog.total ? `
          <div style="margin-bottom:10px;padding:8px 10px;background:var(--surface-2);border-radius:8px;">
            <div style="display:flex;justify-content:space-between;font-size:0.78rem;color:var(--muted);margin-bottom:4px;">
              <span>تقدم التنفيذ</span>
              <span>${prog.done} / ${prog.total} خطوات (${pct}%)</span>
            </div>
            <div style="height:6px;background:var(--border);border-radius:999px;overflow:hidden;">
              <div style="height:100%;width:${pct}%;background:var(--green);transition:width 0.25s;"></div>
            </div>
          </div>
        ` : "";

        const liveBtns = IS_LIVE ? `
          <button class="btn btn-sm ${curStatus==="idea"?"btn-primary":""}" onclick="updatePlaybookStatus('${jsStr(it.path)}', 'idea')">💡 فكرة</button>
          <button class="btn btn-sm ${curStatus==="in_progress"?"btn-primary":""}" onclick="updatePlaybookStatus('${jsStr(it.path)}', 'in_progress')">⚙️ قيد التنفيذ</button>
          <button class="btn btn-sm btn-success" onclick="updatePlaybookStatus('${jsStr(it.path)}', 'shipped')">✅ مكتمل</button>
          <button class="btn btn-sm" onclick="promotePlaybookToDraft('${jsStr(it.path)}')">✍️ حوّل لمسودة</button>
        ` : "";

        return `
          <article class="card">
            <div class="card-header">
              <h2 class="card-title">${escapeHtml(it.title)}</h2>
              <div class="badges">
                ${actBadge}
                <span class="badge ${stInfo.cls}">${stInfo.text}</span>
                ${domainBadges}
                ${it.date ? `<span class="badge">📅 ${escapeHtml(it.date)}</span>` : ""}
              </div>
            </div>
            ${progressHtml}
            ${renderPlaybookBodyInteractive(it)}
            <div class="card-actions">
              <button class="btn btn-sm btn-primary" onclick="copyPlaybookText('${jsStr(it.path)}')">📋 نسخ المخطط</button>
              <button class="btn btn-sm" onclick="sendPlaybookToCarousel('${jsStr(it.path)}')">🎨 لـ Carousel</button>
              ${liveBtns}
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    let allDeepOpen = false;
    window.toggleAllDeep = function() {
      allDeepOpen = !allDeepOpen;
      document.querySelectorAll("details.deep-box").forEach(el => { el.open = allDeepOpen; });
      document.getElementById("toggle-all-deep").textContent = allDeepOpen
        ? "📁 طي كل التفاصيل العميقة"
        : "📖 فتح كل التفاصيل العميقة";
    };

    function renderGenericList(items, emptyMsg) {
      const filtered = filterItems(items);
      if (!filtered.length) return `<div class="empty">${emptyMsg}</div>`;
      return `<div class="cards">${filtered.map(it => {
        const domainBadges = (it.domains || []).filter(Boolean).map(d =>
          `<span class="badge ${d}">${DOMAIN_LABELS[d] || d}</span>`
        ).join("");
        return `
          <article class="card">
            <div class="card-header">
              <h2 class="card-title">${escapeHtml(it.title)}</h2>
              <div class="badges">
                ${activeTab !== "weekly" ? platformBadge(it.platform) : ""}
                ${domainBadges}
                ${it.date ? `<span class="badge">📅 ${escapeHtml(it.date)}</span>` : ""}
              </div>
            </div>
            <div class="md-content">${renderMarkdown(it.body)}</div>
          </article>
        `;
      }).join("")}</div>`;
    }

    function renderAccounts() {
      const domains = DATA.accounts_config.domains || {};
      const muted = DATA.accounts_config.muted_accounts || [];

      const addForm = IS_LIVE ? `
        <form class="inline-form" onsubmit="addAccount(event)">
          <div>
            <label>المجال (X)</label>
            <select id="acc-domain">
              <option value="ai-agents">AI & Agents</option>
              <option value="research-nursing">المعلوماتية الصحية والبحث</option>
              <option value="automation">الإنتاجية والأتمتة</option>
            </select>
          </div>
          <div><label>الحساب (@handle)</label><input id="acc-handle" placeholder="@username" required /></div>
          <div><label>الاسم</label><input id="acc-name" placeholder="Display Name" /></div>
          <div><label>الأولوية</label><select id="acc-priority"><option value="high">high</option><option value="medium">medium</option></select></div>
          <div><label>ملاحظة</label><input id="acc-note" placeholder="وصف مختصر..." /></div>
          <div><button type="submit" class="btn btn-primary" style="width:100%;">➕ إضافة حساب</button></div>
        </form>
      ` : "";

      const xGrid = `<div class="accounts-grid">${Object.entries(domains).map(([key, cfg]) => {
        const listLink = cfg.list_url ? `<a href="${escapeHtml(cfg.list_url)}" target="_blank" class="btn btn-sm">فتح القائمة ↗</a>` : `<span class="badge">متابعة فردية</span>`;
        const accs = (cfg.accounts || []).map(a => `
          <div class="account-item">
            <div>
              <a class="handle" href="https://x.com/${escapeHtml((a.handle || "").replace(/^@/, ""))}" target="_blank">${escapeHtml(a.handle)}</a>
              <div style="font-size:0.8rem;color:var(--muted);">${escapeHtml(a.note || "")}</div>
            </div>
            <div style="display:flex;align-items:center;gap:6px;">
              <span class="badge">${escapeHtml(a.priority || "medium")}</span>
              ${IS_LIVE ? `<button class="btn btn-sm btn-danger" onclick="removeAccount('${jsStr(key)}', '${jsStr(a.handle)}')">✕</button>` : ""}
            </div>
          </div>
        `).join("") || `<p style="color:var(--muted);font-size:0.85rem;">لا توجد حسابات بعد.</p>`;
        return `<div class="card"><div class="card-header"><h3 class="card-title">${escapeHtml(cfg.label_ar || key)}</h3>${listLink}</div>${accs}</div>`;
      }).join("")}</div>`;

      const muteSection = `
        <div class="card" style="margin-top:20px;">
          <div class="card-header">
            <h3 class="card-title">🔇 قائمة الحسابات المكتومة (Noise Filter — يتم تجاهلها في الرصد)</h3>
            <span class="badge">${muted.length} حساب</span>
          </div>
          ${IS_LIVE ? `
            <form class="inline-form" style="margin:10px 0;padding:12px;" onsubmit="addMuted(event)">
              <div><label>اسم الحساب (@handle)</label><input id="mute-handle" placeholder="@noisy_account" required /></div>
              <div><label>السبب</label><input id="mute-reason" placeholder="منشورات آلية متكررة..." /></div>
              <div><button type="submit" class="btn btn-danger" style="width:100%;">🔇 كتم الحساب</button></div>
            </form>
          ` : ""}
          ${muted.map(m => `
            <div class="account-item">
              <div>
                <span class="handle">${escapeHtml(m.handle)}</span>
                <div style="font-size:0.8rem;color:var(--muted);">${escapeHtml(m.reason || "")}</div>
              </div>
              ${IS_LIVE ? `<button class="btn btn-sm" onclick="removeMuted('${jsStr(m.handle)}')">إلغاء الكتم</button>` : ""}
            </div>
          `).join("") || `<p style="color:var(--muted);">لا توجد حسابات مكتومة.</p>`}
        </div>
      `;

      const liDomains = (DATA.linkedin_config && DATA.linkedin_config.domains) || {};
      const liEntries = Object.entries(liDomains).filter(([, c]) => (c.accounts || []).length > 0);
      const liSection = liEntries.length ? `
        <h3 style="margin:24px 0 12px;">in حسابات وصفحات LinkedIn المتابَعة</h3>
        <div class="accounts-grid">${liEntries.map(([key, cfg]) => {
          const accs = (cfg.accounts || []).map(a => `
            <div class="account-item">
              <div>
                <a class="handle" href="${escapeHtml(safeHref(a.url) || "https://www.linkedin.com")}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.handle)}</a>
                <div style="font-size:0.8rem;color:var(--muted);">${escapeHtml(a.note || "")}</div>
              </div>
              <span class="badge">${escapeHtml(a.priority || "medium")}</span>
            </div>
          `).join("");
          return `<div class="card"><div class="card-header"><h3 class="card-title">${escapeHtml(cfg.label_ar || key)}</h3><span class="badge" style="background:rgba(10,102,194,0.22);color:#7dd3fc;">in LinkedIn</span></div>${accs}</div>`;
        }).join("")}</div>
      ` : "";

      return addForm + xGrid + muteSection + liSection;
    }

    function render() {
      document.getElementById("page-title").textContent = TAB_TITLES[activeTab] || "";
      const toolbar = document.getElementById("toolbar");
      const statusFilter = document.getElementById("status-filter");
      const skillStateFilter = document.getElementById("skill-state-filter");
      const platFilter = document.getElementById("platform-filter");
      const domFilter = document.getElementById("domain-filter");

      const showToolbar = !["today", "accounts", "weekly", "carousel", "growth", "settings"].includes(activeTab);
      toolbar.style.display = showToolbar ? "flex" : "none";
      statusFilter.style.display = (activeTab === "proposals") ? "inline-block" : "none";
      skillStateFilter.style.display = activeTab === "skills" ? "inline-block" : "none";
      platFilter.style.display = activeTab === "skills" ? "none" : "inline-block";
      domFilter.style.display = activeTab === "skills" ? "none" : "inline-block";

      const content = document.getElementById("content");
      if (activeTab === "today") content.innerHTML = renderToday();
      else if (activeTab === "feed") content.innerHTML = renderSmartFeed();
      else if (activeTab === "playbooks") content.innerHTML = renderPlaybooks();
      else if (activeTab === "carousel") content.innerHTML = renderCarouselStudio();
      else if (activeTab === "growth") content.innerHTML = renderGrowth();
      else if (activeTab === "settings") { content.innerHTML = renderSettings(); if (IS_LIVE && window.loadScheduleTime) window.loadScheduleTime(); }
      else if (activeTab === "weekly") content.innerHTML = renderGenericList(DATA.weekly || [], "لا يوجد رادار أسبوعي بعد.");
      else if (activeTab === "inbox") content.innerHTML = renderInbox();
      else if (activeTab === "drafts") content.innerHTML = renderDrafts();
      else if (activeTab === "digests") content.innerHTML = renderGenericList(DATA.digests, "لا توجد ملخصات يومية بعد.");
      else if (activeTab === "knowledge") content.innerHTML = renderGenericList(DATA.knowledge, "قاعدة المعرفة فارغة حالياً.");
      else if (activeTab === "skills") content.innerHTML = renderSkills();
      else if (activeTab === "proposals") content.innerHTML = renderProposals();
      else if (activeTab === "accounts") content.innerHTML = renderAccounts();
    }

    function findDraftByPath(path) {
      return (DATA.drafts || []).find(d => d.path === path);
    }

    window.copyByPath = function(path) {
      const d = findDraftByPath(path);
      if (d) copyText(getActiveDraftText(d), "تم نسخ المسودة!");
    };
    window.copyAndOpenByPath = function(path) {
      const d = findDraftByPath(path);
      if (!d) return;
      copyText(getActiveDraftText(d), "تم نسخ النص وفتح المصدر!");
      const safeSrc = safeHref(d.source);
      if (safeSrc) window.open(safeSrc, "_blank", "noopener,noreferrer");
    };
    window.setDraftStatusTab = function(st) { draftStatusTab = st; editingDraftPath = null; render(); };
    window.setDraftLaneTab = function(lane) { draftLaneTab = lane; editingDraftPath = null; render(); };
    window.setDraftVariant = function(path, variant) { selectedVariants[path] = variant; render(); };
    window.toggleNewDraftForm = function() { showNewDraftForm = !showNewDraftForm; render(); };
    window.updateNewDraftCounter = function() {
      const el = document.getElementById("nd-counter");
      const body = document.getElementById("nd-body");
      const plat = document.getElementById("nd-platform");
      const typ = document.getElementById("nd-type");
      if (!el || !body) return;
      const len = body.value.trim().length;
      if (plat.value === "x" && typ.value !== "thread") {
        el.textContent = `${len} / 280 حرف${len > 280 ? " ⚠️" : ""}`;
        el.className = "badge" + (len > 280 ? " overlimit" : "");
      } else {
        el.textContent = `${len} حرف`;
        el.className = "badge";
      }
    };
    window.updateEditCounter = function(idx, plat, typ) {
      const el = document.getElementById(`edit-counter-${idx}`);
      const ta = document.getElementById(`draft-editor-${idx}`);
      if (!el || !ta) return;
      el.innerHTML = charCountBadge({ platform: plat, type: typ }, ta.value);
    };
    window.createNewDraft = async function(ev) {
      ev.preventDefault();
      try {
        await apiPost("/api/drafts/create", {
          platform: document.getElementById("nd-platform").value,
          type: document.getElementById("nd-type").value,
          domain: document.getElementById("nd-domain").value,
          title: document.getElementById("nd-title").value.trim(),
          context: document.getElementById("nd-context").value.trim(),
          source: document.getElementById("nd-source").value.trim(),
          body: document.getElementById("nd-body").value.trim()
        });
        showNewDraftForm = false;
        draftStatusTab = "pending";
        showToast("تم إنشاء وحفظ المسودة بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.startDraftEdit = function(path) { editingDraftPath = path; render(); };
    window.cancelDraftEdit = function() { editingDraftPath = null; render(); };
    window.openPublishComposer = function(path) {
      const d = findDraftByPath(path);
      if (!d) return;
      const text = getActiveDraftText(d).trim();
      const plat = String(d.platform || "x").toLowerCase();
      const typ = String(d.type || "").toLowerCase();
      const src = String(d.source || "").trim();

      if (plat === "x") {
        copyText(text, "تم نسخ النص وفتح نافذة X الجاهزة للنشر!");
        if (typ === "reply") {
          const m = src.match(/status\/(\d+)/);
          if (m) {
            window.open(`https://x.com/intent/tweet?in_reply_to=${m[1]}&text=${encodeURIComponent(text)}`, "_blank", "noopener");
            return;
          }
        }
        if (typ === "quote" && src) {
          window.open(`https://x.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(src)}`, "_blank", "noopener");
          return;
        }
        window.open(`https://x.com/intent/tweet?text=${encodeURIComponent(text)}`, "_blank", "noopener");
        return;
      }

      const safeSrc = safeHref(src);
      if (plat === "linkedin") {
        if ((typ === "comment" || typ === "reply" || typ === "dm_reply") && safeSrc) {
          copyText(text, "تم نسخ التعليق وفتح منشور LinkedIn — اعمل Ctrl+V مباشرة!");
          window.open(safeSrc, "_blank", "noopener,noreferrer");
          return;
        }
        copyText(text, "تم نسخ المنشور وفتح نافذة النشر في LinkedIn — اعمل Ctrl+V مباشرة!");
        window.open("https://www.linkedin.com/feed/?shareActive=true", "_blank", "noopener,noreferrer");
        return;
      }

      copyText(text, "تم نسخ النص!");
      if (safeSrc) window.open(safeSrc, "_blank", "noopener,noreferrer");
    };
    window.resetSmartFeedFilters = function() {
      feedPlatform = "all";
      feedDomain = "all";
      feedDateRange = "all";
      feedTopic = "";
      feedSort = "newest";
      const s = document.getElementById("search-input");
      const p = document.getElementById("platform-filter");
      const d = document.getElementById("domain-filter");
      if (s) s.value = "";
      if (p) p.value = "all";
      if (d) d.value = "all";
      render();
    };
    window.markFilteredFeedRead = async function() {
      if (!lastFeedFilteredUnreadIds.length) return;
      try {
        const res = await apiPost("/api/items/bulk_read", { ids: lastFeedFilteredUnreadIds });
        showToast(`✓ تم تحديد ${res.count || lastFeedFilteredUnreadIds.length} بطاقة كمقروءة!`);
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.pickFeedForPlaybook = function(id) {
      if (!id) return;
      const it = (DATA.atomic_items || []).find(a => a.id === id);
      if (!it) return;
      const t = document.getElementById("pb-topic");
      const c = document.getElementById("pb-context");
      if (t) t.value = it.title || "";
      if (c) c.value = (it.summary_md || "") + (it.url ? "\nالمصدر: " + it.url : "");
    };
    window.generatePlaybookAi = async function(ev) {
      ev.preventDefault();
      const action_type = document.getElementById("pb-type").value;
      const domain = document.getElementById("pb-domain").value;
      const topic = document.getElementById("pb-topic").value.trim();
      const context = document.getElementById("pb-context").value.trim();
      if (!topic) return;
      playbookGenBusy = true;
      render();
      try {
        const res = await apiPost("/api/playbooks/generate", { action_type, domain, topic, context });
        showNewPlaybookForm = false;
        showToast(res.message || "تم إنشاء المخطط بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
      finally { playbookGenBusy = false; render(); }
    };
    window.updatePlaybookStatus = async function(path, status) {
      try { await apiPost("/api/playbooks/update", { path, status }); showToast("تم تحديث حالة المشروع!"); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.togglePlaybookTask = async function(path, index, done) {
      try { await apiPost("/api/playbooks/toggle_task", { path, index, done }); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.copyPlaybookText = function(path) {
      const pb = (DATA.playbooks || []).find(x => x.path === path);
      if (pb) copyText(`${pb.title}\n\n${pb.body}`, "تم نسخ المخطط بالكامل!");
    };
    window.sendPlaybookToCarousel = function(path) {
      const pb = (DATA.playbooks || []).find(x => x.path === path);
      if (!pb) return;
      carouselRawText = `${pb.title}\nملخص عملي من مختبر المشاريع\n---\n${(pb.body || "").slice(0, 600)}`;
      switchTab("carousel");
      showToast("تم إرسال المخطط إلى استوديو الـ Carousel!");
    };
    window.promotePlaybookToDraft = async function(path) {
      const pb = (DATA.playbooks || []).find(x => x.path === path);
      if (!pb) return;
      try {
        await apiPost("/api/items/promote", {
          dest: "draft",
          title: pb.title,
          summary: (pb.body || "").slice(0, 800),
          platform: "linkedin",
          domain: (pb.domains && pb.domains[0]) || "ai-agents"
        });
        showToast("✍️ تم تحويل المخطط إلى مسودة LinkedIn في طابور المراجعة!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.selectSkillForRunner = function(key) {
      skillRunnerKey = key;
      render();
      const el = document.getElementById("skill-runner-box");
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    window.loadDraftIntoSkillRunner = function(path) {
      if (!path) return;
      const d = findDraftByPath(path);
      if (!d) return;
      skillRunnerInput = getActiveDraftText(d);
      const ta = document.getElementById("sr-input");
      if (ta) ta.value = skillRunnerInput;
    };
    window.runSkillLive = async function() {
      const sel = document.getElementById("sr-skill");
      const ta = document.getElementById("sr-input");
      if (sel) skillRunnerKey = sel.value;
      if (ta) skillRunnerInput = ta.value;
      if (!skillRunnerKey || !skillRunnerInput.trim()) {
        showToast("اختر مهارة وأدخل النص أولاً!");
        return;
      }
      const parts = skillRunnerKey.split(":");
      const scope = parts[0], state = parts[1], name = parts.slice(2).join(":");
      skillRunnerBusy = true;
      render();
      try {
        const res = await apiPost("/api/skills/run", { scope, state, name, input: skillRunnerInput.trim() });
        skillRunnerOutput = res.output || "";
        showToast(`✅ تم تشغيل المهارة '${name}' بنجاح وتحديث عدّاد الاستخدام!`);
      } catch (e) {
        showToast("خطأ: " + e.message);
      } finally {
        skillRunnerBusy = false;
        render();
      }
    };
    window.saveSkillOutput = async function(dest) {
      if (!skillRunnerOutput) return;
      const parts = (skillRunnerKey || "global:active:skill").split(":");
      const name = parts.slice(2).join(":") || "skill";
      try {
        await apiPost("/api/skills/save_output", {
          dest,
          skill: name,
          title: `ناتج مهارة ${name}`,
          body: skillRunnerOutput
        });
        showToast(dest === "draft" ? "✍️ تم حفظ النتيجة في المسودات!" : "🧠 تم حفظ النتيجة في قاعدة المعرفة!");
      } catch (e) {
        showToast("خطأ: " + e.message);
      }
    };
    window.runMcpToolTest = async function() {
      const sel = document.getElementById("mcp-tool");
      const inp = document.getElementById("mcp-arg");
      if (sel) mcpTestTool = sel.value;
      if (inp) mcpTestArg = inp.value;
      mcpTestBusy = true;
      render();
      try {
        const res = await apiPost("/api/mcp/test", { tool: mcpTestTool, arg: mcpTestArg.trim() });
        mcpTestResult = { tool: res.tool, latency_ms: res.latency_ms, result: res.result };
        showToast(`🔌 استجاب سيرفر MCP في ${res.latency_ms} ms!`);
      } catch (e) {
        showToast("خطأ: " + e.message);
      } finally {
        mcpTestBusy = false;
        render();
      }
    };
    window.toggleStyleMemoryPreview = function() { showStyleMemory = !showStyleMemory; render(); };
    window.clearStyleMemory = async function() {
      if (!confirm("تصفير ذاكرة الأسلوب المتعلّمة بالكامل؟")) return;
      try { await apiPost("/api/style-memory/clear", {}); showStyleMemory = false; showToast("تم تصفير ذاكرة الأسلوب."); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.saveDraftEdit = async function(path, idx) {
      const editorEl = document.getElementById(`draft-editor-${idx}`);
      const d = findDraftByPath(path);
      const body = editorEl ? editorEl.value : (d ? d.body : "");
      try {
        await apiPost("/api/drafts/update", { path, body });
        editingDraftPath = null;
        showToast("💾 تم حفظ التعديل وتعلّم أسلوبك في ذاكرة الأسلوب!");
      }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.updateDraftStatus = async function(path, status) {
      const d = findDraftByPath(path);
      if (status === "approved" && d) {
        copyText(getActiveDraftText(d).trim(), "");
      }
      try {
        await apiPost("/api/drafts/update", { path, status });
        if (status === "approved") {
          showToast("✅ تم الاعتماد + الحفظ في ذاكرة الأسلوب + نسخ النص! اضغط «افتح نافذة النشر الجاهزة»");
        } else if (status === "posted") {
          showToast("🚀 تم التسجيل كـ «تم النشر» وإضافته لإحصائيات النمو!");
        } else {
          showToast("تم تحديث حالة المسودة: " + status);
        }
      }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.updateInboxStatus = async function(path, status) {
      try { await apiPost("/api/inbox/update", { path, status }); showToast("تم تحديث حالة التنبيه: " + status); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.handleProposal = async function(path, action) {
      try { const r = await apiPost("/api/proposals/action", { path, action }); showToast(r.message || "تم التحديث!"); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.addAccount = async function(ev) {
      ev.preventDefault();
      try {
        await apiPost("/api/accounts/add", {
          domain: document.getElementById("acc-domain").value,
          handle: document.getElementById("acc-handle").value.trim(),
          name: document.getElementById("acc-name").value.trim(),
          priority: document.getElementById("acc-priority").value,
          note: document.getElementById("acc-note").value.trim()
        });
        showToast("تمت إضافة الحساب!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.removeAccount = async function(domain, handle) {
      try { await apiPost("/api/accounts/remove", { domain, handle }); showToast("تم حذف الحساب!"); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.addMuted = async function(ev) {
      ev.preventDefault();
      try {
        await apiPost("/api/muted/add", {
          handle: document.getElementById("mute-handle").value.trim(),
          reason: document.getElementById("mute-reason").value.trim()
        });
        showToast("تم كتم الحساب بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.removeMuted = async function(handle) {
      try { await apiPost("/api/muted/remove", { handle }); showToast("تم إلغاء الكتم!"); }
      catch (e) { showToast("خطأ: " + e.message); }
    };

    window.startSkillEdit = function(key) { editingSkillKey = key; render(); };
    window.cancelSkillEdit = function() { editingSkillKey = null; render(); };
    window.saveSkillEdit = async function(scope, state, name, idx) {
      const content = document.getElementById(`skill-editor-${idx}`).value;
      editingSkillKey = null;
      try {
        const r = await apiPost("/api/skills/save", { scope, state, name, content });
        showToast(r.message || "تم حفظ SKILL.md بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.skillAction = async function(scope, state, name, action) {
      try {
        const r = await apiPost("/api/skills/action", { scope, state, name, action });
        showToast(r.message || "تم التحديث!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.toggleItemState = async function(id, field, val) {
      try { await apiPost("/api/items/state", { id, [field]: val }); }
      catch (e) { showToast("خطأ: " + e.message); }
    };
    window.promoteItem = async function(id, dest) {
      const it = (DATA.atomic_items || []).find(x => x.id === id);
      if (!it) return;
      try {
        const r = await apiPost("/api/items/promote", { dest, title: it.title, summary: it.summary_md, deep: it.deep_md, url: it.url, platform: it.platform, domain: it.domain });
        showToast(r.message || "تم!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.resolveCitationByQuery = async function(query) {
      showToast("جاري جلب مرجع APA 7th و BibTeX...");
      try {
        const r = await apiPost("/api/academic/cite", { query });
        citationModalData = r.citation;
        render();
        showToast("تم تجهيز المرجع!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.quickResolveCitation = async function(ev) {
      ev.preventDefault();
      await window.resolveCitationByQuery(document.getElementById("quick-cite-input").value.trim());
    };
    window.downloadPaperPdf = async function(pdf_url, title) {
      showToast("جاري تحميل ملف الـ PDF...");
      try {
        const r = await apiPost("/api/academic/download_pdf", { pdf_url, title });
        showToast(r.message || "تم التحميل!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.quickSummarizeUrl = async function(ev) {
      ev.preventDefault();
      showToast("جاري قراءة وتلخيص الرابط بالذكاء الاصطناعي...");
      try {
        const r = await apiPost("/api/ai/summarize_url", { url: document.getElementById("quick-url-input").value.trim() });
        quickUrlSummary = r;
        render();
        showToast("تم التلخيص!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.aiRewriteDraft = async function(path, style) {
      const d = findDraftByPath(path);
      if (!d) return;
      showToast("جاري إعادة الصياغة بالـ AI...");
      try {
        const r = await apiPost("/api/ai/rewrite", { text: getActiveDraftText(d), style });
        const variants = parseDraftVariants(d.body);
        let newBody = r.rewritten;
        if (variants.hasVariants) {
          const curVar = selectedVariants[d.path] || "short";
          const nextShort = curVar === "short" ? r.rewritten : variants.short;
          const nextDeep = curVar === "deep" ? r.rewritten : variants.deep;
          newBody = `<!-- VARIANT_SHORT -->\n${nextShort}\n<!-- END_VARIANT_SHORT -->\n\n<!-- VARIANT_DEEP -->\n${nextDeep}\n<!-- END_VARIANT_DEEP -->`;
        }
        await apiPost("/api/drafts/update", { path, body: newBody, skip_style_memory: true });
        showToast("تمت إعادة الصياغة وحفظها للمراجعة!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    let syncPoller = null;
    function getClipperBookmarkletHref() {
      const code = `(function(){var h=location.hostname,p=h.includes('linkedin')?'linkedin':(h.includes('x.com')||h.includes('twitter.com')?'x':'');if(!p){alert('افتح صفحة X أو LinkedIn أولاً ثم اضغط على هذا الزر.');return;}var items=[];if(p==='x'){document.querySelectorAll('article[data-testid="tweet"]').forEach(function(a){if(items.length>=10)return;var t=a.querySelector('[data-testid="tweetText"]');var u=a.querySelector('[data-testid="User-Name"]');var l=a.querySelector('a[href*="/status/"]');var txt=t?t.innerText.trim():'';if(txt.length>20)items.push({author:u?u.innerText.split('\\n')[0]:'X User',text:txt.slice(0,900),url:l?l.href:location.href});});}else{document.querySelectorAll('.feed-shared-update-v2,[data-urn*="activity"]').forEach(function(a){if(items.length>=10)return;var txt=(a.innerText||'').trim();if(txt.length>40){var lines=txt.split('\\n').filter(Boolean);items.push({author:lines[0]||'LinkedIn',text:lines.slice(0,8).join(' ').slice(0,900),url:location.href});}});}if(!items.length){alert('لم يتم العثور على منشورات ظاهرة في الصفحة — اعمل Scroll بسيط وجرّب تاني.');return;}var payload=JSON.stringify({platform:p,items:items});window.open('http://127.0.0.1:8765/#cc_import='+encodeURIComponent(payload),'_blank');})();`;
      return "javascript:" + code;
    }

    window.syncImapNow = async function() {
      showToast("📥 جاري سحب أحدث رسائل Gmail عبر IMAP...");
      try {
        const res = await apiPost("/api/imap/sync", { limit: 12 });
        showToast(res.message || "تمت مزامنة البريد الإلكتروني!");
      } catch (e) { showToast("خطأ IMAP: " + e.message); }
    };

    window.loadScheduleTime = async function() {
      if (!IS_LIVE) return;
      try {
        const resp = await fetch("/api/schedule/get", { credentials: "same-origin" });
        if (!resp.ok) return;
        const data = await resp.json();
        const inp = document.getElementById("sched-time-input");
        const st = document.getElementById("sched-status-line");
        if (inp && data.time) inp.value = data.time;
        if (st && data.time) {
          st.innerHTML = `الموعد الحالي: <strong>${escapeHtml(data.time)}</strong> (${escapeHtml(data.timezone || "Africa/Cairo")}) — ${data.antigravity_found ? "Antigravity ✅" : "Antigravity غير موجود ⚠️"}`;
        }
      } catch (_e) {}
    };

    window.saveScheduleTime = async function() {
      const inp = document.getElementById("sched-time-input");
      const winChk = document.getElementById("sched-update-win");
      const st = document.getElementById("sched-status-line");
      const timeVal = inp ? inp.value.trim() : "";
      if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(timeVal)) {
        showToast("⚠️ اختر وقتاً صحيحاً بصيغة HH:mm");
        return;
      }
      if (st) st.textContent = "⏳ جاري تحديث جدول السحب اليومي...";
      try {
        const res = await apiPost("/api/schedule/set", {
          time: timeVal,
          update_windows: winChk ? !!winChk.checked : true
        });
        showToast(res.message || ("✅ تم تحديث الموعد إلى " + timeVal));
        if (st) {
          const agLabel = res.antigravity_updated ? "Antigravity ✅" : "Antigravity —";
          const winLabel = res.windows_updated ? "Windows ✅ (StartWhenAvailable)" : (res.windows_error ? "Windows ⚠️" : "Windows —");
          st.innerHTML = `الموعد الجديد: <strong>${escapeHtml(res.time || timeVal)}</strong> (${escapeHtml(res.timezone || "Africa/Cairo")}) — ${agLabel} | ${winLabel}`;
        }
      } catch (e) {
        showToast("خطأ تحديث الجدولة: " + e.message);
        if (st) st.textContent = "⚠️ فشل التحديث: " + e.message;
      }
    };

    window.submitManualSocialImport = async function(ev) {
      ev.preventDefault();
      const platform = document.getElementById("imp-plat").value;
      const raw_text = document.getElementById("imp-raw").value.trim();
      if (!raw_text) return;
      showToast("⏳ جاري تحليل المنشورات وتوليد البطاقات والمسودات...");
      try {
        const res = await apiPost("/api/import/social", { platform, raw_text });
        document.getElementById("imp-raw").value = "";
        showToast(res.message || "تم الاستيراد بنجاح!");
      } catch (e) { showToast("خطأ الاستيراد: " + e.message); }
    };

    window.syncExternalNow = async function() {
      const bar = document.getElementById("sync-progress-bar");
      if (bar) bar.style.display = "block";
      showToast("🚀 بدأ تشغيل الـ 5 وكلاء المتوازين (LangGraph)...");
      try {
        await apiPost("/api/sync/external", {});
        if (syncPoller) clearInterval(syncPoller);
        syncPoller = setInterval(async () => {
          try {
            const st = await (await fetch("/api/sync/status")).json();
            document.getElementById("sync-agent-label").textContent = st.agent || "LangGraph";
            document.getElementById("sync-step-badge").textContent = `${st.step || 1} / ${st.total_steps || 5}`;
            document.getElementById("sync-message").textContent = st.message || "";
            const pct = Math.min(100, Math.max(10, Math.round(((st.step || 1) / (st.total_steps || 5)) * 100)));
            document.getElementById("sync-fill").style.width = pct + "%";
            if (st.state === "done" || st.state === "error") {
              clearInterval(syncPoller);
              syncPoller = null;
              await refreshData();
              showToast(st.message || "تم التحديث!");
              setTimeout(() => { if (bar) bar.style.display = "none"; }, 5000);
            }
          } catch (_) {}
        }, 1200);
      } catch (e) {
        if (bar) bar.style.display = "none";
        showToast("خطأ: " + e.message);
      }
    };
    window.saveProfileForm = async function(ev, prefix) {
      ev.preventDefault();
      try {
        const ghEl = document.getElementById(`${prefix}-gh`);
        const r = await apiPost("/api/profile/save", {
          owner_name: document.getElementById(`${prefix}-name`).value.trim(),
          owner_handle: document.getElementById(`${prefix}-handle`).value.trim(),
          brand_tagline: document.getElementById(`${prefix}-tagline`).value.trim(),
          linkedin_url: document.getElementById(`${prefix}-li`).value.trim(),
          github_keyword: ghEl ? ghEl.value.trim() : ""
        });
        showToast(r.message || "تم حفظ الهوية!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.saveSettingsForm = async function(ev) {
      ev.preventDefault();
      try {
        const r = await apiPost("/api/settings/save", {
          ai_provider: document.getElementById("set-provider").value,
          gemini_api_key: document.getElementById("set-gemini-key").value.trim(),
          gemini_model: document.getElementById("set-gemini-model").value.trim(),
          local_base_url: document.getElementById("set-local-url").value.trim(),
          local_api_key: (document.getElementById("set-local-api-key") ? document.getElementById("set-local-api-key").value.trim() : ""),
          local_model: document.getElementById("set-local-model").value.trim(),
          telegram_bot_token: document.getElementById("set-tg-token").value.trim(),
          telegram_chat_id: document.getElementById("set-tg-chat").value.trim(),
          smtp_host: (document.getElementById("set-smtp-host") ? document.getElementById("set-smtp-host").value.trim() : ""),
          smtp_port: (document.getElementById("set-smtp-port") ? document.getElementById("set-smtp-port").value.trim() : ""),
          smtp_user: document.getElementById("set-smtp-user").value.trim(),
          smtp_password: document.getElementById("set-smtp-pass").value.trim(),
          email_to: document.getElementById("set-email-to").value.trim()
        });
        showToast(r.message || "تم الحفظ!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.testNotify = async function(channel) {
      showToast("جاري إرسال رسالة اختبار...");
      try {
        const r = await apiPost("/api/notify/test", { channel });
        showToast(r.message || "تم الإرسال!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.logGrowthPost = async function(ev) {
      ev.preventDefault();
      try {
        await apiPost("/api/growth/log", {
          entry_type: "post",
          platform: document.getElementById("gp-platform").value,
          title: document.getElementById("gp-title").value.trim(),
          views: document.getElementById("gp-views").value,
          likes: document.getElementById("gp-likes").value,
          comments: document.getElementById("gp-comments").value
        });
        showToast("تم تسجيل المنشور في سجل النمو!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.logGrowthSnapshot = async function(ev) {
      ev.preventDefault();
      try {
        await apiPost("/api/growth/log", {
          entry_type: "snapshot",
          platform: document.getElementById("gs-platform").value,
          followers: document.getElementById("gs-followers").value
        });
        showToast("📈 تم تحديث لقطة المتابعين بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.sendToCarouselByPath = function(path) {
      const d = findDraftByPath(path);
      if (!d) return;
      const chunks = getActiveDraftText(d).split(/\n\n+/).filter(Boolean);
      carouselRawText = [d.title, ...chunks].join("\n---\n");
      switchTab("carousel");
    };
    window.sendItemToCarousel = function(id) {
      const it = (DATA.atomic_items || []).find(x => x.id === id);
      if (!it) return;
      const ownerHandle = DATA.accounts_config.owner_handle || "@your_handle";
      carouselRawText = `${it.title}\nملخص عملي — ${ownerHandle}\n---\nالفكرة ببساطة\n${it.summary_md}\n---\nالتفاصيل العملية\n${(it.deep_md || "").slice(0, 420)}`;
      switchTab("carousel");
    };
    window.loadIntoCarousel = function(val) {
      if (!val) return;
      const [kind, idx] = val.split(":");
      let item = null, txt = "";
      if (kind === "d") { item = (DATA.drafts || [])[+idx]; txt = item ? getActiveDraftText(item) : ""; }
      else if (kind === "p") { item = (DATA.playbooks || [])[+idx]; txt = item ? item.body : ""; }
      else if (kind === "f") { item = (DATA.atomic_items || [])[+idx]; txt = item ? (item.summary_md + "\n\n" + (item.deep_md || "")) : ""; }
      if (!item) return;
      carouselTopic = item.title || "";
      carouselContext = txt;
      carouselRawText = [item.title, ...txt.split(/\n\n+/).slice(0, 5)].join("\n---\n");
      render();
    };
    window.generateCarouselAi = async function(ev) {
      ev.preventDefault();
      const tInp = document.getElementById("car-ai-topic");
      if (tInp) carouselTopic = tInp.value.trim();
      if (!carouselTopic && !carouselContext) { showToast("اكتب موضوعاً أو اختر محتوى من القائمة!"); return; }
      carouselGenBusy = true;
      render();
      try {
        const res = await apiPost("/api/carousel/generate", {
          mode: carouselMode,
          topic: carouselTopic,
          context: carouselContext
        });
        if (res.slides_text) carouselRawText = res.slides_text;
        showToast("✨ تم تصميم الشرائح بالذكاء الاصطناعي بنجاح!");
      } catch (e) { showToast("خطأ: " + e.message); }
      finally { carouselGenBusy = false; render(); }
    };
    window.renderCarouselPreview = function() {
      const grid = document.getElementById("carousel-preview-grid");
      if (!grid) return;
      grid.innerHTML = buildCarouselGridHtml();
      const count = carouselRawText.split(/\n---\n/).map(s => s.trim()).filter(Boolean).length;
      const exportBtn = document.getElementById("export-carousel-btn");
      if (exportBtn) exportBtn.textContent = `🖨️ تصدير PDF (${count} شرائح)`;
      const pngBtn = document.getElementById("export-carousel-png-btn");
      if (pngBtn) pngBtn.textContent = `🖼️ تحميل PNGs (${count})`;
    };
    window.exportCarouselPngs = async function() {
      const t = CAROUSEL_THEMES[carouselTheme] || CAROUSEL_THEMES.indigo;
      const slides = carouselRawText.split(/\n---\n/).map(s => s.trim()).filter(Boolean);
      const ownerHandle = DATA.accounts_config.owner_handle || "@your_handle";
      const brandTag = DATA.accounts_config.brand_tagline || "Personal AI Command Center";
      const w = 1080;
      const h = carouselRatio === "4/5" ? 1350 : (carouselRatio === "9/16" ? 1920 : 1080);
      showToast(`⏳ جاري تصدير ${slides.length} صورة PNG عالية الدقة...`);
      for (let i = 0; i < slides.length; i++) {
        const lines = slides[i].split("\n");
        const heading = (lines[0] || "").replace(/^#+\s*/, "");
        const rest = lines.slice(1).join("\n");
        const isCover = slides.length > 1 && i === 0;
        const isLast = slides.length > 1 && i === slides.length - 1;
        const roleTag = isCover ? "COVER" : (isLast ? "CTA / SUMMARY" : `${i + 1} / ${slides.length}`);
        const svgHtml = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><foreignObject width="100%" height="100%"><div xmlns="http://www.w3.org/1999/xhtml" dir="rtl" style="width:${w}px;height:${h}px;background:${t.flatBg};color:${t.text};padding:76px;box-sizing:border-box;display:flex;flex-direction:column;justify-content:space-between;font-family:'Segoe UI',Tahoma,sans-serif;"><div style="display:flex;justify-content:space-between;align-items:center;font-size:28px;opacity:0.9;"><span>${escapeHtml(ownerHandle)}</span><span style="color:${t.accent};font-weight:700;">${roleTag}</span></div><div style="${isCover ? "text-align:center;margin:auto 0;" : ""}"><h1 style="margin:0 0 28px;font-size:${isCover ? 64 : 52}px;color:${t.accent};line-height:1.35;">${escapeHtml(heading)}</h1><div>${formatSlideBodyHtml(rest, t, "lg", true)}</div></div><div style="font-size:24px;opacity:0.78;border-top:2px solid ${t.border};padding-top:20px;display:flex;justify-content:space-between;"><span>${escapeHtml(brandTag)}</span><span>${i + 1} / ${slides.length}</span></div></div></foreignObject></svg>`;
        const blob = new Blob([svgHtml], { type: "image/svg+xml;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        await new Promise((resolve) => {
          const img = new Image();
          img.onload = () => {
            const canvas = document.createElement("canvas");
            canvas.width = w; canvas.height = h;
            const ctx = canvas.getContext("2d");
            ctx.drawImage(img, 0, 0);
            URL.revokeObjectURL(url);
            const a = document.createElement("a");
            a.download = `carousel-slide-${i + 1}.png`;
            a.href = canvas.toDataURL("image/png");
            a.click();
            resolve();
          };
          img.onerror = () => { URL.revokeObjectURL(url); resolve(); };
          img.src = url;
        });
      }
      showToast(`🖼️ تم تحميل ${slides.length} صور PNG بنجاح!`);
    };
    window.exportCarouselPdf = function() {
      const t = CAROUSEL_THEMES[carouselTheme] || CAROUSEL_THEMES.indigo;
      const slides = carouselRawText.split(/\n---\n/).map(s => s.trim()).filter(Boolean);
      const ownerHandle = DATA.accounts_config.owner_handle || "@your_handle";
      const ownerName = DATA.accounts_config.owner_name || ownerHandle;
      const brandTag = DATA.accounts_config.brand_tagline || "Personal AI Command Center";
      const w = 1080;
      const h = carouselRatio === "4/5" ? 1350 : (carouselRatio === "9/16" ? 1920 : 1080);
      const win = window.open("", "_blank");
      if (!win || !win.document) {
        showToast("⚠️ المتصفح حظر النافذة المنبثقة — اسمح بالـ Popups لتصدير PDF.");
        return;
      }
      win.document.write(`<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>LinkedIn Carousel — ${escapeHtml(ownerHandle)}</title><style>@page{size:${w}px ${h}px;margin:0}body{margin:0;font-family:"Segoe UI","Cairo",Tahoma,sans-serif;background:#000}.slide{width:${w}px;height:${h}px;page-break-after:always;background:${t.bg};color:${t.text};padding:76px;box-sizing:border-box;display:flex;flex-direction:column;justify-content:space-between}.hdr{display:flex;justify-content:space-between;font-size:28px;opacity:.85}.ttl{font-size:54px;color:${t.accent};margin:0 0 32px;line-height:1.35}.bdy{font-size:35px;line-height:1.7}.ftr{font-size:26px;opacity:.8;border-top:2px solid ${t.border};padding-top:20px;display:flex;justify-content:space-between}</style></head><body>${slides.map((sl,i)=>{const ls=sl.split("\n");const isCover=slides.length>1&&i===0;return`<div class="slide"><div class="hdr"><span>${escapeHtml(ownerHandle)}</span><strong style="color:${t.accent}">${i+1} / ${slides.length}</strong></div><div style="${isCover?"text-align:center;margin:auto 0;":""}"><h1 class="ttl" style="${isCover?"font-size:66px;":""}">${escapeHtml((ls[0]||"").replace(/^#+\s*/,""))}</h1><div class="bdy">${formatSlideBodyHtml(ls.slice(1).join("\n"),t,"lg",true)}</div></div><div class="ftr"><span>${escapeHtml(ownerName)} • ${escapeHtml(brandTag)}</span><span>LinkedIn Carousel</span></div></div>`}).join("")}<script>setTimeout(()=>window.print(),300)<\/script></body></html>`);
      win.document.close();
    };
    window.insertCarouselSnippet = function(snippet) {
      const ta = document.getElementById("carousel-textarea");
      if (!ta) return;
      const start = ta.selectionStart || ta.value.length;
      ta.value = ta.value.slice(0, start) + snippet + ta.value.slice(ta.selectionEnd || start);
      carouselRawText = ta.value;
      renderCarouselPreview();
    };
    window.saveCurrentCarousel = async function() {
      const firstLine = (carouselRawText.split("\n")[0] || "تصميم Carousel").replace(/^#+\s*/, "").trim();
      const title = prompt("اسم التصميم للحفظ في المكتبة:", carouselTopic || firstLine);
      if (!title) return;
      try {
        const res = await apiPost("/api/carousels/save", {
          title: title.trim(),
          theme: carouselTheme,
          ratio: carouselRatio,
          font_scale: carouselFontScale,
          mode: carouselMode,
          brand_badge: carouselBrandBadge,
          body: carouselRawText
        });
        showToast(res.message || "💾 تم حفظ التصميم!");
      } catch (e) { showToast("خطأ: " + e.message); }
    };
    window.loadSavedCarousel = function(idx) {
      const c = (DATA.carousels || [])[idx];
      if (!c) return;
      carouselTopic = c.title || "";
      carouselTheme = c.theme || "indigo";
      carouselRatio = c.ratio || "1/1";
      carouselFontScale = c.font_scale || "md";
      carouselMode = c.mode || "carousel";
      carouselBrandBadge = c.brand_badge || "";
      carouselRawText = c.body || "";
      render();
      showToast("📂 تم تحميل التصميم!");
    };
    window.deleteSavedCarousel = async function(path) {
      if (!confirm("حذف هذا التصميم من المكتبة؟")) return;
      try {
        const res = await apiPost("/api/carousels/delete", { path });
        showToast(res.message || "🗑️ تم الحذف.");
      } catch (e) { showToast("خطأ: " + e.message); }
    };

    window.purgeSkill = async function(scope, name) {
      if (!confirm(`هل أنت متأكد من الحذف النهائي للمهارة "${name}"؟ لا يمكن التراجع بعد هذه الخطوة.`)) return;
      await window.skillAction(scope, "trashed", name, "purge");
    };

    ["search-input", "platform-filter", "domain-filter", "status-filter", "skill-state-filter"].forEach(id => {
      document.getElementById(id).addEventListener("input", render);
      document.getElementById(id).addEventListener("change", render);
    });

    // Fast Keyboard Triage Shortcuts in Smart Feed (j/k next-prev, s star, e mark read, d promote to draft)
    let _focusedCardIdx = -1;
    document.addEventListener("keydown", (ev) => {
      if (activeTab !== "feed" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      const tag = (ev.target && ev.target.tagName ? ev.target.tagName.toLowerCase() : "");
      if (tag === "input" || tag === "textarea" || tag === "select" || (ev.target && ev.target.isContentEditable)) return;
      const cards = Array.from(document.querySelectorAll("#content article.card"));
      if (!cards.length) return;
      const key = ev.key.toLowerCase();
      if (key === "j" || key === "k") {
        ev.preventDefault();
        _focusedCardIdx = key === "j"
          ? Math.min(cards.length - 1, _focusedCardIdx + 1)
          : Math.max(0, _focusedCardIdx <= 0 ? 0 : _focusedCardIdx - 1);
        cards.forEach((c, i) => c.style.outline = i === _focusedCardIdx ? "2px solid var(--accent)" : "");
        cards[_focusedCardIdx].scrollIntoView({ behavior: "smooth", block: "center" });
      } else if (_focusedCardIdx >= 0 && _focusedCardIdx < cards.length && IS_LIVE) {
        const card = cards[_focusedCardIdx];
        if (key === "s") {
          const btn = card.querySelector("button[onclick*=\"'starred'\"]");
          if (btn) btn.click();
        } else if (key === "e") {
          const btn = card.querySelector("button[onclick*=\"'read'\"]");
          if (btn) btn.click();
        } else if (key === "d") {
          const btn = card.querySelector("button[onclick*=\"'draft'\"]");
          if (btn) btn.click();
        }
      }
    });

    if (localStorage.getItem("manager_theme") === "light") document.body.classList.add("light");
    document.getElementById("theme-toggle").addEventListener("click", () => {
      document.body.classList.toggle("light");
      localStorage.setItem("manager_theme", document.body.classList.contains("light") ? "light" : "dark");
    });

    const pill = document.getElementById("mode-pill");
    const refreshBtn = document.getElementById("refresh-btn");
    if (IS_LIVE) {
      pill.textContent = "🟢 الوضع التفاعلي متصل (Live)";
      pill.classList.add("live");
      refreshBtn.style.display = "inline-flex";
      refreshBtn.addEventListener("click", refreshData);
    } else {
      pill.textContent = "📄 قراءة فقط — افتح Start-Manager.bat";
    }

    renderSidebar();
    render();

    if (IS_LIVE && location.hash && location.hash.startsWith("#cc_import=")) {
      (async () => {
        try {
          const rawJson = decodeURIComponent(location.hash.slice("#cc_import=".length));
          history.replaceState(null, "", location.pathname);
          const payload = JSON.parse(rawJson);
          const platName = payload.platform === "linkedin" ? "LinkedIn" : "X";
          const itemCount = Array.isArray(payload.items) ? payload.items.length : 0;
          if (!confirm(`هل تريد استيراد المحتوى من ${platName}${itemCount ? ` (${itemCount} عناصر)` : ""} إلى الموجز؟`)) {
            showToast("تم إلغاء الاستيراد.");
            return;
          }
          switchTab("feed");
          showToast("⏳ جاري استيراد منشورات " + platName + " وتوليد البطاقات والمسودات...");
          const res = await apiPost("/api/import/social", payload);
          showToast(res.message || "تم الاستيراد بنجاح!");
        } catch (e) {
          showToast("خطأ في استيراد Clipper: " + e.message);
        }
      })();
    }
  </script>
</body>
</html>
"""


def render_dashboard_html(data: dict[str, Any] | None = None) -> str:
    if data is None:
        data = collect_data()
    json_payload = (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return HTML_TEMPLATE.replace("__DASHBOARD_DATA__", json_payload)


def main() -> None:
    ensure_initialized()
    data = collect_data()
    out_html = _path_for(DASHBOARD_HTML, _DEFAULT_DASHBOARD_HTML, "dashboard/index.html")
    react_assets = out_html.parent / "assets"
    if react_assets.is_dir() and out_html.exists() and "--force-legacy" not in sys.argv:
        print(f"React v7 bundle detected at {out_html} — preserving React UI (skipping legacy HTML overwrite).")
        print(f"Stats: {data['stats']}")
        return
    atomic_write_text(out_html, render_dashboard_html(data))
    print(f"Command Center v5 rebuilt successfully: {out_html}")
    print(f"Stats: {data['stats']}")


if __name__ == "__main__":
    main()
