#!/usr/bin/env python3
"""
PlantLab Daily Literature Digest Fetcher.

Queries free, open academic metadata APIs (Europe PMC, OpenAlex, PubMed E-utilities,
bioRxiv, plus optional Unpaywall OA lookup) for plant molecular biology papers covering
Arabidopsis, rice, tomato, and tobacco.

Copyright & Privacy:
- Fetches only public metadata, abstracts, and open-access/preprint links.
- Never bypasses publisher paywalls or downloads copyrighted non-OA PDFs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

logger = logging.getLogger("plantlab.digest")

SPECIES_PATTERNS: dict[str, re.Pattern[str]] = {
    "arabidopsis": re.compile(r"\b(arabidopsis(?:\s+thaliana)?|a\.\s*thaliana)\b", re.I),
    "rice": re.compile(r"\b(rice|oryza\s+sativa|o\.\s*sativa)\b", re.I),
    "tomato": re.compile(r"\b(tomato|solanum\s+lycopersicum|s\.\s*lycopersicum)\b", re.I),
    "tobacco": re.compile(
        r"\b(tobacco|nicotiana\s+tabacum|nicotiana\s+benthamiana|n\.\s*benthamiana|n\.\s*tabacum)\b",
        re.I,
    ),
}

METHOD_PATTERNS: dict[str, re.Pattern[str]] = {
    "CRISPR": re.compile(r"\b(crispr|cas9|cas12a|base\s+edit|prime\s+edit)\b", re.I),
    "RNA-seq": re.compile(r"\b(rna-?seq|transcriptom(?:e|ics))\b", re.I),
    "scRNA-seq": re.compile(r"\b(scrna-?seq|single-?cell\s+rna|snrna-?seq)\b", re.I),
    "ChIP-seq": re.compile(r"\b(chip-?seq|cut&tag|cut&run)\b", re.I),
    "DAP-seq": re.compile(r"\bdap-?seq\b", re.I),
    "ATAC-seq": re.compile(r"\batac-?seq\b", re.I),
    "Co-IP": re.compile(r"\b(co-?ip|co-?immunoprecipitation)\b", re.I),
    "Y2H": re.compile(r"\b(y2h|yeast\s+two-?hybrid)\b", re.I),
    "BiFC": re.compile(r"\b(bifc|bimolecular\s+fluorescence)\b", re.I),
    "Proteomics": re.compile(r"\b(proteom(?:e|ics)|lc-?ms/ms|mass\s+spectrometry)\b", re.I),
    "GWAS": re.compile(r"\b(gwas|genome-?wide\s+association)\b", re.I),
    "Agrobacterium": re.compile(r"\b(agrobacterium|floral\s+dip|agroinfiltration)\b", re.I),
}

GENE_ID_REGEXES: list[re.Pattern[str]] = [
    re.compile(r"\bAT[1-5MC]G\d{5}(?:\.\d+)?\b", re.I),
    re.compile(r"\bLOC_Os\d{2}g\d{5}(?:\.\d+)?\b"),
    re.compile(r"\bOs\d{2}g\d{7}\b"),
    re.compile(r"\bSolyc\d{2}g\d{6}(?:\.\d+)?\b"),
    re.compile(r"\bNiben101Scf\d+g\d+\b"),
    re.compile(r"\bNitab4\.5_\d+g\d+\b"),
]

PLANT_QUERY_TERMS = (
    '("Arabidopsis thaliana" OR "Oryza sativa" OR "Solanum lycopersicum" '
    'OR "Nicotiana benthamiana" OR "Nicotiana tabacum")'
)

USER_AGENT = "PlantLabDigest/1.0 (+https://github.com/umean1952-sketch/plantlab)"

HttpGetFn = Callable[[str, dict[str, Any] | None], Any]


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = doi.strip()
    cleaned = re.sub(r"^https?://(dx\.)?doi\.org/", "", cleaned, flags=re.I)
    cleaned = cleaned.strip().lower()
    return cleaned or None


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def extract_species(text: str) -> list[str]:
    found = [sp for sp, pat in SPECIES_PATTERNS.items() if pat.search(text)]
    return sorted(found)


def extract_methods(text: str) -> list[str]:
    found = [method for method, pat in METHOD_PATTERNS.items() if pat.search(text)]
    return sorted(found)


def extract_gene_ids(text: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for regex in GENE_ID_REGEXES:
        for match in regex.findall(text):
            val = match.upper() if match.lower().startswith("at") else match
            if val not in seen:
                seen.add(val)
                ordered.append(val)
    return ordered


def classify_access_state(
    is_oa: bool, oa_url: str | None, preprint_url: str | None
) -> str:
    if is_oa and oa_url:
        return "oa_direct"
    if preprint_url:
        return "preprint_direct"
    return "institutional_only"


def make_paper_id(doi: str | None, title: str, fallback_key: str = "") -> str:
    key = doi or normalize_title(title) or fallback_key
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"paper_{digest}"


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    if not inverted_index:
        return None
    positions: dict[int, str] = {}
    for word, indices in inverted_index.items():
        for idx in indices:
            positions[idx] = word
    if not positions:
        return None
    return " ".join(positions[i] for i in sorted(positions.keys()))


def strip_html(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


def normalize_record(raw: dict[str, Any]) -> dict[str, Any]:
    title = strip_html(raw.get("title")) or ""
    abstract = strip_html(raw.get("abstract"))
    combined_text = f"{title}\n{abstract or ''}"
    doi = normalize_doi(raw.get("doi"))
    oa_url = raw.get("oa_url") or None
    preprint_url = raw.get("preprint_url") or None
    publisher_url = raw.get("publisher_url") or (f"https://doi.org/{doi}" if doi else None)
    is_oa = bool(raw.get("is_oa")) or bool(oa_url)
    access_state = classify_access_state(is_oa, oa_url, preprint_url)
    source = raw.get("source") or "manual"
    sources = sorted(set(raw.get("sources") or [source]))

    return {
        "id": make_paper_id(doi, title, str(raw.get("pmid") or raw.get("pmcid") or "")),
        "title": title,
        "abstract": abstract,
        "authors": [a.strip() for a in (raw.get("authors") or []) if a and a.strip()][:12],
        "venue": (raw.get("venue") or "").strip() or None,
        "published_date": (raw.get("published_date") or "").strip() or None,
        "doi": doi,
        "pmid": str(raw["pmid"]).strip() if raw.get("pmid") else None,
        "pmcid": str(raw["pmcid"]).strip() if raw.get("pmcid") else None,
        "source": source,
        "sources": sources,
        "species": extract_species(combined_text),
        "methods": extract_methods(combined_text),
        "gene_ids": extract_gene_ids(combined_text),
        "is_oa": is_oa,
        "oa_url": oa_url,
        "preprint_url": preprint_url,
        "publisher_url": publisher_url,
        "access_state": access_state,
    }


def fetch_europepmc(
    http_get: HttpGetFn, days: int = 14, limit: int = 25
) -> list[dict[str, Any]]:
    today = date.today()
    since = (today - timedelta(days=days)).isoformat()
    query = f"{PLANT_QUERY_TERMS} AND FIRST_PDATE:[{since} TO {today.isoformat()}]"
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {
        "query": query,
        "format": "json",
        "resultType": "core",
        "pageSize": min(limit, 50),
        "sort": "P_PDATE_D desc",
    }
    data = http_get(url, params)
    results = data.get("resultList", {}).get("result", []) if isinstance(data, dict) else []
    papers: list[dict[str, Any]] = []
    for item in results:
        title = item.get("title")
        if not title:
            continue
        pmcid = item.get("pmcid")
        is_oa = str(item.get("isOpenAccess", "N")).upper() == "Y"
        oa_url = None
        for link in (item.get("fullTextUrlList") or {}).get("fullTextUrl", []):
            if str(link.get("availabilityCode", "")).upper() in {"OA", "F"} and link.get("url"):
                oa_url = link["url"]
                break
        if not oa_url and pmcid:
            oa_url = f"https://europepmc.org/article/PMC/{pmcid}"
        doi = normalize_doi(item.get("doi"))
        authors = [
            a.get("fullName", "")
            for a in (item.get("authorList") or {}).get("author", [])
            if a.get("fullName")
        ]
        if not authors and item.get("authorString"):
            authors = [p.strip() for p in item["authorString"].split(",") if p.strip()]
        papers.append(
            normalize_record(
                {
                    "title": title,
                    "abstract": item.get("abstractText"),
                    "authors": authors,
                    "venue": (item.get("journalInfo") or {}).get("journal", {}).get("title")
                    or item.get("journalTitle"),
                    "published_date": item.get("firstPublicationDate") or item.get("pubYear"),
                    "doi": doi,
                    "pmid": item.get("pmid"),
                    "pmcid": pmcid,
                    "source": "europepmc",
                    "is_oa": is_oa or bool(oa_url),
                    "oa_url": oa_url,
                    "preprint_url": oa_url if item.get("source") == "PPR" else None,
                    "publisher_url": f"https://doi.org/{doi}" if doi else None,
                }
            )
        )
    return papers


def fetch_openalex(
    http_get: HttpGetFn, days: int = 14, limit: int = 25
) -> list[dict[str, Any]]:
    today = date.today()
    since = (today - timedelta(days=days)).isoformat()
    url = "https://api.openalex.org/works"
    params = {
        "search": '"Arabidopsis thaliana" OR "Oryza sativa" OR "Solanum lycopersicum" OR "Nicotiana benthamiana"',
        "filter": f"from_publication_date:{since},to_publication_date:{today.isoformat()},type:article|preprint",
        "per-page": min(limit, 50),
        "sort": "publication_date:desc",
    }
    data = http_get(url, params)
    results = data.get("results", []) if isinstance(data, dict) else []
    papers: list[dict[str, Any]] = []
    for item in results:
        title = item.get("display_name") or item.get("title")
        if not title:
            continue
        abstract = reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
        if not extract_species(f"{title}\n{abstract or ''}"):
            continue
        doi = normalize_doi(item.get("doi"))
        oa = item.get("open_access") or {}
        is_oa = bool(oa.get("is_oa"))
        oa_url = oa.get("oa_url")
        primary_loc = item.get("primary_location") or {}
        venue = (primary_loc.get("source") or {}).get("display_name")
        landing = primary_loc.get("landing_page_url")
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in (item.get("authorships") or [])
        ]
        preprint_url = (
            oa_url
            if oa_url and ("biorxiv.org" in oa_url or "arxiv.org" in oa_url)
            else None
        )
        papers.append(
            normalize_record(
                {
                    "title": title,
                    "abstract": abstract,
                    "authors": authors,
                    "venue": venue,
                    "published_date": item.get("publication_date"),
                    "doi": doi,
                    "source": "openalex",
                    "is_oa": is_oa,
                    "oa_url": oa_url if is_oa else None,
                    "preprint_url": preprint_url,
                    "publisher_url": (f"https://doi.org/{doi}" if doi else landing),
                }
            )
        )
    return papers


def fetch_pubmed(
    http_get: HttpGetFn, days: int = 14, limit: int = 20
) -> list[dict[str, Any]]:
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    term = (
        '("Arabidopsis thaliana"[Title/Abstract] OR "Oryza sativa"[Title/Abstract] '
        'OR "Solanum lycopersicum"[Title/Abstract] OR "Nicotiana benthamiana"[Title/Abstract])'
    )
    search_data = http_get(
        search_url,
        {
            "db": "pubmed",
            "term": term,
            "retmode": "json",
            "retmax": min(limit, 50),
            "reldate": days,
            "datetype": "pdat",
            "sort": "pub+date",
        },
    )
    id_list = (search_data.get("esearchresult") or {}).get("idlist", []) if isinstance(search_data, dict) else []
    if not id_list:
        return []

    summary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
    summary_data = http_get(
        summary_url,
        {
            "db": "pubmed",
            "id": ",".join(id_list),
            "retmode": "json",
        },
    )
    result_map = summary_data.get("result", {}) if isinstance(summary_data, dict) else {}
    papers: list[dict[str, Any]] = []
    for pmid in id_list:
        item = result_map.get(str(pmid))
        if not isinstance(item, dict) or not item.get("title"):
            continue
        doi = None
        pmcid = None
        for aid in item.get("articleids", []):
            idtype = aid.get("idtype")
            if idtype == "doi":
                doi = normalize_doi(aid.get("value"))
            elif idtype == "pmc":
                pmcid = aid.get("value")
        oa_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if pmcid else None
        authors = [a.get("name", "") for a in item.get("authors", [])]
        papers.append(
            normalize_record(
                {
                    "title": item["title"].rstrip("."),
                    "abstract": None,
                    "authors": authors,
                    "venue": item.get("fulljournalname") or item.get("source"),
                    "published_date": item.get("pubdate"),
                    "doi": doi,
                    "pmid": str(pmid),
                    "pmcid": pmcid,
                    "source": "pubmed",
                    "is_oa": bool(pmcid),
                    "oa_url": oa_url,
                    "publisher_url": f"https://doi.org/{doi}"
                    if doi
                    else f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                }
            )
        )
    return papers


def fetch_biorxiv(
    http_get: HttpGetFn, days: int = 14, limit: int = 25
) -> list[dict[str, Any]]:
    end_dt = date.today()
    start_dt = end_dt - timedelta(days=days)
    url = f"https://api.biorxiv.org/details/biorxiv/{start_dt.isoformat()}/{end_dt.isoformat()}/0"
    data = http_get(url, None)
    collection = data.get("collection", []) if isinstance(data, dict) else []
    papers: list[dict[str, Any]] = []
    for item in collection:
        title = item.get("title") or ""
        abstract = item.get("abstract") or ""
        category = (item.get("category") or "").lower()
        combined = f"{title}\n{abstract}"
        species = extract_species(combined)
        if not species and "plant biology" not in category:
            continue
        doi = normalize_doi(item.get("doi"))
        preprint_url = f"https://www.biorxiv.org/content/{doi}" if doi else None
        authors = [a.strip() for a in (item.get("authors") or "").split(";") if a.strip()]
        papers.append(
            normalize_record(
                {
                    "title": title,
                    "abstract": abstract,
                    "authors": authors,
                    "venue": "bioRxiv",
                    "published_date": item.get("date"),
                    "doi": doi,
                    "source": "biorxiv",
                    "is_oa": True,
                    "oa_url": None,
                    "preprint_url": preprint_url,
                    "publisher_url": f"https://doi.org/{doi}" if doi else preprint_url,
                }
            )
        )
        if len(papers) >= limit:
            break
    return papers


def enrich_unpaywall(
    papers: list[dict[str, Any]], http_get: HttpGetFn, email: str | None
) -> list[dict[str, Any]]:
    if not email:
        return papers
    for paper in papers:
        if paper.get("oa_url") or not paper.get("doi"):
            continue
        try:
            data = http_get(
                f"https://api.unpaywall.org/v2/{paper['doi']}",
                {"email": email},
            )
            best = (data or {}).get("best_oa_location") or {}
            oa_url = best.get("url") or best.get("url_for_pdf")
            if data.get("is_oa") and oa_url:
                paper["is_oa"] = True
                paper["oa_url"] = oa_url
                paper["access_state"] = classify_access_state(
                    True, oa_url, paper.get("preprint_url")
                )
        except Exception as exc:  # pragma: no cover - non-fatal enrichment
            logger.debug("Unpaywall lookup skipped for %s: %s", paper.get("doi"), exc)
    return papers


def deduplicate_papers(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate papers by normalized DOI first, then normalized title, merging OA/preprint fields."""
    by_doi: dict[str, dict[str, Any]] = {}
    by_title: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []

    def merge(target: dict[str, Any], incoming: dict[str, Any]) -> None:
        if not target.get("abstract") and incoming.get("abstract"):
            target["abstract"] = incoming["abstract"]
        if not target.get("authors") and incoming.get("authors"):
            target["authors"] = incoming["authors"]
        if not target.get("venue") and incoming.get("venue"):
            target["venue"] = incoming["venue"]
        if not target.get("published_date") and incoming.get("published_date"):
            target["published_date"] = incoming["published_date"]
        if not target.get("doi") and incoming.get("doi"):
            target["doi"] = incoming["doi"]
        if not target.get("pmid") and incoming.get("pmid"):
            target["pmid"] = incoming["pmid"]
        if not target.get("pmcid") and incoming.get("pmcid"):
            target["pmcid"] = incoming["pmcid"]
        if not target.get("oa_url") and incoming.get("oa_url"):
            target["oa_url"] = incoming["oa_url"]
        if not target.get("preprint_url") and incoming.get("preprint_url"):
            target["preprint_url"] = incoming["preprint_url"]
        if not target.get("publisher_url") and incoming.get("publisher_url"):
            target["publisher_url"] = incoming["publisher_url"]

        target["is_oa"] = bool(target.get("is_oa") or incoming.get("is_oa") or target.get("oa_url"))
        target["sources"] = sorted(set(target.get("sources", [])) | set(incoming.get("sources", [])))
        target["species"] = sorted(set(target.get("species", [])) | set(incoming.get("species", [])))
        target["methods"] = sorted(set(target.get("methods", [])) | set(incoming.get("methods", [])))
        target["gene_ids"] = sorted(set(target.get("gene_ids", [])) | set(incoming.get("gene_ids", [])))
        target["access_state"] = classify_access_state(
            target["is_oa"], target.get("oa_url"), target.get("preprint_url")
        )

    for paper in papers:
        if not paper.get("title"):
            continue
        doi = normalize_doi(paper.get("doi"))
        norm_title = normalize_title(paper.get("title"))

        existing = None
        if doi and doi in by_doi:
            existing = by_doi[doi]
        elif norm_title and norm_title in by_title:
            existing = by_title[norm_title]

        if existing is not None:
            merge(existing, paper)
            if existing.get("doi"):
                by_doi[existing["doi"]] = existing
            if norm_title:
                by_title[norm_title] = existing
        else:
            copy_item = dict(paper)
            ordered.append(copy_item)
            if doi:
                by_doi[doi] = copy_item
            if norm_title:
                by_title[norm_title] = copy_item

    ordered.sort(
        key=lambda p: (1 if p.get("species") else 0, p.get("published_date") or ""),
        reverse=True,
    )
    return ordered


