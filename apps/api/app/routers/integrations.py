"""Integrations router: Vision OCR endpoints, Zotero Local API bridge, and Browser Clipper intake."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.config import Settings
from app.db import get_db
from app.models import InventoryReagent, PaperCard
from app.routers.papers import _card_out
from app.routers.planning import _reagent_out
from app.schemas import PaperCardOut, ReagentOut
from app.services.institution import validate_http_url
from app.services.ocr_vision import (
    OcrProvider,
    OcrTargetType,
    VisionOverride,
    analyze_vision_ocr,
)
from app.services.reader import (
    LlmOverride,
    extract_text_from_pdf_bytes,
    generate_6slot_card,
    maybe_store_private_pdf,
)
from app.services.zotero import (
    ZOTERO_SETUP_NOTE,
    check_zotero_status,
    fetch_zotero_item_for_import,
    list_zotero_items,
    normalize_zotero_base_url,
)

router = APIRouter(prefix="/api", tags=["integrations"])

MAX_OCR_FILE_BYTES = 15 * 1024 * 1024
MAX_CLIP_PDF_BYTES = 25 * 1024 * 1024


# --- Schemas scoped to integrations router ---


class OcrAnalyzeResponse(BaseModel):
    target_type: OcrTargetType
    provider: OcrProvider
    model: str | None = None
    committed: bool = False
    filename: str | None = None
    warning: str | None = None
    data: dict[str, Any]
    field_confidence: dict[str, float] = Field(default_factory=dict)


class OcrConfirmReagentRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    cas: str | None = Field(default=None, max_length=120)
    lot: str | None = Field(default=None, max_length=120)
    concentration: str | None = Field(default=None, max_length=120)
    qty: float | None = None
    unit: str | None = Field(default=None, max_length=64)
    storage_temp: str | None = Field(default=None, max_length=120)
    expiry: str | None = Field(default=None, max_length=32)
    hazard_notes: str | None = None
    vendor: str | None = Field(default=None, max_length=120)
    catalog_number: str | None = Field(default=None, max_length=120)
    notes: str | None = None
    provider: str | None = Field(default=None, max_length=64)


class OcrConfirmReagentResponse(BaseModel):
    committed: bool = True
    reagent: ReagentOut


class ZoteroCollectionOut(BaseModel):
    key: str
    name: str
    num_items: int = 0


class ZoteroAttachmentOut(BaseModel):
    key: str
    parent_key: str | None = None
    filename: str
    content_type: str
    file_url: str


class ZoteroItemOut(BaseModel):
    key: str
    item_type: str
    title: str
    authors: list[str] = Field(default_factory=list)
    doi: str | None = None
    url: str | None = None
    abstract: str | None = None
    venue: str | None = None
    date: str | None = None
    pdf_attachments: list[ZoteroAttachmentOut] = Field(default_factory=list)


class ZoteroStatusResponse(BaseModel):
    status: Literal["connected", "zotero_unreachable"]
    reachable: bool
    base_url: str
    collections_count: int = 0
    collections: list[ZoteroCollectionOut] = Field(default_factory=list)
    setup_note: str | None = None
    error: str | None = None


class ZoteroItemsResponse(BaseModel):
    status: Literal["connected", "zotero_unreachable"]
    reachable: bool
    base_url: str
    collections: list[ZoteroCollectionOut] = Field(default_factory=list)
    items: list[ZoteroItemOut] = Field(default_factory=list)
    setup_note: str | None = None
    error: str | None = None


class ZoteroImportRequest(BaseModel):
    item_key: str = Field(..., min_length=1, max_length=64)
    attachment_key: str | None = Field(default=None, max_length=64)
    include_pdf: bool = False
    retain_pdf: bool = False
    zotero_url: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    vision_base_url: str | None = None
    vision_model: str | None = None
    ollama_vision_model: str | None = None


class ZoteroImportResponse(BaseModel):
    status: Literal["imported"] = "imported"
    item_key: str
    used_local_pdf: bool
    card: PaperCardOut


class ClipPaperRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=1000)
    doi: str | None = Field(default=None, max_length=255)
    url: str | None = Field(default=None, max_length=2000)
    authors: list[str] = Field(default_factory=list)
    abstract: str | None = None
    selected_text: str | None = None
    pdf_base64: str | None = None
    pdf_filename: str | None = Field(default=None, max_length=255)
    retain_pdf: bool = False
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    vision_base_url: str | None = None
    vision_model: str | None = None
    ollama_vision_model: str | None = None


class ClipPaperResponse(BaseModel):
    action: Literal["created", "updated"]
    used_pdf: bool
    card: PaperCardOut


# --- Helpers ---


def _normalize_doi(raw_doi: str | None) -> str | None:
    if not raw_doi:
        return None
    cleaned = raw_doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:", "DOI:"):
        if cleaned.lower().startswith(prefix.lower()):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned or None


def _compose_reagent_notes(payload: OcrConfirmReagentRequest) -> str | None:
    parts: list[str] = []
    if payload.cas and payload.cas.strip():
        parts.append(f"CAS: {payload.cas.strip()}")
    if payload.lot and payload.lot.strip():
        parts.append(f"Lot: {payload.lot.strip()}")
    if payload.concentration and payload.concentration.strip():
        parts.append(f"Conc: {payload.concentration.strip()}")
    if payload.hazard_notes and payload.hazard_notes.strip():
        parts.append(f"Hazard: {payload.hazard_notes.strip()}")
    if payload.notes and payload.notes.strip():
        parts.append(payload.notes.strip())
    if payload.provider and payload.provider.strip():
        parts.append(f"OCR: {payload.provider.strip()}")
    return " | ".join(parts) if parts else None


def _decode_pdf_base64(encoded: str) -> bytes:
    cleaned = encoded.strip()
    if "," in cleaned and cleaned.lower().startswith("data:"):
        cleaned = cleaned.split(",", 1)[1].strip()
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid base64 encoding in pdf_base64",
        ) from exc
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Decoded pdf_base64 is empty",
        )
    if len(raw) > MAX_CLIP_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Decoded PDF exceeds 25 MB limit",
        )
    return raw


def _upsert_paper_card(
    db: Session,
    *,
    workspace_id: str,
    title: str,
    doi: str | None,
    paper_id: str | None,
    extracted: dict[str, Any],
    retain_pdf: bool,
    retained_filename: str | None,
) -> tuple[PaperCard, Literal["created", "updated"]]:
    existing: PaperCard | None = None
    if doi:
        existing = db.scalar(
            select(PaperCard).where(
                PaperCard.workspace_id == workspace_id,
                func.lower(PaperCard.doi) == doi.lower(),
            )
        )

    if existing is not None:
        existing.title = title
        existing.doi = doi
        if paper_id:
            existing.paper_id = paper_id
        existing.research_question = extracted["research_question"]
        existing.model_and_materials = extracted["model_and_materials"]
        existing.core_methods = extracted["core_methods"]
        existing.key_findings = extracted["key_findings"]
        existing.reusable_methods_json = json.dumps(
            extracted["reusable_methods"], ensure_ascii=False
        )
        existing.caveats_and_gaps = extracted["caveats_and_gaps"]
        existing.detected_gene_ids_json = json.dumps(
            extracted["detected_gene_ids"], ensure_ascii=False
        )
        existing.extractor_mode = extracted["extractor_mode"]
        if retain_pdf and retained_filename:
            existing.retain_pdf = True
            existing.retained_filename = retained_filename
        db.commit()
        db.refresh(existing)
        return existing, "updated"

    card = PaperCard(
        workspace_id=workspace_id,
        paper_id=paper_id,
        title=title,
        doi=doi,
        research_question=extracted["research_question"],
        model_and_materials=extracted["model_and_materials"],
        core_methods=extracted["core_methods"],
        key_findings=extracted["key_findings"],
        reusable_methods_json=json.dumps(extracted["reusable_methods"], ensure_ascii=False),
        caveats_and_gaps=extracted["caveats_and_gaps"],
        detected_gene_ids_json=json.dumps(extracted["detected_gene_ids"], ensure_ascii=False),
        extractor_mode=extracted["extractor_mode"],
        retain_pdf=bool(retain_pdf and retained_filename is not None),
        retained_filename=retained_filename,
    )
    db.add(card)
    db.commit()
    db.refresh(card)
    return card, "created"


# --- Vision OCR Endpoints ---


@router.post("/ocr/analyze", response_model=OcrAnalyzeResponse)
async def ocr_analyze_upload(
    request: Request,
    file: UploadFile = File(...),
    target_type: OcrTargetType = Form(default="reagent_label"),
    vision_base_url: str | None = Form(default=None),
    llm_base_url: str | None = Form(default=None),
    llm_api_key: str | None = Form(default=None),
    vision_model: str | None = Form(default=None),
    ollama_base_url: str | None = Form(default=None),
    ollama_vision_model: str | None = Form(default=None),
    ctx: AuthContext = Depends(get_auth_context),
) -> OcrAnalyzeResponse:
    """Analyze an uploaded label image / readout / scanned PDF page without writing to the DB."""
    _ = ctx
    settings: Settings = request.app.state.settings
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty upload file")
    if len(file_bytes) > MAX_OCR_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 15 MB OCR upload limit",
        )

    override = VisionOverride(
        vision_base_url=vision_base_url,
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        vision_model=vision_model,
        ollama_base_url=ollama_base_url,
        ollama_vision_model=ollama_vision_model,
    )
    result = analyze_vision_ocr(
        file_bytes=file_bytes,
        target_type=target_type,
        settings=settings,
        filename=file.filename,
        content_type=file.content_type,
        override=override,
    )
    return OcrAnalyzeResponse(**result)


@router.post(
    "/ocr/confirm",
    response_model=OcrConfirmReagentResponse,
    status_code=status.HTTP_201_CREATED,
)
def ocr_confirm_reagent(
    payload: OcrConfirmReagentRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> OcrConfirmReagentResponse:
    """Commit user-confirmed reagent fields into inventory_reagents with workspace isolation."""
    catalog = (payload.catalog_number or "").strip() or (
        (payload.cas or "").strip() if payload.cas else None
    )
    reagent = InventoryReagent(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        catalog_number=catalog,
        vendor=payload.vendor.strip() if payload.vendor else None,
        quantity=payload.qty,
        unit=payload.unit.strip() if payload.unit else None,
        storage_location=payload.storage_temp.strip() if payload.storage_temp else None,
        expiry_date=payload.expiry.strip() if payload.expiry else None,
        notes=_compose_reagent_notes(payload),
    )
    db.add(reagent)
    db.commit()
    db.refresh(reagent)
    return OcrConfirmReagentResponse(committed=True, reagent=_reagent_out(reagent))


# --- Zotero Local API Bridge Endpoints ---


@router.get("/integrations/zotero/status", response_model=ZoteroStatusResponse)
def zotero_status(
    request: Request,
    zotero_url: str | None = None,
    ctx: AuthContext = Depends(get_auth_context),
) -> ZoteroStatusResponse:
    _ = ctx
    settings: Settings = request.app.state.settings
    try:
        base_url = normalize_zotero_base_url(zotero_url, settings.zotero_local_api_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return ZoteroStatusResponse(**check_zotero_status(base_url))


@router.get("/integrations/zotero/items", response_model=ZoteroItemsResponse)
def zotero_items(
    request: Request,
    collection_key: str | None = None,
    q: str | None = None,
    limit: int = 25,
    zotero_url: str | None = None,
    ctx: AuthContext = Depends(get_auth_context),
) -> ZoteroItemsResponse:
    _ = ctx
    settings: Settings = request.app.state.settings
    try:
        base_url = normalize_zotero_base_url(zotero_url, settings.zotero_local_api_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return ZoteroItemsResponse(
        **list_zotero_items(
            base_url,
            collection_key=collection_key,
            q=q,
            limit=limit,
        )
    )


@router.post(
    "/integrations/zotero/import",
    response_model=ZoteroImportResponse,
    status_code=status.HTTP_201_CREATED,
)
def zotero_import_item(
    payload: ZoteroImportRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ZoteroImportResponse:
    settings: Settings = request.app.state.settings
    try:
        base_url = normalize_zotero_base_url(payload.zotero_url, settings.zotero_local_api_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    try:
        fetched = fetch_zotero_item_for_import(
            base_url,
            payload.item_key.strip(),
            attachment_key=payload.attachment_key,
            include_pdf=payload.include_pdf,
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Zotero item not found in local library",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"zotero_unreachable: {ZOTERO_SETUP_NOTE}",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"zotero_unreachable: {ZOTERO_SETUP_NOTE}",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    item = fetched["item"]
    pdf_bytes: bytes | None = fetched["pdf_bytes"]
    pdf_filename: str | None = fetched["pdf_filename"]

    override = LlmOverride(
        llm_base_url=payload.llm_base_url,
        llm_api_key=payload.llm_api_key,
        llm_model=payload.llm_model,
        ollama_base_url=payload.ollama_base_url,
        ollama_model=payload.ollama_model,
        vision_base_url=payload.vision_base_url,
        vision_model=payload.vision_model,
        ollama_vision_model=payload.ollama_vision_model,
    )

    text_parts: list[str] = []
    used_local_pdf = False
    retained_filename: str | None = None

    if pdf_bytes:
        try:
            pdf_text = extract_text_from_pdf_bytes(
                pdf_bytes,
                settings=settings,
                override=override,
                enable_ocr_fallback=True,
            )
            if pdf_text:
                text_parts.append(pdf_text)
                used_local_pdf = True
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unable to parse local Zotero PDF attachment: {exc}",
            ) from exc

        retained_filename = maybe_store_private_pdf(
            pdf_bytes=pdf_bytes,
            original_filename=pdf_filename,
            workspace_id=ctx.workspace.id,
            retain_pdf=payload.retain_pdf,
            private_upload_dir=settings.private_upload_dir,
        )

    if item.get("abstract"):
        text_parts.append(f"Abstract:\n{item['abstract']}")
    meta_bits: list[str] = []
    if item.get("authors"):
        meta_bits.append("Authors: " + ", ".join(item["authors"]))
    if item.get("venue"):
        meta_bits.append(f"Venue: {item['venue']}")
    if item.get("date"):
        meta_bits.append(f"Date: {item['date']}")
    if meta_bits:
        text_parts.append(" | ".join(meta_bits))

    combined_text = "\n\n".join(text_parts).strip() or item["title"]
    doi = _normalize_doi(item.get("doi"))
    extracted = generate_6slot_card(item["title"], combined_text, settings, override)

    card, _ = _upsert_paper_card(
        db,
        workspace_id=ctx.workspace.id,
        title=item["title"],
        doi=doi,
        paper_id=f"zotero:{item['key']}",
        extracted=extracted,
        retain_pdf=payload.retain_pdf,
        retained_filename=retained_filename,
    )
    return ZoteroImportResponse(
        status="imported",
        item_key=item["key"],
        used_local_pdf=used_local_pdf,
        card=_card_out(card),
    )


# --- Authenticated Browser Clipper Intake ---


@router.post("/integrations/clip", response_model=ClipPaperResponse)
def clip_from_browser_extension(
    payload: ClipPaperRequest,
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ClipPaperResponse:
    """Ingest metadata + user-selected text or user-supplied PDF from the browser clipper.

    Strictly passive: never fetches remote URLs or bypasses publisher paywalls.
    """
    settings: Settings = request.app.state.settings
    try:
        validated_url = validate_http_url(payload.url, "url")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    override = LlmOverride(
        llm_base_url=payload.llm_base_url,
        llm_api_key=payload.llm_api_key,
        llm_model=payload.llm_model,
        ollama_base_url=payload.ollama_base_url,
        ollama_model=payload.ollama_model,
        vision_base_url=payload.vision_base_url,
        vision_model=payload.vision_model,
        ollama_vision_model=payload.ollama_vision_model,
    )

    text_parts: list[str] = []
    used_pdf = False
    retained_filename: str | None = None

    if payload.pdf_base64:
        pdf_bytes = _decode_pdf_base64(payload.pdf_base64)
        try:
            pdf_text = extract_text_from_pdf_bytes(
                pdf_bytes,
                settings=settings,
                override=override,
                enable_ocr_fallback=True,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unable to parse clipped PDF: {exc}",
            ) from exc
        if pdf_text:
            text_parts.append(pdf_text)
            used_pdf = True
        retained_filename = maybe_store_private_pdf(
            pdf_bytes=pdf_bytes,
            original_filename=payload.pdf_filename or "clipped.pdf",
            workspace_id=ctx.workspace.id,
            retain_pdf=payload.retain_pdf,
            private_upload_dir=settings.private_upload_dir,
        )

    if payload.selected_text and payload.selected_text.strip():
        text_parts.append(f"Selected excerpt:\n{payload.selected_text.strip()}")
    if payload.abstract and payload.abstract.strip():
        text_parts.append(f"Abstract:\n{payload.abstract.strip()}")

    meta_bits: list[str] = []
    if payload.authors:
        cleaned_authors = [a.strip() for a in payload.authors if a and a.strip()]
        if cleaned_authors:
            meta_bits.append("Authors: " + ", ".join(cleaned_authors))
    if validated_url:
        meta_bits.append(f"Source URL: {validated_url}")
    if meta_bits:
        text_parts.append(" | ".join(meta_bits))

    combined_text = "\n\n".join(text_parts).strip() or payload.title.strip()
    doi = _normalize_doi(payload.doi)
    extracted = generate_6slot_card(payload.title.strip(), combined_text, settings, override)

    card, action = _upsert_paper_card(
        db,
        workspace_id=ctx.workspace.id,
        title=payload.title.strip(),
        doi=doi,
        paper_id=f"clip:{doi}" if doi else None,
        extracted=extracted,
        retain_pdf=payload.retain_pdf,
        retained_filename=retained_filename,
    )
    response.status_code = (
        status.HTTP_201_CREATED if action == "created" else status.HTTP_200_OK
    )
    return ClipPaperResponse(
        action=action,
        used_pdf=used_pdf,
        card=_card_out(card),
    )
