"""Unit tests for PlantLab daily-digest fetcher (fully offline via mocked HTTP)."""

from __future__ import annotations

from typing import Any

from fetch_digest import (
    classify_access_state,
    deduplicate_papers,
    extract_gene_ids,
    extract_methods,
    extract_species,
    fetch_biorxiv,
    fetch_europepmc,
    fetch_openalex,
    fetch_pubmed,
    normalize_doi,
    reconstruct_openalex_abstract,
    run_digest,
)


def test_metadata_extractors() -> None:
    text = (
        "CRISPR/Cas9 editing of AT1G01010 and Os01g0100100 in Arabidopsis thaliana and "
        "Oryza sativa analyzed by RNA-seq and DAP-seq reveals Solyc01g005000 regulation."
    )
    assert extract_species(text) == ["arabidopsis", "rice"]
    assert set(extract_methods(text)) == {"CRISPR", "DAP-seq", "RNA-seq"}
    assert extract_gene_ids(text) == ["AT1G01010", "Os01g0100100", "Solyc01g005000"]


def test_normalize_doi_and_access_state() -> None:
    assert normalize_doi("https://doi.org/10.1038/s41477-026-0001-x ") == "10.1038/s41477-026-0001-x"
    assert classify_access_state(True, "https://europepmc.org/article/PMC/PMC123", None) == "oa_direct"
    assert classify_access_state(False, None, "https://www.biorxiv.org/content/10.1101/123") == "preprint_direct"
    assert classify_access_state(False, None, None) == "institutional_only"


def test_reconstruct_openalex_abstract() -> None:
    inv = {"Arabidopsis": [0], "root": [1], "development": [2]}
    assert reconstruct_openalex_abstract(inv) == "Arabidopsis root development"
    assert reconstruct_openalex_abstract(None) is None


def test_mocked_multi_source_fetch_and_dedupe() -> None:
    def mock_get(url: str, params: dict[str, Any] | None) -> Any:
        if "europepmc" in url:
            return {
                "resultList": {
                    "result": [
                        {
                            "title": "CRISPR editing of AT2G22540 controls flowering in Arabidopsis thaliana",
                            "abstractText": "Using CRISPR/Cas9 and ChIP-seq in Arabidopsis thaliana, we characterized AT2G22540.",
                            "authorList": {"author": [{"fullName": "Lin Zhang"}]},
                            "journalTitle": "Plant Cell",
                            "firstPublicationDate": "2026-12-20",
                            "doi": "10.1093/plcell/koaf001",
                            "pmid": "40100001",
                            "pmcid": "PMC12000001",
                            "isOpenAccess": "Y",
                            "fullTextUrlList": {
                                "fullTextUrl": [
                                    {
                                        "availabilityCode": "OA",
                                        "url": "https://europepmc.org/article/PMC/PMC12000001",
                                    }
                                ]
                            },
                        }
                    ]
                }
            }
        if "api.openalex.org" in url:
            return {
                "results": [
                    {
                        "display_name": "CRISPR editing of AT2G22540 controls flowering in Arabidopsis thaliana",
                        "abstract_inverted_index": {"Arabidopsis": [0], "flowering": [1]},
                        "doi": "https://doi.org/10.1093/plcell/koaf001",
                        "publication_date": "2026-12-20",
                        "open_access": {"is_oa": False, "oa_url": None},
                        "primary_location": {
                            "source": {"display_name": "The Plant Cell"},
                            "landing_page_url": "https://doi.org/10.1093/plcell/koaf001",
                        },
                        "authorships": [{"author": {"display_name": "Lin Zhang"}}],
                    },
                    {
                        "display_name": "Salt tolerance in Oryza sativa via Os03g0100100",
                        "abstract_inverted_index": {"Rice": [0], "salt": [1], "RNA-seq": [2]},
                        "doi": "https://doi.org/10.1016/j.molp.2026.01.002",
                        "publication_date": "2026-12-19",
                        "open_access": {"is_oa": False, "oa_url": None},
                        "primary_location": {
                            "source": {"display_name": "Molecular Plant"},
                            "landing_page_url": "https://doi.org/10.1016/j.molp.2026.01.002",
                        },
                        "authorships": [{"author": {"display_name": "Wei Chen"}}],
                    },
                ]
            }
        if "esearch.fcgi" in url:
            return {"esearchresult": {"idlist": ["40100002"]}}
        if "esummary.fcgi" in url:
            return {
                "result": {
                    "40100002": {
                        "title": "Agrobacterium transformation in Solanum lycopersicum.",
                        "authors": [{"name": "M. Silva"}],
                        "fulljournalname": "Plant Physiology",
                        "pubdate": "2026-12-18",
                        "articleids": [
                            {"idtype": "doi", "value": "10.1093/plphys/kiaf009"},
                        ],
                    }
                }
            }
        if "api.biorxiv.org" in url:
            return {
                "collection": [
                    {
                        "title": "Single-cell RNA-seq atlas of Nicotiana benthamiana leaf immunity",
                        "abstract": "We used scRNA-seq and BiFC in Nicotiana benthamiana to map immune responses.",
                        "authors": "A. Patel; B. Wang",
                        "date": "2026-12-21",
                        "doi": "10.1101/2026.12.20.999999",
                        "category": "plant biology",
                    },
                    {
                        "title": "Unrelated astrophysics preprint",
                        "abstract": "Dark matter halos.",
                        "authors": "C. Doe",
                        "date": "2026-12-21",
                        "doi": "10.1101/2026.12.20.111111",
                        "category": "biophysics",
                    },
                ]
            }
        raise AssertionError(f"Unexpected URL: {url}")

    assert len(fetch_europepmc(mock_get)) == 1
    assert len(fetch_openalex(mock_get)) == 2
    assert len(fetch_pubmed(mock_get)) == 1
    assert len(fetch_biorxiv(mock_get)) == 1

    result = run_digest(days=14, limit=10, http_get=mock_get)
    assert result["generated_at"] is not None
    assert set(result["sources"]) == {"europepmc", "openalex", "pubmed", "biorxiv"}
    # 5 raw records -> 4 unique after DOI dedupe between Europe PMC and OpenAlex
    assert len(result["papers"]) == 4

    by_doi = {p["doi"]: p for p in result["papers"]}
    merged = by_doi["10.1093/plcell/koaf001"]
    assert merged["access_state"] == "oa_direct"
    assert merged["oa_url"] == "https://europepmc.org/article/PMC/PMC12000001"
    assert merged["sources"] == ["europepmc", "openalex"]
    assert "AT2G22540" in merged["gene_ids"]

    biorxiv_paper = by_doi["10.1101/2026.12.20.999999"]
    assert biorxiv_paper["access_state"] == "preprint_direct"
    assert biorxiv_paper["species"] == ["tobacco"]

    paywalled = by_doi["10.1016/j.molp.2026.01.002"]
    assert paywalled["access_state"] == "institutional_only"
    assert paywalled["oa_url"] is None