def default_http_get(url: str, params: dict[str, Any] | None = None) -> Any:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    with httpx.Client(timeout=20.0, headers=headers, follow_redirects=True) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()


def run_digest(
    days: int = 14,
    limit: int = 50,
    sources: list[str] | None = None,
    http_get: HttpGetFn | None = None,
    unpaywall_email: str | None = None,
) -> dict[str, Any]:
    getter = http_get or default_http_get
    active_sources = sources or ["europepmc", "openalex", "pubmed", "biorxiv"]
    fetchers: dict[str, Callable[[HttpGetFn, int, int], list[dict[str, Any]]]] = {
        "europepmc": fetch_europepmc,
        "openalex": fetch_openalex,
        "pubmed": fetch_pubmed,
        "biorxiv": fetch_biorxiv,
    }

    collected: list[dict[str, Any]] = []
    succeeded_sources: list[str] = []
    per_source_limit = max(limit, 10)

    for src in active_sources:
        fn = fetchers.get(src)
        if not fn:
            continue
        try:
            items = fn(getter, days, per_source_limit)
            collected.extend(items)
            succeeded_sources.append(src)
            logger.info("Fetched %d records from %s", len(items), src)
        except Exception as exc:
            logger.warning("Source %s failed: %s", src, exc)

    deduped = deduplicate_papers(collected)[:limit]
    if unpaywall_email:
        deduped = enrich_unpaywall(deduped, getter, unpaywall_email)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat() if deduped else None,
        "sources": succeeded_sources,
        "papers": deduped,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Fetch PlantLab daily literature digest.")
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days")
    parser.add_argument("--limit", type=int, default=50, help="Max papers to keep")
    parser.add_argument(
        "--sources",
        type=str,
        default="europepmc,openalex,pubmed,biorxiv",
        help="Comma-separated source list",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/papers-index.json"),
        help="Output JSON path",
    )
    args = parser.parse_args()

    sources = [s.strip().lower() for s in args.sources.split(",") if s.strip()]
    unpaywall_email = os.getenv("UNPAYWALL_EMAIL") or None

    payload = run_digest(
        days=args.days,
        limit=args.limit,
        sources=sources,
        unpaywall_email=unpaywall_email,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d papers to %s", len(payload["papers"]), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
