"""Comprehensive API tests for PlantLab backend."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_minimal_pdf(text: str) -> bytes:
    """Create a valid minimal single-page PDF containing selectable ASCII text (no external deps)."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 700 Td ({escaped}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = bytearray(header)
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(body)


def _build_client(
    tmp_path: Path,
    auth_mode: str = "single",
    digest_papers: list[dict[str, object]] | None = None,
) -> tuple[TestClient, Path]:
    db_path = tmp_path / f"plantlab_{auth_mode}.db"
    digest_path = tmp_path / "papers-index.json"
    upload_dir = tmp_path / "private_uploads"

    digest_payload = {
        "generated_at": "2026-12-22T00:00:00+00:00" if digest_papers else None,
        "sources": ["europepmc", "biorxiv"] if digest_papers else [],
        "papers": digest_papers or [],
    }
    digest_path.write_text(json.dumps(digest_payload), encoding="utf-8")

    settings = Settings(
        auth_mode=auth_mode,
        database_url=f"sqlite:///{db_path}",
        secret_key="test-secret-key-plantlab",
        retain_pdf_default=False,
        llm_base_url="",
        llm_api_key="",
        ollama_base_url="",
        digest_index_path=str(digest_path),
        private_upload_dir=str(upload_dir),
    )
    app = create_app(settings)
    return TestClient(app), upload_dir


def test_health_and_single_user_default(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path, auth_mode="single")

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["auth_mode"] == "single"
    assert body["ai_mode"] == "fallback"
    assert body["retain_pdf_default"] is False

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "local@plantlab.local"