def test_partial_source_failure_resilience() -> None:
    def flaky_get(url: str, params: dict[str, Any] | None) -> Any:
        if "europepmc" in url:
            raise RuntimeError("Simulated timeout")
        if "api.biorxiv.org" in url:
            return {
                "collection": [
                    {
                        "title": "Tomato fruit ripening regulators in Solanum lycopersicum",
                        "abstract": "Solyc02g089210 analyzed via RNA-seq.",
                        "authors": "J. Kim",
                        "date": "2026-12-21",
                        "doi": "10.1101/2026.12.21.123456",
                        "category": "plant biology",
                    }
                ]
            }
        return {}

    res = run_digest(sources=["europepmc", "biorxiv"], http_get=flaky_get)
    assert res["sources"] == ["biorxiv"]
    assert len(res["papers"]) == 1
    assert res["papers"][0]["species"] == ["tomato"]


def test_title_deduplication_when_doi_missing() -> None:
    p1 = {
        "id": "a",
        "title": "Root Meristem Signaling in Arabidopsis!",
        "abstract": None,
        "authors": [],
        "venue": None,
        "published_date": "2026-12-20",
        "doi": None,
        "pmid": "111",
        "pmcid": None,
        "source": "pubmed",
        "sources": ["pubmed"],
        "species": ["arabidopsis"],
        "methods": [],
        "gene_ids": [],
        "is_oa": False,
        "oa_url": None,
        "preprint_url": None,
        "publisher_url": None,
        "access_state": "institutional_only",
    }
    p2 = {
        **p1,
        "id": "b",
        "title": "root meristem signaling in arabidopsis",
        "abstract": "Detailed abstract with AT1G01010.",
        "source": "europepmc",
        "sources": ["europepmc"],
        "oa_url": "https://europepmc.org/article/PMC/PMC999",
        "is_oa": True,
        "access_state": "oa_direct",
    }
    deduped = deduplicate_papers([p1, p2])
    assert len(deduped) == 1
    assert deduped[0]["access_state"] == "oa_direct"
    assert deduped[0]["abstract"] == "Detailed abstract with AT1G01010."
