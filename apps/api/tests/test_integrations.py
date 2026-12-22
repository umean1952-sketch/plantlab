"""Tests for PlantLab V2 Track A: Vision OCR, Zotero Local Bridge, and Browser Clipper."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Callable

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import ocr_vision, zotero
from tests.test_api import _make_minimal_pdf

# Minimal valid 1x1 PNG bytes
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc``\x00"
    b"\x00\x00\x02\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _make_blank_pdf() -> bytes:
    """Create a valid 1-page PDF with zero selectable text (simulates scanned image PDF)."""
    stream = b""
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Length 0 >>\nstream\n" + stream + b"\nendstream\nendobj\n",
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
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(body)


def _build_client(
    tmp_path: Path,
    *,
    auth_mode: str = "single",
    vision_base_url: str = "",
    llm_api_key: str = "",
    vision_model: str = "qwen2.5-vl",
    ollama_base_url: str = "",
    ollama_vision_model: str = "qwen2.5vl",
    zotero_local_api_url: str = "http://127.0.0.1:23119/api/users/0",
) -> tuple[TestClient, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / f"plantlab_v2_{auth_mode}.db"
    digest_path = tmp_path / "papers-index.json"
    upload_dir = tmp_path / "private_uploads"
    digest_path.write_text(
        json.dumps({"generated_at": None, "sources": [], "papers": []}),
        encoding="utf-8",
    )

    settings = Settings(
        auth_mode=auth_mode,
        database_url=f"sqlite:///{db_path}",
        secret_key="test-secret-key-plantlab-v2",
        retain_pdf_default=False,
        llm_base_url="",
        llm_api_key=llm_api_key,
        vision_base_url=vision_base_url,
        vision_model=vision_model,
        ollama_base_url=ollama_base_url,
        ollama_vision_model=ollama_vision_model,
        zotero_local_api_url=zotero_local_api_url,
        digest_index_path=str(digest_path),
        private_upload_dir=str(upload_dir),
    )
    return TestClient(create_app(settings)), upload_dir


class _MockResponse:
    def __init__(self, status_code: int = 200, json_data: Any = None, content: bytes = b"") -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            req = httpx.Request("GET", "http://mock.local")
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)

    def json(self) -> Any:
        return self._json_data


def _make_mock_httpx_client(
    *,
    get_handler: Callable[..., Any] | None = None,
    post_handler: Callable[..., Any] | None = None,
) -> type:
    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def get(self, url: str, **kwargs: Any) -> Any:
            if get_handler is None:
                raise AssertionError(f"Unexpected GET {url}")
            return get_handler(url, **kwargs)

        def post(self, url: str, **kwargs: Any) -> Any:
            if post_handler is None:
                raise AssertionError(f"Unexpected POST {url}")
            return post_handler(url, **kwargs)

    return _FakeClient


def test_vision_ocr_openai_compat_mocked_and_no_db_write(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, _ = _build_client(
        tmp_path,
        vision_base_url="https://vision.example.local/v1",
        llm_api_key="sk-test-vision",
        vision_model="qwen2.5-vl",
    )

    captured_payloads: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> _MockResponse:
        captured_payloads.append({"url": url, "json": kwargs.get("json")})
        content_json = {
            "name": "Murashige & Skoog Basal Salt",
            "cas": "1234-56-7",
            "lot": "LOT-2026-MS09",
            "concentration": "4.43 g/L",
            "qty": 500,
            "unit": "g",
            "storage_temp": "4C",
            "expiry": "2028-03",
            "hazard_notes": "Keep dry",
            "field_confidence": {"name": 0.98, "lot": 0.91, "qty": 0.95},
        }
        return _MockResponse(
            200,
            {"choices": [{"message": {"content": f"```json\n{json.dumps(content_json)}\n```"}}]},
        )

    monkeypatch.setattr(ocr_vision.httpx, "Client", _make_mock_httpx_client(post_handler=fake_post))

    resp = client.post(
        "/api/ocr/analyze",
        files={"file": ("ms_label.png", TINY_PNG, "image/png")},
        data={"target_type": "reagent_label"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "openai_compat_vision"
    assert body["model"] == "qwen2.5-vl"
    assert body["committed"] is False
    assert body["warning"] is None
    assert body["data"]["name"] == "Murashige & Skoog Basal Salt"
    assert body["data"]["lot"] == "LOT-2026-MS09"
    assert body["data"]["qty"] == 500.0
    assert body["data"]["storage_temp"] == "4C"
    assert body["field_confidence"]["name"] == 0.98
    assert captured_payloads[0]["url"] == "https://vision.example.local/v1/chat/completions"

    # Guarantee /api/ocr/analyze wrote nothing to inventory_reagents
    reagents = client.get("/api/planning/reagents")
    assert reagents.status_code == 200
    assert reagents.json() == []


def test_vision_ocr_ollama_mocked_instrument_readout(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, _ = _build_client(
        tmp_path,
        ollama_base_url="http://127.0.0.1:11434",
        ollama_vision_model="qwen2.5vl",
    )

    def fake_post(url: str, **kwargs: Any) -> _MockResponse:
        assert url == "http://127.0.0.1:11434/api/chat"
        payload = kwargs["json"]
        assert payload["model"] == "qwen2.5vl"
        assert "images" in payload["messages"][1]
        readout = {
            "instrument": "NanoDrop 2000",
            "metric": "RNA concentration",
            "value": 412.6,
            "unit": "ng/uL",
            "recorded_at": "2026-12-22T10:15:00",
            "field_confidence": {"instrument": 0.94, "value": 0.97},
        }
        return _MockResponse(200, {"message": {"content": json.dumps(readout)}})

    monkeypatch.setattr(ocr_vision.httpx, "Client", _make_mock_httpx_client(post_handler=fake_post))

    resp = client.post(
        "/api/ocr/analyze",
        files={"file": ("nanodrop.png", TINY_PNG, "image/png")},
        data={"target_type": "instrument_readout"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "ollama_vision"
    assert body["model"] == "qwen2.5vl"
    assert body["committed"] is False
    assert body["data"]["instrument"] == "NanoDrop 2000"
    assert body["data"]["metric"] == "RNA concentration"
    assert body["data"]["value"] == 412.6
    assert body["data"]["unit"] == "ng/uL"


def test_vision_ocr_unconfigured_manual_fallback_never_fabricates(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path)

    resp = client.post(
        "/api/ocr/analyze",
        files={"file": ("mystery.png", TINY_PNG, "image/png")},
        data={"target_type": "reagent_label"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "manual_fallback"
    assert body["model"] is None
    assert body["committed"] is False
    assert body["warning"] is not None
    assert "manual entry" in body["warning"].lower()
    # Strictly no fabricated values
    assert body["data"]["name"] is None
    assert body["data"]["cas"] is None
    assert body["data"]["lot"] is None
    assert body["data"]["qty"] is None
    assert body["field_confidence"] == {}


def test_ocr_confirm_writes_db_and_enforces_workspace_isolation(tmp_path: Path) -> None:
    client, _ = _build_client(tmp_path, auth_mode="multi")

    # Unauthenticated confirm is rejected in multi-user mode
    unauth = client.post("/api/ocr/confirm", json={"name": "Kanamycin"})
    assert unauth.status_code == 401

    reg_a = client.post(
        "/api/auth/register",
        json={
            "email": "alice@plantlab.org",
            "password": "password123",
            "display_name": "Alice",
            "workspace_name": "Alice Lab",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.json()["access_token"]
    ws_a = reg_a.json()["workspace"]["id"]

    reg_b = client.post(
        "/api/auth/register",
        json={
            "email": "bob@plantlab.org",
            "password": "password456",
            "display_name": "Bob",
            "workspace_name": "Bob Lab",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]

    confirm = client.post(
        "/api/ocr/confirm",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "name": "Kanamycin Sulfate",
            "cas": "25389-94-0",
            "lot": "K-8821",
            "concentration": "50 mg/mL",
            "qty": 10,
            "unit": "mL",
            "storage_temp": "-20C",
            "expiry": "2027-11",
            "hazard_notes": "Antibiotic stock",
            "provider": "openai_compat_vision",
        },
    )
    assert confirm.status_code == 201
    body = confirm.json()
    assert body["committed"] is True
    assert body["reagent"]["workspace_id"] == ws_a
    assert body["reagent"]["name"] == "Kanamycin Sulfate"
    assert body["reagent"]["storage_location"] == "-20C"
    assert body["reagent"]["expiry_date"] == "2027-11"
    assert "K-8821" in (body["reagent"]["notes"] or "")

    # Alice sees her reagent; Bob sees none; Bob cannot access Alice's workspace
    alice_list = client.get(
        "/api/planning/reagents", headers={"Authorization": f"Bearer {token_a}"}
    )
    assert len(alice_list.json()) == 1

    bob_list = client.get(
        "/api/planning/reagents", headers={"Authorization": f"Bearer {token_b}"}
    )
    assert bob_list.json() == []

    cross = client.post(
        "/api/ocr/confirm",
        headers={"Authorization": f"Bearer {token_b}", "X-Workspace-Id": ws_a},
        json={"name": "Unauthorized Reagent"},
    )
    assert cross.status_code == 403


def test_scanned_pdf_ocr_fallback_in_reader(tmp_path: Path, monkeypatch: Any) -> None:
    blank_pdf = _make_blank_pdf()

    # 1. Without vision OCR configured, blank scanned PDF returns honest 422
    client_no_ocr, _ = _build_client(tmp_path / "no_ocr")
    fail_resp = client_no_ocr.post(
        "/api/papers/read/pdf",
        files={"file": ("scanned.pdf", blank_pdf, "application/pdf")},
        data={"title": "Scanned Paper"},
    )
    assert fail_resp.status_code == 422
    assert "vision ocr" in fail_resp.json()["detail"].lower()

    # 2. With vision OCR configured, scanned PDF invokes OCR fallback and builds 6-slot card
    client_ocr, _ = _build_client(
        tmp_path / "with_ocr",
        vision_base_url="https://vision.example.local/v1",
        llm_api_key="sk-ocr-test",
    )

    def fake_post(url: str, **kwargs: Any) -> _MockResponse:
        page_text = (
            "How AT3G54320 controls seed germination in Arabidopsis thaliana using CRISPR-Cas9 "
            "and RNA-seq. We show that AT3G54320 activates ABA signaling."
        )
        return _MockResponse(
            200,
            {"choices": [{"message": {"content": json.dumps({"markdown": page_text})}}]},
        )

    monkeypatch.setattr(ocr_vision.httpx, "Client", _make_mock_httpx_client(post_handler=fake_post))

    ok_resp = client_ocr.post(
        "/api/papers/read/pdf",
        files={"file": ("scanned.pdf", blank_pdf, "application/pdf")},
        data={"title": "Scanned Seed Paper", "retain_pdf": "false"},
    )
    assert ok_resp.status_code == 201
    card = ok_resp.json()
    assert any(g["gene_id"] == "AT3G54320" for g in card["detected_gene_ids"])
    assert card["retain_pdf"] is False


def test_zotero_status_unreachable_and_local_host_guard(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, _ = _build_client(tmp_path)

    def fake_get_unreachable(url: str, **kwargs: Any) -> Any:
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(
        zotero.httpx, "Client", _make_mock_httpx_client(get_handler=fake_get_unreachable)
    )

    st = client.get("/api/integrations/zotero/status")
    assert st.status_code == 200
    body = st.json()
    assert body["status"] == "zotero_unreachable"
    assert body["reachable"] is False
    assert body["setup_note"] is not None
    assert "23119" in body["setup_note"]

    # Non-local Zotero URL is rejected to prevent SSRF
    bad_host = client.get(
        "/api/integrations/zotero/status",
        params={"zotero_url": "https://evil.example.com/api/users/0"},
    )
    assert bad_host.status_code == 422


def test_zotero_mocked_list_and_import_respects_retain_pdf_false(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, upload_dir = _build_client(tmp_path)
    sample_pdf = _make_minimal_pdf(
        "We investigated Os03g0100100 drought tolerance in Oryza sativa using ChIP-seq and RT-qPCR."
    )

    collections_payload = [
        {"key": "COL01", "data": {"key": "COL01", "name": "Rice Stress"}, "meta": {"numItems": 1}}
    ]
    item_payload = {
        "key": "ITEM01",
        "data": {
            "key": "ITEM01",
            "itemType": "journalArticle",
            "title": "Drought signaling of Os03g0100100 in Oryza sativa",
            "DOI": "10.1093/plcell/zot001",
            "publicationTitle": "The Plant Cell",
            "date": "2026-11-10",
            "abstractNote": "How Os03g0100100 regulates drought tolerance in rice.",
            "creators": [{"firstName": "Mei", "lastName": "Zhou"}],
        },
    }
    att_payload = {
        "key": "ATT01",
        "data": {
            "key": "ATT01",
            "itemType": "attachment",
            "parentItem": "ITEM01",
            "contentType": "application/pdf",
            "filename": "rice_drought.pdf",
        },
    }

    def fake_get(url: str, **kwargs: Any) -> _MockResponse:
        if url.endswith("/collections"):
            return _MockResponse(200, collections_payload)
        if url.endswith("/items/top"):
            return _MockResponse(200, [item_payload])
        if url.endswith("/items") and kwargs.get("params", {}).get("itemType") == "attachment":
            return _MockResponse(200, [att_payload])
        if url.endswith("/items/ITEM01"):
            return _MockResponse(200, item_payload)
        if url.endswith("/items/ITEM01/children"):
            return _MockResponse(200, [att_payload])
        if url.endswith("/items/ATT01/file"):
            return _MockResponse(200, content=sample_pdf)
        return _MockResponse(404, {"detail": "not found"})

    monkeypatch.setattr(zotero.httpx, "Client", _make_mock_httpx_client(get_handler=fake_get))

    st = client.get("/api/integrations/zotero/status")
    assert st.status_code == 200
    assert st.json()["status"] == "connected"
    assert st.json()["collections_count"] == 1

    listed = client.get("/api/integrations/zotero/items")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert listed.json()["items"][0]["pdf_attachments"][0]["key"] == "ATT01"

    # Import with opt-in local PDF and default retain_pdf=False -> parses PDF, does not persist PDF file
    imported = client.post(
        "/api/integrations/zotero/import",
        json={"item_key": "ITEM01", "include_pdf": True},
    )
    assert imported.status_code == 201
    imp_body = imported.json()
    assert imp_body["used_local_pdf"] is True
    assert imp_body["card"]["retain_pdf"] is False
    assert imp_body["card"]["retained_filename"] is None
    assert any(g["gene_id"] == "Os03g0100100" for g in imp_body["card"]["detected_gene_ids"])
    assert not upload_dir.exists() or list(upload_dir.rglob("*.pdf")) == []


def test_clip_endpoint_auth_validation_and_upsert(tmp_path: Path, monkeypatch: Any) -> None:
    client, upload_dir = _build_client(tmp_path, auth_mode="multi")

    # Never allow outbound network calls from /api/integrations/clip (e.g., via zotero/ocr services)
    monkeypatch.setattr(zotero.httpx, "Client", _make_mock_httpx_client())
    monkeypatch.setattr(ocr_vision.httpx, "Client", _make_mock_httpx_client())

    # 1. Auth required in multi-user mode
    unauth = client.post("/api/integrations/clip", json={"title": "Unauth Paper"})
    assert unauth.status_code == 401

    reg = client.post(
        "/api/auth/register",
        json={
            "email": "clipper@plantlab.org",
            "password": "password123",
            "display_name": "Clipper User",
            "workspace_name": "Clipper Lab",
        },
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Invalid URL scheme rejected
    bad_url = client.post(
        "/api/integrations/clip",
        headers=headers,
        json={"title": "Bad URL", "url": "javascript:alert(1)"},
    )
    assert bad_url.status_code == 422

    # 3. Invalid pdf_base64 rejected
    bad_b64 = client.post(
        "/api/integrations/clip",
        headers=headers,
        json={"title": "Bad PDF", "pdf_base64": "%%%not-base64%%%"},
    )
    assert bad_b64.status_code == 422

    # 4. First clip creates private card (default retain_pdf=False)
    sample_pdf_b64 = base64.b64encode(
        _make_minimal_pdf("AT1G01010 interacts with nuclear factors in Arabidopsis thaliana via BiFC.")
    ).decode("ascii")

    created = client.post(
        "/api/integrations/clip",
        headers=headers,
        json={
            "title": "Nuclear role of AT1G01010",
            "doi": "https://doi.org/10.1093/plcell/clip01",
            "url": "https://academic.oup.com/plcell/article/clip01",
            "authors": ["A. Lin", "B. Wu"],
            "abstract": "We investigated AT1G01010 in Arabidopsis thaliana.",
            "pdf_base64": sample_pdf_b64,
            "pdf_filename": "clip01.pdf",
        },
    )
    assert created.status_code == 201
    c_body = created.json()
    assert c_body["action"] == "created"
    assert c_body["used_pdf"] is True
    assert c_body["card"]["doi"] == "10.1093/plcell/clip01"
    assert c_body["card"]["retain_pdf"] is False
    assert any(g["gene_id"] == "AT1G01010" for g in c_body["card"]["detected_gene_ids"])
    assert not upload_dir.exists() or list(upload_dir.rglob("*.pdf")) == []

    # 5. Re-clipping same DOI with additional highlighted text updates existing card instead of duplicating
    updated = client.post(
        "/api/integrations/clip",
        headers=headers,
        json={
            "title": "Nuclear role of AT1G01010 (updated)",
            "doi": "10.1093/plcell/clip01",
            "selected_text": "Using CRISPR-Cas9 and Co-IP we confirmed AT2G22540 co-regulation.",
        },
    )
    assert updated.status_code == 200
    u_body = updated.json()
    assert u_body["action"] == "updated"
    assert u_body["card"]["id"] == c_body["card"]["id"]
    assert any(g["gene_id"] == "AT2G22540" for g in u_body["card"]["detected_gene_ids"])

    cards = client.get("/api/papers/cards", headers=headers)
    assert len(cards.json()) == 1