def test_multi_user_auth_and_workspace_isolation(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path, auth_mode="multi")

    # Unauthenticated access is blocked in multi-user mode
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/planning/reagents").status_code == 401

    reg_a = client.post(
        "/api/auth/register",
        json={
            "email": "alice@lab.org",
            "password": "password123",
            "display_name": "Alice",
            "workspace_name": "Alice Arabidopsis Lab",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.json()["access_token"]
    ws_a = reg_a.json()["workspace"]["id"]

    reg_b = client.post(
        "/api/auth/register",
        json={
            "email": "bob@lab.org",
            "password": "password456",
            "display_name": "Bob",
            "workspace_name": "Bob Rice Lab",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]

    # Login verification
    login_a = client.post(
        "/api/auth/login",
        json={"email": "alice@lab.org", "password": "password123"},
    )
    assert login_a.status_code == 200
    assert login_a.json()["user"]["email"] == "alice@lab.org"

    # Alice creates a reagent in her workspace
    created = client.post(
        "/api/planning/reagents",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"name": "MS Basal Salt", "vendor": "Sigma", "quantity": 500, "unit": "g"},
    )
    assert created.status_code == 201

    # Bob sees zero reagents in his workspace
    bob_list = client.get(
        "/api/planning/reagents",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert bob_list.status_code == 200
    assert bob_list.json() == []

    # Bob is forbidden from accessing Alice's workspace via X-Workspace-Id
    cross = client.get(
        "/api/planning/reagents",
        headers={"Authorization": f"Bearer {token_b}", "X-Workspace-Id": ws_a},
    )
    assert cross.status_code == 403


def test_institution_url_validation_and_carsi_warning(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path, auth_mode="single")

    # Reject non-http schemes
    bad_vpn = client.put(
        "/api/institution",
        json={"access_mode": "vpn", "vpn_portal_url": "javascript:alert(1)"},
    )
    assert bad_vpn.status_code == 422

    # Reject ezproxy template without {url}
    bad_ez = client.put(
        "/api/institution",
        json={"access_mode": "ezproxy", "ezproxy_template": "https://proxy.univ.edu/login"},
    )
    assert bad_ez.status_code == 422

    # Valid EZproxy template resolves DOI URL safely
    ok_ez = client.put(
        "/api/institution",
        json={
            "access_mode": "ezproxy",
            "institution_name": "Example Agricultural University",
            "ezproxy_template": "https://ezproxy.example.edu/login?url={url}",
        },
    )
    assert ok_ez.status_code == 200

    resolved = client.post(
        "/api/institution/resolve",
        json={"target_url": "https://doi.org/10.1093/plcell/koaf001"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolved_url"] == (
        "https://ezproxy.example.edu/login?url=https://doi.org/10.1093/plcell/koaf001"
    )

    # CARSI mode emits double-proxy warning
    ok_carsi = client.put(
        "/api/institution",
        json={
            "access_mode": "carsi",
            "institution_name": "China Agricultural University",
            "carsi_idp_hint": "China Agricultural University",
            "vpn_portal_url": "https://vpn.example.edu",
        },
    )
    assert ok_carsi.status_code == 200
    warnings = ok_carsi.json()["warnings"]
    assert any("CARSI" in w and "双重代理" in w for w in warnings)


def test_digest_filtering_topic_ranking_and_3state_actions(tmp_path: Path) -> None:
    sample_papers = [
        {
            "id": "p1",
            "title": "CRISPR-Cas9 editing of AT1G01010 in Arabidopsis thaliana",
            "abstract": "We edited AT1G01010 using CRISPR and RNA-seq.",
            "authors": ["A. Lin"],
            "venue": "Plant Cell",
            "published_date": "2026-12-20",
            "doi": "10.1093/plcell/001",
            "pmid": "1",
            "pmcid": "PMC1",
            "source": "europepmc",
            "sources": ["europepmc"],
            "species": ["arabidopsis"],
            "methods": ["CRISPR", "RNA-seq"],
            "gene_ids": ["AT1G01010"],
            "is_oa": True,
            "oa_url": "https://europepmc.org/article/PMC/PMC1",
            "preprint_url": None,
            "publisher_url": "https://doi.org/10.1093/plcell/001",
            "access_state": "oa_direct",
        },
        {
            "id": "p2",
            "title": "Drought response of Os03g0100100 in Oryza sativa",
            "abstract": "ChIP-seq reveals drought signaling in rice.",
            "authors": ["B. Chen"],
            "venue": "Molecular Plant",
            "published_date": "2026-12-21",
            "doi": "10.1016/j.molp.2026.02",
            "pmid": None,
            "pmcid": None,
            "source": "openalex",
            "sources": ["openalex"],
            "species": ["rice"],
            "methods": ["ChIP-seq"],
            "gene_ids": ["Os03g0100100"],
            "is_oa": False,
            "oa_url": None,
            "preprint_url": None,
            "publisher_url": "https://doi.org/10.1016/j.molp.2026.02",
            "access_state": "institutional_only",
        },
        {
            "id": "p3",
            "title": "BiFC assay in Nicotiana benthamiana",
            "abstract": "Protein interaction validated via BiFC.",
            "authors": ["C. Wu"],
            "venue": "bioRxiv",
            "published_date": "2026-12-19",
            "doi": "10.1101/2026.12.19.001",
            "pmid": None,
            "pmcid": None,
            "source": "biorxiv",
            "sources": ["biorxiv"],
            "species": ["tobacco"],
            "methods": ["BiFC"],
            "gene_ids": [],
            "is_oa": True,
            "oa_url": None,
            "preprint_url": "https://www.biorxiv.org/content/10.1101/2026.12.19.001",
            "publisher_url": "https://doi.org/10.1101/2026.12.19.001",
            "access_state": "preprint_direct",
        },
    ]

    client, _ = _build_client(tmp_path, auth_mode="single", digest_papers=sample_papers)

    # Create a topic preferring Arabidopsis + AT1G01010
    topic = client.post(
        "/api/topics",
        json={
            "name": "Arabidopsis CRISPR",
            "keywords": ["CRISPR"],
            "species": ["arabidopsis"],
            "methods": ["CRISPR"],
            "gene_ids": ["AT1G01010"],
        },
    )
    assert topic.status_code == 201

    all_res = client.get("/api/papers/digest")
    assert all_res.status_code == 200
    papers = all_res.json()["papers"]
    assert len(papers) == 3
    # Topic-matched paper ranks first even though p2 has newer date
    assert papers[0]["id"] == "p1"
    assert papers[0]["matched_topics"] == ["Arabidopsis CRISPR"]
    assert papers[0]["access_action"]["state"] == "oa_direct"

    # Filter OA only (includes OA + preprint, excludes institutional_only)
    oa_res = client.get("/api/papers/digest", params={"oa_only": "true"})
    assert oa_res.status_code == 200
    assert {p["id"] for p in oa_res.json()["papers"]} == {"p1", "p3"}

    # Filter by species + gene_id
    rice_res = client.get("/api/papers/digest", params={"species": "rice", "gene_id": "Os03g0100100"})
    assert rice_res.status_code == 200
    assert [p["id"] for p in rice_res.json()["papers"]] == ["p2"]
    assert rice_res.json()["papers"][0]["access_action"]["state"] == "institutional_only"


def test_reader_6slot_fallback_gene_links_and_retain_pdf_false(tmp_path: Path) -> None:
    client, upload_dir = _build_client(tmp_path, auth_mode="single")

    # 1. Text extraction with deterministic fallback + gene detection
    text_resp = client.post(
        "/api/papers/read/text",
        json={
            "title": "Regulation of AT1G01010 and Os01g0100100 under salt stress",
            "doi": "10.1093/plcell/test01",
            "text": (
                "How AT1G01010 regulates salt tolerance in Arabidopsis thaliana remains unclear. "
                "Using CRISPR-Cas9, RNA-seq, and Co-IP, we show that AT1G01010 activates Os01g0100100 orthologs. "
                "However, field trials remain needed to verify yield stability."
            ),
        },
    )
    assert text_resp.status_code == 201
    card = text_resp.json()
    assert card["extractor_mode"] == "fallback"
    assert card["retain_pdf"] is False
    assert len(card["reusable_methods"]) >= 2
    gene_map = {g["gene_id"]: g for g in card["detected_gene_ids"]}
    assert "AT1G01010" in gene_map
    assert "arabidopsis.org" in (gene_map["AT1G01010"]["links"]["tair"] or "")
    assert "plants.ensembl.org" in (gene_map["AT1G01010"]["links"]["ensembl_plants"] or "")
    assert "Os01g0100100" in gene_map

    # 2. PDF upload with default retain_pdf=false leaves upload_dir completely empty
    pdf_bytes = _make_minimal_pdf(
        "We investigated AT2G22540 in Arabidopsis thaliana using RT-qPCR and BiFC to show nuclear interaction."
    )
    pdf_resp = client.post(
        "/api/papers/read/pdf",
        files={"file": ("sample_paper.pdf", pdf_bytes, "application/pdf")},
        data={"title": "PDF Sample Paper", "retain_pdf": "false"},
    )
    assert pdf_resp.status_code == 201
    pdf_card = pdf_resp.json()
    assert pdf_card["retain_pdf"] is False
    assert pdf_card["retained_filename"] is None
    assert any(g["gene_id"] == "AT2G22540" for g in pdf_card["detected_gene_ids"])
    assert not upload_dir.exists() or list(upload_dir.rglob("*.pdf")) == []

    # 3. PDF upload with explicit retain_pdf=true stores file inside isolated private dir
    pdf_retain_resp = client.post(
        "/api/papers/read/pdf",
        files={"file": ("retained_paper.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Retained Paper", "retain_pdf": "true"},
    )
    assert pdf_retain_resp.status_code == 201
    assert pdf_retain_resp.json()["retain_pdf"] is True
    assert pdf_retain_resp.json()["retained_filename"] is not None
    assert len(list(upload_dir.rglob("*.pdf"))) == 1


def test_planning_crud_ocr_staging_and_instrument_clash(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path, auth_mode="single")

    # 1. Convert reusable methods -> protocol steps
    proto_resp = client.post(
        "/api/planning/protocols/from-methods",
        json={
            "title": "Arabidopsis CRISPR + RT-qPCR Pipeline",
            "reusable_methods": ["CRISPR-Cas9 gene editing", "RT-qPCR expression validation"],
        },
    )
    assert proto_resp.status_code == 201
    proto = proto_resp.json()
    assert len(proto["steps"]) >= 4
    assert proto["steps"][0]["step_order"] == 1

    # 2. OCR preview does NOT write to database until confirm
    preview_resp = client.post(
        "/api/planning/ocr/preview",
        json={
            "target_type": "reagent",
            "raw_text": "SYBR Green Master Mix | Cat: Q711-02 | Brand: Vazyme | 5 mL | Loc: -20C Box 2 | Exp: 2027-06",
            "filename": "label_01.jpg",
        },
    )
    assert preview_resp.status_code == 200
    preview_body = preview_resp.json()
    assert preview_body["committed"] is False
    assert len(preview_body["items"]) == 1
    assert preview_body["items"][0]["catalog_number"] == "Q711-02"
    assert client.get("/api/planning/reagents").json() == []

    # Confirm writes the edited preview item
    confirm_resp = client.post(
        "/api/planning/ocr/confirm",
        json={"items": preview_body["items"]},
    )
    assert confirm_resp.status_code == 201
    assert len(confirm_resp.json()["reagents_created"]) == 1
    assert len(client.get("/api/planning/reagents").json()) == 1

    # 3. Instrument booking + clash detection + next-slot suggestion
    inst_resp = client.post(
        "/api/planning/instruments",
        json={
            "name": "Bio-Rad CFX96 qPCR",
            "category": "qPCR Machine",
            "location": "Room 302",
            "booking_slot_minutes": 60,
        },
    )
    assert inst_resp.status_code == 201
    inst_id = inst_resp.json()["id"]

    run1 = client.post(
        "/api/planning/runs",
        json={
            "title": "Salt stress RT-qPCR plate 1",
            "protocol_id": proto["id"],
            "instrument_id": inst_id,
            "start_time": "2026-12-23T09:00:00Z",
            "end_time": "2026-12-23T11:00:00Z",
        },
    )
    assert run1.status_code == 201

    # Overlapping slot on the same instrument -> 409 Conflict
    clash = client.post(
        "/api/planning/runs",
        json={
            "title": "Overlapping qPCR run",
            "instrument_id": inst_id,
            "start_time": "2026-12-23T10:00:00Z",
            "end_time": "2026-12-23T12:00:00Z",
        },
    )
    assert clash.status_code == 409
    assert "clash" in clash.json()["detail"].lower()

    # Suggest next non-clashing slot -> shifts to 11:00Z
    suggestion = client.post(
        "/api/planning/runs/suggest-slot",
        json={
            "instrument_id": inst_id,
            "preferred_start": "2026-12-23T10:00:00Z",
            "duration_minutes": 90,
        },
    )
    assert suggestion.status_code == 200
    assert suggestion.json()["shifted"] is True
    assert suggestion.json()["suggested_start"].startswith("2026-12-23T11:00:00")
