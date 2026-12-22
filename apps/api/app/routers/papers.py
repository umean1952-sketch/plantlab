"""Daily digest discovery and deep reading (6-slot card) endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, ensure_default_institution_profile, get_auth_context
from app.config import Settings
from app.db import get_db
from app.models import PaperCard, ResearchTopic
from app.schemas import DigestResponse, GeneLinkOut, PaperCardOut, PaperReadTextRequest
from app.services.digest import query_digest
from app.services.reader import (
    LlmOverride,
    extract_text_from_pdf_bytes,
    generate_6slot_card,
    maybe_store_private_pdf,
)

router = APIRouter(prefix="/api/papers", tags=["papers"])


def _card_out(card: PaperCard) -> PaperCardOut:
    raw_genes = json.loads(card.detected_gene_ids_json or "[]")
    return PaperCardOut(
        id=card.id,
        workspace_id=card.workspace_id,
        paper_id=card.paper_id,
        title=card.title,
        doi=card.doi,
        research_question=card.research_question,
        model_and_materials=card.model_and_materials,
        core_methods=card.core_methods,
        key_findings=card.key_findings,
        reusable_methods=json.loads(card.reusable_methods_json or "[]"),
        caveats_and_gaps=card.caveats_and_gaps,
        detected_gene_ids=[GeneLinkOut(**g) for g in raw_genes],
        extractor_mode=card.extractor_mode,  # type: ignore[arg-type]
        retain_pdf=card.retain_pdf,
        retained_filename=card.retained_filename,
        created_at=card.created_at,
    )


@router.get("/digest", response_model=DigestResponse)
def get_daily_digest(
    request: Request,
    species: str | None = None,
    method: str | None = None,
    gene_id: str | None = None,
    oa_only: bool = False,
    q: str | None = None,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DigestResponse:
    settings: Settings = request.app.state.settings
    profile = ensure_default_institution_profile(db, ctx.workspace.id)
    topics = db.scalars(
        select(ResearchTopic).where(ResearchTopic.workspace_id == ctx.workspace.id)
    ).all()
    return query_digest(
        index_path=settings.digest_index_path,
        profile=profile,
        topics=list(topics),
        species=species,
        method=method,
        gene_id=gene_id,
        oa_only=oa_only,
        q=q,
    )


@router.post("/read/text", response_model=PaperCardOut, status_code=status.HTTP_201_CREATED)
def read_paper_text(
    payload: PaperReadTextRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaperCardOut:
    settings: Settings = request.app.state.settings
    override = LlmOverride(
        llm_base_url=payload.llm_base_url,
        llm_api_key=payload.llm_api_key,
        llm_model=payload.llm_model,
        ollama_base_url=payload.ollama_base_url,
        ollama_model=payload.ollama_model,
    )
    extracted = generate_6slot_card(payload.title, payload.text, settings, override)
    card = PaperCard(
        workspace_id=ctx.workspace.id,
        paper_id=payload.paper_id,
        title=payload.title.strip(),
        doi=payload.doi.strip() if payload.doi else None,
        research_question=extracted["research_question"],
        model_and_materials=extracted["model_and_materials"],
        core_methods=extracted["core_methods"],
        key_findings=extracted["key_findings"],
        reusable_methods_json=json.dumps(extracted["reusable_methods"], ensure_ascii=False),
        caveats_and_gaps=extracted["caveats_and_gaps"],
        detected_gene_ids_json=json.dumps(extracted["detected_gene_ids"], ensure_ascii=False),
        extractor_mode=extracted["extractor_mode"],
        retain_pdf=False,
        retained_filename=None,
    )
    db.add(card)
    db.commit()
    db.refresh(card)
    return _card_out(card)


@router.post("/read/pdf", response_model=PaperCardOut, status_code=status.HTTP_201_CREATED)
async def read_paper_pdf(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    doi: str | None = Form(default=None),
    paper_id: str | None = Form(default=None),
    retain_pdf: bool = Form(default=False),
    llm_base_url: str | None = Form(default=None),
    llm_api_key: str | None = Form(default=None),
    llm_model: str | None = Form(default=None),
    ollama_base_url: str | None = Form(default=None),
    ollama_model: str | None = Form(default=None),
    vision_base_url: str | None = Form(default=None),
    vision_model: str | None = Form(default=None),
    ollama_vision_model: str | None = Form(default=None),
    enable_ocr_fallback: bool = Form(default=True),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaperCardOut:
    settings: Settings = request.app.state.settings
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty PDF file")
    if len(pdf_bytes) > 25 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="PDF file exceeds 25 MB limit",
        )

    override = LlmOverride(
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        vision_base_url=vision_base_url,
        vision_model=vision_model,
        ollama_vision_model=ollama_vision_model,
    )

    try:
        extracted_text = extract_text_from_pdf_bytes(
            pdf_bytes,
            settings=settings,
            override=override,
            enable_ocr_fallback=enable_ocr_fallback,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unable to parse PDF: {exc}",
        ) from exc

    if not extracted_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No selectable text extracted from PDF; configure a Vision OCR endpoint (VISION_BASE_URL or OLLAMA_BASE_URL) to process scanned image PDFs",
        )

    resolved_title = (title or "").strip() or (file.filename or "Uploaded Paper").rsplit(".", 1)[0]
    retained_filename = maybe_store_private_pdf(
        pdf_bytes=pdf_bytes,
        original_filename=file.filename,
        workspace_id=ctx.workspace.id,
        retain_pdf=retain_pdf,
        private_upload_dir=settings.private_upload_dir,
    )

    extracted = generate_6slot_card(resolved_title, extracted_text, settings, override)

    card = PaperCard(
        workspace_id=ctx.workspace.id,
        paper_id=paper_id,
        title=resolved_title,
        doi=doi.strip() if doi else None,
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
    return _card_out(card)


@router.get("/cards", response_model=list[PaperCardOut])
def list_paper_cards(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[PaperCardOut]:
    rows = db.scalars(
        select(PaperCard)
        .where(PaperCard.workspace_id == ctx.workspace.id)
        .order_by(PaperCard.created_at.desc())
    ).all()
    return [_card_out(r) for r in rows]


@router.get("/cards/{card_id}", response_model=PaperCardOut)
def get_paper_card(
    card_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaperCardOut:
    card = db.scalar(
        select(PaperCard).where(
            PaperCard.id == card_id, PaperCard.workspace_id == ctx.workspace.id
        )
    )
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper card not found")
    return _card_out(card)


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper_card(
    card_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    card = db.scalar(
        select(PaperCard).where(
            PaperCard.id == card_id, PaperCard.workspace_id == ctx.workspace.id
        )
    )
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper card not found")
    db.delete(card)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
