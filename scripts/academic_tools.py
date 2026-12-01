#!/usr/bin/env python3
r"""
Academic research tools and Atomic Feed Card extractor for Command Center v5.
- Extracts individual atomic cards from Markdown digests (### headings + :::deep).
- Resolves PubMed PMIDs, arXiv IDs, and DOIs into exact APA 7th & BibTeX citations.
- Resolves and downloads Open-Access PDFs directly into d:\manager\papers\.
Zero external dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = ROOT / "papers"
UA = "PersonalAICommandCenter/5.0 (Academic Research Assistant)"


def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def detect_research_ids(text: str) -> dict[str, str]:
    """Detect PubMed PMID, arXiv ID, or DOI from card text/URLs."""
    ids: dict[str, str] = {}
    m_pmid = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)|PMID:\s*(\d+)", text, re.IGNORECASE)
    if m_pmid:
        ids["pmid"] = m_pmid.group(1) or m_pmid.group(2)

    m_arxiv = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)|arXiv:(\d{4}\.\d{4,5}(?:v\d+)?)", text, re.IGNORECASE)
    if m_arxiv:
        ids["arxiv"] = m_arxiv.group(1) or m_arxiv.group(2)

    m_doi = re.search(r"(?:doi\.org/|DOI:\s*`?)(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", text, re.IGNORECASE)
    if m_doi:
        ids["doi"] = m_doi.group(1).rstrip(".,`)\"")
    return ids


def extract_atomic_items(digests: list[dict[str, Any]], items_state: dict[str, Any]) -> list[dict[str, Any]]:
    """Split monolithic digest markdown files into independent Atomic Feed Cards."""
    cards: list[dict[str, Any]] = []
    for dig in digests:
        body = dig.get("body", "")
        # Split on ### headings
        parts = re.split(r"(?m)^###\s+", body)
        if len(parts) <= 1:
            continue
        for raw_sec in parts[1:]:
            lines = raw_sec.splitlines()
            heading = lines[0].strip()
            sec_body = "\n".join(lines[1:]).strip()
            if not heading or not sec_body:
                continue

            # Clean leading numbering like "1. "
            clean_title = re.sub(r"^\d+\.\s+", "", heading).strip()
            urls = re.findall(r"https?://[^\s)\]>\"']+", sec_body)
            primary_url = urls[0] if urls else ""

            # Stable ID based on digest path + clean title
            raw_key = f"{dig.get('date','')}|{dig.get('platform','x')}|{clean_title}"
            item_id = hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:12]
            st = items_state.get(item_id, {})

            # Split visible summary vs :::deep block
            deep_match = re.search(r":::deep[^\n]*\n([\s\S]*?)\n:::", sec_body)
            deep_md = deep_match.group(1).strip() if deep_match else ""
            summary_md = re.sub(r":::deep[^\n]*\n[\s\S]*?\n:::", "", sec_body).strip()
            summary_md = re.sub(r"\n---\s*$", "", summary_md).strip()

            res_ids = detect_research_ids(heading + "\n" + sec_body)
            cards.append(
                {
                    "id": item_id,
                    "title": clean_title,
                    "date": dig.get("date", ""),
                    "platform": dig.get("platform", "x"),
                    "domain": dig.get("domain", "") or (dig.get("domains") or ["ai-agents"])[0],
                    "domains": dig.get("domains", []),
                    "digest_title": dig.get("title", ""),
                    "digest_path": dig.get("path", ""),
                    "url": primary_url,
                    "all_urls": urls[:4],
                    "summary_md": summary_md,
                    "deep_md": deep_md,
                    "research_ids": res_ids,
                    "is_research": bool(res_ids) or dig.get("platform") == "research",
                    "starred": bool(st.get("starred", False)),
                    "read": bool(st.get("read", False)),
                }
            )
    return cards


def _format_apa_authors(authors: list[str]) -> str:
    if not authors:
        return "Unknown Author"
    if len(authors) == 1:
        return authors[0]
    if len(authors) <= 20:
        return ", ".join(authors[:-1]) + ", & " + authors[-1]
    return ", ".join(authors[:19]) + ", ... " + authors[-1]


def _make_bibtex(key: str, title: str, authors: list[str], year: str, journal: str, doi: str, url: str) -> str:
    safe_key = re.sub(r"[^a-zA-Z0-9_]", "", key) or f"ref{year}"
    auth_str = " and ".join(authors) if authors else "Unknown"
    lines = [f"@article{{{safe_key},"]
    lines.append(f"  author = {{{auth_str}}},")
    lines.append(f"  title = {{{title}}},")
    lines.append(f"  journal = {{{journal or 'Preprint'}}},")
    lines.append(f"  year = {{{year or '2026'}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if url:
        lines.append(f"  url = {{{url}}}")
    lines.append("}")
    return "\n".join(lines)


def resolve_citation(query_or_url: str) -> dict[str, Any]:
    """Resolve a PMID, arXiv ID, or DOI into APA 7th, BibTeX, and Open-Access PDF URL."""
    q = query_or_url.strip()
    ids = detect_research_ids(q)
    if not ids:
        if re.match(r"^\d{6,9}$", q):
            ids["pmid"] = q
        elif re.match(r"^\d{4}\.\d{4,5}(?:v\d+)?$", q):
            ids["arxiv"] = q
        elif q.startswith("10."):
            ids["doi"] = q

    if "arxiv" in ids:
        aid = ids["arxiv"]
        xml_text = _get_text(f"http://export.arxiv.org/api/query?id_list={urllib.parse.quote(aid)}")
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(xml_text)
        entry = root.find("atom:entry", ns)
        if entry is None:
            raise ValueError(f"arXiv paper not found: {aid}")
        title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
        year = (entry.findtext("atom:published", default="", namespaces=ns) or "2026")[:4]
        raw_authors = [(a.findtext("atom:name", default="", namespaces=ns) or "").strip() for a in entry.findall("atom:author", ns)]
        apa_authors = []
        for a in raw_authors:
            parts = a.split()
            if len(parts) >= 2:
                initials = " ".join(f"{p[0]}." for p in parts[:-1] if p)
                apa_authors.append(f"{parts[-1]}, {initials}")
            else:
                apa_authors.append(a)
        abs_url = f"https://arxiv.org/abs/{aid}"
        pdf_url = f"https://arxiv.org/pdf/{aid}.pdf"
        apa = f"{_format_apa_authors(apa_authors)} ({year}). {title}. arXiv preprint arXiv:{aid}. {abs_url}"
        first_last = (raw_authors[0].split()[-1] if raw_authors else "arxiv") + year
        bib = _make_bibtex(first_last, title, raw_authors, year, f"arXiv preprint arXiv:{aid}", "", abs_url)
        return {"title": title, "year": year, "apa7": apa, "bibtex": bib, "pdf_url": pdf_url, "source_url": abs_url}

    if "pmid" in ids:
        pmid = ids["pmid"]
        data = _get_json(f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID:{pmid}&resultType=core&format=json")
        res_list = data.get("resultList", {}).get("result", [])
        if not res_list:
            raise ValueError(f"PubMed article not found: {pmid}")
        item = res_list[0]
        title = str(item.get("title", "")).strip().rstrip(".")
        year = str(item.get("pubYear", "2026"))
        journal = str(item.get("journalTitle", "") or "Preprint")
        doi = str(item.get("doi", ""))
        pmcid = str(item.get("pmcid", ""))
        author_list = item.get("authorList", {}).get("author", [])
        apa_authors = []
        raw_authors = []
        for a in author_list:
            ln = a.get("lastName", "")
            ini = a.get("initials", "")
            if ln:
                ini_fmt = " ".join(f"{c}." for c in ini)
                apa_authors.append(f"{ln}, {ini_fmt}".strip())
                raw_authors.append(f"{ln}, {ini}")
        doi_str = f" https://doi.org/{doi}" if doi else f" https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        apa = f"{_format_apa_authors(apa_authors)} ({year}). {title}. *{journal}*.{doi_str}"
        pdf_url = ""
        for ft in item.get("fullTextUrlList", {}).get("fullTextUrl", []):
            if str(ft.get("documentStyle", "")).lower() == "pdf":
                pdf_url = ft.get("url", "")
                break
        if not pdf_url and pmcid:
            pdf_url = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"
        first_last = (author_list[0].get("lastName", "pubmed") if author_list else "pubmed") + year
        bib = _make_bibtex(first_last, title, raw_authors, year, journal, doi, f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/")
        return {"title": title, "year": year, "apa7": apa, "bibtex": bib, "pdf_url": pdf_url, "source_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"}

    if "doi" in ids:
        doi = ids["doi"]
        data = _get_json(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}")
        msg = data.get("message", {})
        title = (msg.get("title") or ["Untitled"])[0].strip().rstrip(".")
        year_parts = (msg.get("published", {}).get("date-parts") or msg.get("created", {}).get("date-parts") or [[2026]])[0]
        year = str(year_parts[0])
        journal = (msg.get("container-title") or ["Journal"])[0]
        apa_authors = []
        raw_authors = []
        for a in msg.get("author", []):
            ln = a.get("family", "")
            gn = a.get("given", "")
            if ln:
                ini = " ".join(f"{p[0]}." for p in gn.split() if p)
                apa_authors.append(f"{ln}, {ini}".strip())
                raw_authors.append(f"{ln}, {gn}".strip())
        apa = f"{_format_apa_authors(apa_authors)} ({year}). {title}. *{journal}*. https://doi.org/{doi}"
        first_last = (msg.get("author", [{}])[0].get("family", "ref") if msg.get("author") else "ref") + year
        bib = _make_bibtex(first_last, title, raw_authors, year, journal, doi, f"https://doi.org/{doi}")
        return {"title": title, "year": year, "apa7": apa, "bibtex": bib, "pdf_url": "", "source_url": f"https://doi.org/{doi}"}

    raise ValueError("الرجاء إدخال رابط أو معرّف صالح (PubMed PMID أو arXiv ID أو DOI).")


def download_paper_pdf(pdf_url: str, title_hint: str = "paper") -> dict[str, Any]:
    r"""Download an Open-Access PDF into d:\manager\papers\ safely."""
    if not pdf_url or not pdf_url.startswith(("http://", "https://")):
        raise ValueError("لا يوجد رابط PDF مفتوح الوصول متاح لهذه الورقة.")
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", title_hint.strip())[:60].strip("_") or "paper"
    target = PAPERS_DIR / f"{slug}.pdf"
    req = urllib.request.Request(pdf_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=35) as resp:
        content = resp.read()
    if len(content) < 1000 or not content[:5].startswith(b"%PDF"):
        raise ValueError("الرابط لم يُرجع ملف PDF مفتوح مباشر (قد يتطلب اشتراكاً مؤسسياً).")
    target.write_bytes(content)
    return {"path": str(target), "filename": target.name, "size_kb": round(len(content) / 1024, 1)}
