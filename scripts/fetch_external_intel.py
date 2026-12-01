#!/usr/bin/env python3
r"""
Fetches fresh, high-signal intelligence from 4 external channels:
1. PubMed / medRxiv / EuropePMC (Biomedical, Clinical AI, Nursing, FHIR/SNOMED)
2. arXiv (AI Agents, GraphRAG, Medical LLMs)
3. GitHub API (Open-source MCP servers, AI Agents, FHIR/Clinical AI repos)
4. Hacker News Algolia API & Engineering RSS feeds (Simon Willison, etc.)

Automatically skips URLs already recorded in state/seen_urls.json and writes
structured results to state/latest_external_intel.json.
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "config" / "sources.json"
SEEN_URLS_PATH = ROOT / "state" / "seen_urls.json"
OUTPUT_PATH = ROOT / "state" / "latest_external_intel.json"

UA = "PersonalAICommandCenter/5.0 (Multi-Source Research Aggregator)"


def http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def load_seen_urls() -> set[str]:
    if not SEEN_URLS_PATH.exists():
        return set()
    try:
        data = json.loads(SEEN_URLS_PATH.read_text(encoding="utf-8"))
        return {str(u).strip() for u in data.get("urls", [])}
    except Exception:
        return set()


def fetch_europepmc(queries: list[dict[str, str]], seen: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    local_seen: set[str] = set()
    for q in queries:
        encoded = urllib.parse.quote(q["query"])
        url = (
            f"https://www.ebi.ac.uk/europepmc/webservices/rest/search"
            f"?query={encoded}&resultType=core&pageSize=8&sort=P_PDATE_D%20desc&format=json"
        )
        try:
            data = http_get_json(url)
            for item in data.get("resultList", {}).get("result", []):
                pmid = item.get("pmid", "")
                doi = item.get("doi", "")
                source_db = item.get("source", "MED")
                item_id = item.get("id", "")
                link = (
                    f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                    if pmid
                    else (f"https://doi.org/{doi}" if doi else f"https://europepmc.org/article/{source_db}/{item_id}")
                )
                if link in seen or link in local_seen:
                    continue
                abstract = str(item.get("abstractText", "")).strip()
                if not abstract:
                    continue
                local_seen.add(link)
                results.append(
                    {
                        "channel": "pubmed_europepmc",
                        "domain": q["domain"],
                        "category_label": q["label"],
                        "title": item.get("title", "").strip(),
                        "authors": item.get("authorString", ""),
                        "journal": item.get("journalTitle", "") or item.get("bookOrReportDetails", {}).get("publisher", "Preprint"),
                        "pub_year": item.get("pubYear", ""),
                        "pub_date": item.get("firstPublicationDate", ""),
                        "cited_by": item.get("citedByCount", 0),
                        "is_open_access": item.get("isOpenAccess", "N") == "Y",
                        "url": link,
                        "doi": doi,
                        "abstract": abstract[:2200],
                    }
                )
        except Exception as exc:
            print(f"[WARN] EuropePMC query failed ({q['label']}): {exc}")
    return results


def fetch_arxiv(queries: list[dict[str, str]], seen: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    local_seen: set[str] = set()
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for q in queries:
        encoded = urllib.parse.quote(q["query"])
        url = f"http://export.arxiv.org/api/query?search_query={encoded}&sortBy=submittedDate&sortOrder=descending&max_results=6"
        try:
            xml_text = http_get_text(url)
            root = ET.fromstring(xml_text)
            for entry in root.findall("atom:entry", ns):
                link = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
                if not link or link in seen or link in local_seen:
                    continue
                local_seen.add(link)
                title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
                summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split())
                published = (entry.findtext("atom:published", default="", namespaces=ns) or "")[:10]
                authors = [
                    (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
                    for a in entry.findall("atom:author", ns)
                ][:5]
                cats = [c.attrib.get("term", "") for c in entry.findall("atom:category", ns)]
                results.append(
                    {
                        "channel": "arxiv",
                        "domain": q["domain"],
                        "category_label": q["label"],
                        "title": title,
                        "authors": ", ".join(authors),
                        "published": published,
                        "categories": cats[:4],
                        "url": link,
                        "abstract": summary[:2200],
                    }
                )
        except Exception as exc:
            print(f"[WARN] arXiv query failed ({q['label']}): {exc}")
    return results


def fetch_github(queries: list[dict[str, str]], seen: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    local_seen: set[str] = set()
    for q in queries:
        encoded = urllib.parse.quote(q["query"])
        url = f"https://api.github.com/search/repositories?q={encoded}&sort=updated&order=desc&per_page=6"
        try:
            data = http_get_json(url)
            for repo in data.get("items", []):
                html_url = repo.get("html_url", "")
                if not html_url or html_url in seen or html_url in local_seen:
                    continue
                local_seen.add(html_url)
                results.append(
                    {
                        "channel": "github",
                        "domain": q["domain"],
                        "category_label": q["label"],
                        "full_name": repo.get("full_name", ""),
                        "description": repo.get("description", "") or "",
                        "stars": repo.get("stargazers_count", 0),
                        "forks": repo.get("forks_count", 0),
                        "language": repo.get("language", "") or "Multi",
                        "topics": (repo.get("topics") or [])[:6],
                        "updated_at": (repo.get("pushed_at") or "")[:10],
                        "license": (repo.get("license") or {}).get("spdx_id", ""),
                        "url": html_url,
                    }
                )
        except Exception as exc:
            print(f"[WARN] GitHub query failed ({q['label']}): {exc}")
    return results


def fetch_hn(queries: list[dict[str, str]], seen: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    local_seen: set[str] = set()
    for q in queries:
        encoded = urllib.parse.quote(q["query"])
        url = f"https://hn.algolia.com/api/v1/search_by_date?query={encoded}&tags=story&numericFilters=points>25&hitsPerPage=6"
        try:
            data = http_get_json(url)
            for hit in data.get("hits", []):
                story_url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
                if story_url in seen or story_url in local_seen:
                    continue
                local_seen.add(story_url)
                results.append(
                    {
                        "channel": "hackernews",
                        "domain": q["domain"],
                        "title": hit.get("title", ""),
                        "points": hit.get("points", 0),
                        "num_comments": hit.get("num_comments", 0),
                        "created_at": (hit.get("created_at") or "")[:10],
                        "url": story_url,
                        "hn_discussion": f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
                    }
                )
        except Exception as exc:
            print(f"[WARN] Hacker News query failed ({q['query']}): {exc}")
    return results


def fetch_rss(feeds: list[dict[str, str]], seen: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for f in feeds:
        try:
            xml_text = http_get_text(f["url"])
            root = ET.fromstring(xml_text)
            for entry in root.findall("atom:entry", ns)[:6]:
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                if not link or link in seen:
                    continue
                title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                summary = (entry.findtext("atom:summary", default="", namespaces=ns) or entry.findtext("atom:content", default="", namespaces=ns) or "").strip()
                published = (entry.findtext("atom:published", default="", namespaces=ns) or entry.findtext("atom:updated", default="", namespaces=ns) or "")[:10]
                results.append(
                    {
                        "channel": "engineering_blog",
                        "blog_name": f["name"],
                        "domain": f["domain"],
                        "title": title,
                        "published": published,
                        "url": link,
                        "summary_snippet": summary[:1200],
                    }
                )
        except Exception as exc:
            print(f"[WARN] RSS feed failed ({f['name']}): {exc}")
    return results


def main() -> None:
    cfg = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    seen = load_seen_urls()

    epmc = fetch_europepmc(cfg.get("europepmc_queries", []), seen)
    arxiv = fetch_arxiv(cfg.get("arxiv_queries", []), seen)
    gh = fetch_github(cfg.get("github_queries", []), seen)
    hn = fetch_hn(cfg.get("hn_queries", []), seen)
    blogs = fetch_rss(cfg.get("rss_feeds", []), seen)

    payload = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "counts": {
            "pubmed_europepmc": len(epmc),
            "arxiv": len(arxiv),
            "github": len(gh),
            "hackernews": len(hn),
            "engineering_blogs": len(blogs),
            "total": len(epmc) + len(arxiv) + len(gh) + len(hn) + len(blogs),
        },
        "pubmed_europepmc": epmc,
        "arxiv": arxiv,
        "github": gh,
        "hackernews": hn,
        "engineering_blogs": blogs,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("External intelligence fetched successfully:", payload["counts"])


if __name__ == "__main__":
    main()
