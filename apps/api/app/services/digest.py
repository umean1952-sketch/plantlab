"""Daily digest index loader, filter, topic ranker, and 3-state access annotator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.models import InstitutionProfile, ResearchTopic
from app.schemas import DigestPaperOut, DigestResponse, PaperAccessAction
from app.services.institution import build_institutional_access


def load_digest_index(index_path: str) -> dict[str, Any]:
    path = Path(index_path)
    if not path.exists():
        return {"generated_at": None, "sources": [], "papers": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"generated_at": None, "sources": [], "papers": []}
        return {
            "generated_at": data.get("generated_at"),
            "sources": list(data.get("sources") or []),
            "papers": list(data.get("papers") or []),
        }
    except Exception:
        return {"generated_at": None, "sources": [], "papers": []}


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return [str(x) for x in val] if isinstance(val, list) else []
    except Exception:
        return []


def _score_paper_against_topics(
    paper: dict[str, Any], topics: list[ResearchTopic]
) -> tuple[float, list[str]]:
    if not topics:
        return 0.0, []
    title_abs = f"{paper.get('title', '')} {paper.get('abstract') or ''}".lower()
    paper_species = {s.lower() for s in paper.get("species", [])}
    paper_methods = {m.lower() for m in paper.get("methods", [])}
    paper_genes = {g.lower() for g in paper.get("gene_ids", [])}

    total_score = 0.0
    matched_names: list[str] = []

    for topic in topics:
        score = 0.0
        for kw in _parse_json_list(topic.keywords_json):
            if kw.strip() and kw.strip().lower() in title_abs:
                score += 2.0
        for sp in _parse_json_list(topic.species_json):
            if sp.strip().lower() in paper_species:
                score += 1.5
        for method in _parse_json_list(topic.methods_json):
            if method.strip().lower() in paper_methods:
                score += 2.0
        for gene in _parse_json_list(topic.gene_ids_json):
            if gene.strip().lower() in paper_genes or gene.strip().lower() in title_abs:
                score += 3.0
        if score > 0:
            total_score += score
            matched_names.append(topic.name)

    return total_score, matched_names


def _build_access_action(
    paper: dict[str, Any], profile: InstitutionProfile | None
) -> PaperAccessAction:
    state = paper.get("access_state") or "institutional_only"
    oa_url = paper.get("oa_url")
    preprint_url = paper.get("preprint_url")
    publisher_url = paper.get("publisher_url")
    doi = paper.get("doi")

    if state == "oa_direct" and oa_url:
        return PaperAccessAction(
            state="oa_direct",
            primary_url=oa_url,
            primary_label="OA 直达",
            institutional_url=publisher_url,
            guidance="开放获取全文可直接访问。",
            warnings=[],
        )

    if state == "preprint_direct" and preprint_url:
        return PaperAccessAction(
            state="preprint_direct",
            primary_url=preprint_url,
            primary_label="预印本直达",
            institutional_url=publisher_url,
            guidance="预印本全文免费开放，请注意后续同行评议版本更新。",
            warnings=[],
        )

    resolved = build_institutional_access(profile, publisher_url, doi)
    return PaperAccessAction(
        state="institutional_only",
        primary_url=resolved.resolved_url,
        primary_label=resolved.action_label,
        institutional_url=resolved.resolved_url,
        guidance=resolved.guidance,
        warnings=resolved.warnings,
    )


def query_digest(
    index_path: str,
    profile: InstitutionProfile | None,
    topics: list[ResearchTopic],
    species: str | None = None,
    method: str | None = None,
    gene_id: str | None = None,
    oa_only: bool = False,
    q: str | None = None,
) -> DigestResponse:
    raw = load_digest_index(index_path)
    papers = raw["papers"]

    sp_filter = species.strip().lower() if species else None
    method_filter = method.strip().lower() if method else None
    gene_filter = gene_id.strip().lower() if gene_id else None
    q_filter = q.strip().lower() if q else None

    results: list[DigestPaperOut] = []
    for item in papers:
        p_species = [s.lower() for s in item.get("species", [])]
        p_methods = [m.lower() for m in item.get("methods", [])]
        p_genes = [g.lower() for g in item.get("gene_ids", [])]
        searchable = f"{item.get('title', '')} {item.get('abstract') or ''} {' '.join(p_genes)} {' '.join(p_methods)}".lower()

        if sp_filter and sp_filter not in p_species:
            continue
        if method_filter and method_filter not in p_methods:
            continue
        if gene_filter and gene_filter not in p_genes and gene_filter not in searchable:
            continue
        if oa_only and item.get("access_state") not in {"oa_direct", "preprint_direct"}:
            continue
        if q_filter and q_filter not in searchable:
            continue

        score, matched_topics = _score_paper_against_topics(item, topics)
        access_action = _build_access_action(item, profile)
        results.append(
            DigestPaperOut(
                id=item["id"],
                title=item["title"],
                abstract=item.get("abstract"),
                authors=list(item.get("authors") or []),
                venue=item.get("venue"),
                published_date=item.get("published_date"),
                doi=item.get("doi"),
                pmid=item.get("pmid"),
                pmcid=item.get("pmcid"),
                source=item.get("source") or "manual",
                sources=list(item.get("sources") or [item.get("source") or "manual"]),
                species=list(item.get("species") or []),
                methods=list(item.get("methods") or []),
                gene_ids=list(item.get("gene_ids") or []),
                is_oa=bool(item.get("is_oa")),
                oa_url=item.get("oa_url"),
                preprint_url=item.get("preprint_url"),
                publisher_url=item.get("publisher_url"),
                access_state=item.get("access_state") or "institutional_only",
                relevance_score=score,
                matched_topics=matched_topics,
                access_action=access_action,
            )
        )

    results.sort(
        key=lambda p: (p.relevance_score, p.published_date or ""),
        reverse=True,
    )

    return DigestResponse(
        generated_at=raw["generated_at"],
        sources=raw["sources"],
        total=len(results),
        papers=results,
    )
