#!/usr/bin/env python3
"""
Lightweight Local Semantic Index powered by Gemini Embeddings (`gemini-embedding-001`).

- Zero external dependencies (Python stdlib `urllib.request` + `math`).
- Caches embedding vectors locally in `state/embeddings_cache.json` (gitignored).
- Gracefully falls back to lexical token overlap when offline or when no Gemini API key is set.
- Never prints or logs API keys.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CACHE_PATH = ROOT / "state" / "embeddings_cache.json"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
EMBED_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent?key={key}"


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
            fh.flush()
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _get_gemini_key(root: Path | None = None) -> str:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    settings_path = (root or ROOT) / "state" / "settings.json"
    if settings_path.exists():
        try:
            st = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(st, dict):
                return str(st.get("gemini_api_key") or "").strip()
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass
    return ""


def load_cache(root: Path | None = None) -> dict[str, Any]:
    path = (root or ROOT) / "state" / "embeddings_cache.json"
    if not path.exists():
        return {"model": DEFAULT_EMBED_MODEL, "updated_at": "", "vectors": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("vectors"), dict):
            return data
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    return {"model": DEFAULT_EMBED_MODEL, "updated_at": "", "vectors": {}}


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [round(v / norm, 6) for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def embed_text(text: str, api_key: str, model: str = DEFAULT_EMBED_MODEL, timeout: int = 18) -> list[float]:
    if not api_key:
        raise ValueError("Gemini API key is not configured.")
    snippet = str(text or "").strip()[:3000]
    if not snippet:
        raise ValueError("Empty text for embedding.")
    url = EMBED_URL_TEMPLATE.format(
        model=urllib.parse.quote(model, safe="-_."),
        key=urllib.parse.quote(api_key, safe=""),
    )
    payload = {
        "model": f"models/{model}",
        "content": {"parts": [{"text": snippet}]},
        "outputDimensionality": 256,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Gemini embedding HTTP {exc.code}") from exc
    except Exception as exc:
        raise RuntimeError(f"Gemini embedding failed: {exc}") from exc

    values = ((raw.get("embedding") or {}).get("values")) or []
    if not isinstance(values, list) or not values:
        raise RuntimeError("Empty embedding vector returned.")
    return _normalize([float(x) for x in values])


def collect_semantic_docs(data: dict[str, Any]) -> list[dict[str, str]]:
    docs: list[dict[str, str]] = []
    for dos in (data.get("dossiers") or [])[:120]:
        text = f"{dos.get('title', '')}\n{dos.get('pillar_label', '')}\n{dos.get('summary', '')}\n{' '.join(dos.get('terms') or [])}"
        docs.append({
            "id": f"dossier:{dos.get('id')}",
            "kind": "dossier",
            "title": str(dos.get("title") or ""),
            "subtitle": f"{dos.get('pillar_icon', '')} {dos.get('pillar_short', '')} • {dos.get('card_count', 1)} مصادر",
            "date": str(dos.get("latest_date") or ""),
            "snippet": str(dos.get("summary") or "")[:200],
            "text": text,
        })
    for kn in (data.get("knowledge") or [])[:60]:
        text = f"{kn.get('title', '')}\n{str(kn.get('body') or '')[:1200]}"
        docs.append({
            "id": f"knowledge:{kn.get('path') or kn.get('id')}",
            "kind": "knowledge",
            "title": str(kn.get("title") or ""),
            "subtitle": "قاعدة المعرفة",
            "date": str(kn.get("date") or ""),
            "snippet": str(kn.get("body") or "")[:200],
            "text": text,
        })
    return docs


def index_documents(data: dict[str, Any], max_new: int = 25, root: Path | None = None) -> dict[str, Any]:
    base = root or ROOT
    api_key = _get_gemini_key(base)
    if not api_key:
        return {
            "ok": False,
            "error": "مفتاح Gemini API غير مضبوط في state/settings.json.",
            "stats": get_cache_stats(base),
        }
    cache = load_cache(base)
    vectors = cache.setdefault("vectors", {})
    docs = collect_semantic_docs(data)

    added = 0
    skipped = 0
    errors = 0
    for doc in docs:
        h = _text_hash(doc["text"])
        existing = vectors.get(doc["id"])
        if isinstance(existing, dict) and existing.get("hash") == h and existing.get("vec"):
            skipped += 1
            continue
        if added >= max_new:
            break
        try:
            vec = embed_text(doc["text"], api_key=api_key, model=cache.get("model") or DEFAULT_EMBED_MODEL)
            vectors[doc["id"]] = {"hash": h, "vec": vec, "kind": doc["kind"], "title": doc["title"]}
            added += 1
        except Exception:
            errors += 1
            if errors >= 3 and added == 0:
                break

    cache["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    _atomic_write_json(base / "state" / "embeddings_cache.json", cache)
    return {
        "ok": True,
        "added": added,
        "skipped": skipped,
        "errors": errors,
        "stats": get_cache_stats(base),
    }


def _lexical_score(query: str, text: str) -> float:
    qt = {t for t in re.split(r"\W+", query.lower()) if len(t) >= 2}
    if not qt:
        return 0.0
    tt = {t for t in re.split(r"\W+", text.lower()) if len(t) >= 2}
    if not tt:
        return 0.0
    overlap = len(qt & tt)
    return round(overlap / max(len(qt), 1), 4)


def semantic_search(query: str, data: dict[str, Any], top_k: int = 12, root: Path | None = None) -> dict[str, Any]:
    base = root or ROOT
    q = str(query or "").strip()
    if not q:
        return {"ok": True, "mode": "empty", "results": []}

    docs = collect_semantic_docs(data)
    cache = load_cache(base)
    vectors = cache.get("vectors") or {}
    api_key = _get_gemini_key(base)

    q_vec: list[float] | None = None
    mode = "lexical_fallback"
    if api_key and vectors:
        try:
            q_vec = embed_text(q, api_key=api_key, model=cache.get("model") or DEFAULT_EMBED_MODEL)
            mode = "gemini"
        except Exception:
            q_vec = None
            mode = "lexical_fallback"

    scored: list[dict[str, Any]] = []
    for doc in docs:
        score = 0.0
        if q_vec is not None:
            entry = vectors.get(doc["id"])
            if isinstance(entry, dict) and entry.get("vec"):
                score = _cosine(q_vec, entry["vec"])
        else:
            score = _lexical_score(q, doc["text"])
        if score > (0.25 if mode == "gemini" else 0.0):
            scored.append({
                "id": doc["id"],
                "kind": doc["kind"],
                "title": doc["title"],
                "subtitle": doc["subtitle"],
                "date": doc["date"],
                "snippet": doc["snippet"],
                "score": round(score, 3),
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return {
        "ok": True,
        "mode": mode,
        "query": q,
        "count": len(scored[:top_k]),
        "results": scored[:top_k],
    }


def get_cache_stats(root: Path | None = None) -> dict[str, Any]:
    base = root or ROOT
    cache = load_cache(base)
    vectors = cache.get("vectors") or {}
    return {
        "model": cache.get("model") or DEFAULT_EMBED_MODEL,
        "updated_at": cache.get("updated_at") or "",
        "cached_vectors": len(vectors),
        "gemini_key_configured": bool(_get_gemini_key(base)),
    }


if __name__ == "__main__":
    print("semantic_index module OK")
