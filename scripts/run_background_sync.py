#!/usr/bin/env python3
"""
Unified headless background sync runner for Windows Task Scheduler.
Runs:
  1. agents/intel_graph.py --notify (PubMed/EuropePMC, arXiv, GitHub, HN, RSS)
  2. scripts/imap_sync.py (only if Gmail smtp_user + smtp_password are configured)
  3. scripts/search_index.py (rebuilds SQLite FTS5 + BM25 index; excludes inbox/)
  4. evals/run_evals.py (deterministic quality & safety check)
  5. scripts/build_dashboard.py (rebuilds dashboard/index.html)

Zero extra dependencies (Python stdlib orchestration).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from ai_and_notify import load_settings  # noqa: E402


def _run_py(script_rel: str, args: list[str] | None = None, timeout: int = 240) -> dict[str, Any]:
    target = ROOT / script_rel
    cmd = [sys.executable, str(target), *(args or [])]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
        )
        return {
            "script": script_rel,
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-500:],
            "stderr_tail": (proc.stderr or "")[-500:],
        }
    except Exception as exc:
        return {"script": script_rel, "ok": False, "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    results: dict[str, Any] = {"ok": True, "steps": {}}

    # 1. External Academic & Tech Intelligence Pipeline
    step1 = _run_py("agents/intel_graph.py", ["--notify"], timeout=300)
    results["steps"]["intel_graph"] = step1
    if not step1["ok"]:
        results["ok"] = False

    # 2. Gmail IMAP Sync (only when configured)
    cfg = load_settings()
    if str(cfg.get("smtp_user") or "").strip() and str(cfg.get("smtp_password") or "").strip():
        try:
            import imap_sync
            results["steps"]["imap_sync"] = imap_sync.sync_imap_inbox(limit=12)
        except Exception as exc:
            results["steps"]["imap_sync"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    else:
        results["steps"]["imap_sync"] = {"ok": True, "skipped": True, "reason": "imap_not_configured"}

    # 3. Rebuild SQLite FTS5 Search Index
    results["steps"]["search_index"] = _run_py("scripts/search_index.py", timeout=60)

    # 3b. Incremental Gemini Semantic Embeddings (small batch of 20; skips gracefully if unconfigured)
    try:
        import build_dashboard
        import semantic_index
        stats = semantic_index.get_cache_stats(root=ROOT)
        if stats.get("gemini_key_configured"):
            cur_data = build_dashboard.collect_data()
            results["steps"]["semantic_index"] = semantic_index.index_documents(cur_data, max_new=20, root=ROOT)
        else:
            results["steps"]["semantic_index"] = {"ok": True, "skipped": True, "reason": "gemini_key_not_configured"}
    except Exception as exc:
        results["steps"]["semantic_index"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # 4. Deterministic Quality Evals
    results["steps"]["evals"] = _run_py("evals/run_evals.py", timeout=60)

    # 5. Rebuild Dashboard SPA
    step5 = _run_py("scripts/build_dashboard.py", timeout=60)
    results["steps"]["build_dashboard"] = step5
    if not step5["ok"]:
        results["ok"] = False

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
