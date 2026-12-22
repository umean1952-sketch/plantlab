"""Experiment planning endpoints: protocols, reagents, instruments, OCR staging, and weekly runs."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthContext, get_auth_context
from app.db import get_db
from app.models import (
    ExperimentRun,
    Instrument,
    InventoryReagent,
    Protocol,
    ProtocolStep,
)
from app.schemas import (
    ExperimentRunIn,
    ExperimentRunOut,
    InstrumentIn,
    InstrumentOut,
    OcrConfirmRequest,
    OcrConfirmResponse,
    OcrPreviewRequest,
    OcrPreviewResponse,
    ProtocolCreateIn,
    ProtocolFromMethodsIn,
    ProtocolOut,
    ProtocolStepOut,
    ReagentIn,
    ReagentOut,
    SlotSuggestionRequest,
    SlotSuggestionResponse,
)
from app.services.planner import (
    find_instrument_clashes,
    methods_to_protocol_steps,
    parse_ocr_preview,
    suggest_next_non_clashing_slot,
)

router = APIRouter(prefix="/api/planning", tags=["planning"])


def _protocol_out(proto: Protocol) -> ProtocolOut:
    return ProtocolOut(
        id=proto.id,
        workspace_id=proto.workspace_id,
        title=proto.title,
        source_card_id=proto.source_card_id,
        summary=proto.summary,
        steps=[
            ProtocolStepOut(
                id=s.id,
                step_order=s.step_order,
                title=s.title,
                description=s.description,
                duration_minutes=s.duration_minutes,
                instrument_category=s.instrument_category,
                reagents_needed=json.loads(s.reagents_needed_json or "[]"),
            )
            for s in sorted(proto.steps, key=lambda x: x.step_order)
        ],
        created_at=proto.created_at,
    )


def _reagent_out(r: InventoryReagent) -> ReagentOut:
    return ReagentOut(
        id=r.id,
        workspace_id=r.workspace_id,
        name=r.name,
        catalog_number=r.catalog_number,
        vendor=r.vendor,
        quantity=r.quantity,
        unit=r.unit,
        storage_location=r.storage_location,
        expiry_date=r.expiry_date,
        notes=r.notes,
        created_at=r.created_at,
    )


def _instrument_out(inst: Instrument) -> InstrumentOut:
    return InstrumentOut(
        id=inst.id,
        workspace_id=inst.workspace_id,
        name=inst.name,
        category=inst.category,
        location=inst.location,
        booking_slot_minutes=inst.booking_slot_minutes,
        notes=inst.notes,
        created_at=inst.created_at,
    )


# --- Protocols ---


@router.get("/protocols", response_model=list[ProtocolOut])
def list_protocols(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ProtocolOut]:
    rows = db.scalars(
        select(Protocol)
        .options(selectinload(Protocol.steps))
        .where(Protocol.workspace_id == ctx.workspace.id)
        .order_by(Protocol.created_at.desc())
    ).all()
    return [_protocol_out(p) for p in rows]


@router.post("/protocols", response_model=ProtocolOut, status_code=status.HTTP_201_CREATED)
def create_protocol(
    payload: ProtocolCreateIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProtocolOut:
    proto = Protocol(
        workspace_id=ctx.workspace.id,
        title=payload.title.strip(),
        source_card_id=payload.source_card_id,
        summary=payload.summary,
    )
    for step in payload.steps:
        proto.steps.append(
            ProtocolStep(
                step_order=step.step_order,
                title=step.title.strip(),
                description=step.description,
                duration_minutes=step.duration_minutes,
                instrument_category=step.instrument_category,
                reagents_needed_json=json.dumps(step.reagents_needed, ensure_ascii=False),
            )
        )
    db.add(proto)
    db.commit()
    db.refresh(proto)
    return _protocol_out(proto)


@router.post(
    "/protocols/from-methods",
    response_model=ProtocolOut,
    status_code=status.HTTP_201_CREATED,
)
def create_protocol_from_methods(
    payload: ProtocolFromMethodsIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProtocolOut:
    generated_steps = methods_to_protocol_steps(payload.reusable_methods)
    proto = Protocol(
        workspace_id=ctx.workspace.id,
        title=payload.title.strip(),
        source_card_id=payload.source_card_id,
        summary=f"Generated from {len(payload.reusable_methods)} reusable method(s).",
    )
    for step in generated_steps:
        proto.steps.append(
            ProtocolStep(
                step_order=step["step_order"],
                title=step["title"],
                description=step["description"],
                duration_minutes=step["duration_minutes"],
                instrument_category=step["instrument_category"],
                reagents_needed_json=json.dumps(step["reagents_needed"], ensure_ascii=False),
            )
        )
    db.add(proto)
    db.commit()
    db.refresh(proto)
    return _protocol_out(proto)


@router.delete("/protocols/{protocol_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_protocol(
    protocol_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    proto = db.scalar(
        select(Protocol).where(
            Protocol.id == protocol_id, Protocol.workspace_id == ctx.workspace.id
        )
    )
    if proto is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Protocol not found")
    db.delete(proto)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Reagents ---


@router.get("/reagents", response_model=list[ReagentOut])
def list_reagents(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ReagentOut]:
    rows = db.scalars(
        select(InventoryReagent)
        .where(InventoryReagent.workspace_id == ctx.workspace.id)
        .order_by(InventoryReagent.created_at.desc())
    ).all()
    return [_reagent_out(r) for r in rows]


@router.post("/reagents", response_model=ReagentOut, status_code=status.HTTP_201_CREATED)
def create_reagent(
    payload: ReagentIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ReagentOut:
    reagent = InventoryReagent(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        catalog_number=payload.catalog_number,
        vendor=payload.vendor,
        quantity=payload.quantity,
        unit=payload.unit,
        storage_location=payload.storage_location,
        expiry_date=payload.expiry_date,
        notes=payload.notes,
    )
    db.add(reagent)
    db.commit()
    db.refresh(reagent)
    return _reagent_out(reagent)


@router.put("/reagents/{reagent_id}", response_model=ReagentOut)
def update_reagent(
    reagent_id: str,
    payload: ReagentIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ReagentOut:
    reagent = db.scalar(
        select(InventoryReagent).where(
            InventoryReagent.id == reagent_id,
            InventoryReagent.workspace_id == ctx.workspace.id,
        )
    )
    if reagent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reagent not found")
    reagent.name = payload.name.strip()
    reagent.catalog_number = payload.catalog_number
    reagent.vendor = payload.vendor
    reagent.quantity = payload.quantity
    reagent.unit = payload.unit
    reagent.storage_location = payload.storage_location
    reagent.expiry_date = payload.expiry_date
    reagent.notes = payload.notes
    db.commit()
    db.refresh(reagent)
    return _reagent_out(reagent)


@router.delete("/reagents/{reagent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reagent(
    reagent_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    reagent = db.scalar(
        select(InventoryReagent).where(
            InventoryReagent.id == reagent_id,
            InventoryReagent.workspace_id == ctx.workspace.id,
        )
    )
    if reagent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reagent not found")
    db.delete(reagent)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Instruments ---


@router.get("/instruments", response_model=list[InstrumentOut])
def list_instruments(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[InstrumentOut]:
    rows = db.scalars(
        select(Instrument)
        .where(Instrument.workspace_id == ctx.workspace.id)
        .order_by(Instrument.created_at.desc())
    ).all()
    return [_instrument_out(i) for i in rows]


@router.post("/instruments", response_model=InstrumentOut, status_code=status.HTTP_201_CREATED)
def create_instrument(
    payload: InstrumentIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InstrumentOut:
    inst = Instrument(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        category=payload.category,
        location=payload.location,
        booking_slot_minutes=payload.booking_slot_minutes,
        notes=payload.notes,
    )
    db.add(inst)
    db.commit()
    db.refresh(inst)
    return _instrument_out(inst)


@router.delete("/instruments/{instrument_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_instrument(
    instrument_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    inst = db.scalar(
        select(Instrument).where(
            Instrument.id == instrument_id, Instrument.workspace_id == ctx.workspace.id
        )
    )
    if inst is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found")
    db.delete(inst)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- OCR Staging (Preview -> Confirm) ---


@router.post("/ocr/preview", response_model=OcrPreviewResponse)
def ocr_stage_preview(
    payload: OcrPreviewRequest,
    ctx: AuthContext = Depends(get_auth_context),
) -> OcrPreviewResponse:
    """Returns an editable confirmation payload without writing anything to the database."""
    _ = ctx
    items = parse_ocr_preview(payload.target_type, payload.raw_text, payload.filename)
    return OcrPreviewResponse(
        engine="v1-rule-parser (V2 hook: PaddleOCR-VL / Qwen2.5-VL)",
        committed=False,
        items=items,
    )


@router.post("/ocr/confirm", response_model=OcrConfirmResponse, status_code=status.HTTP_201_CREATED)
def ocr_stage_confirm(
    payload: OcrConfirmRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> OcrConfirmResponse:
    reagents_created: list[InventoryReagent] = []
    instruments_created: list[Instrument] = []

    for item in payload.items:
        if item.target_type == "instrument":
            inst = Instrument(
                workspace_id=ctx.workspace.id,
                name=item.name.strip(),
                category=item.category,
                location=item.location,
                notes=item.notes,
            )
            db.add(inst)
            instruments_created.append(inst)
        else:
            reagent = InventoryReagent(
                workspace_id=ctx.workspace.id,
                name=item.name.strip(),
                catalog_number=item.catalog_number,
                vendor=item.vendor,
                quantity=item.quantity,
                unit=item.unit,
                storage_location=item.storage_location,
                expiry_date=item.expiry_date,
                notes=item.notes,
            )
            db.add(reagent)
            reagents_created.append(reagent)

    db.commit()
    for r in reagents_created:
        db.refresh(r)
    for i in instruments_created:
        db.refresh(i)

    return OcrConfirmResponse(
        reagents_created=[_reagent_out(r) for r in reagents_created],
        instruments_created=[_instrument_out(i) for i in instruments_created],
    )


# --- Experiment Runs & Weekly Scheduling ---


@router.get("/runs", response_model=list[ExperimentRunOut])
def list_experiment_runs(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ExperimentRunOut]:
    rows = db.scalars(
        select(ExperimentRun)
        .where(ExperimentRun.workspace_id == ctx.workspace.id)
        .order_by(ExperimentRun.start_time.asc())
    ).all()
    return [ExperimentRunOut.model_validate(r) for r in rows]


@router.post("/runs", response_model=ExperimentRunOut, status_code=status.HTTP_201_CREATED)
def create_experiment_run(
    payload: ExperimentRunIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ExperimentRunOut:
    if payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_time must be after start_time",
        )

    if payload.instrument_id:
        inst = db.scalar(
            select(Instrument).where(
                Instrument.id == payload.instrument_id,
                Instrument.workspace_id == ctx.workspace.id,
            )
        )
        if inst is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found"
            )
        clashes = find_instrument_clashes(
            db,
            ctx.workspace.id,
            payload.instrument_id,
            payload.start_time,
            payload.end_time,
        )
        if clashes:
            conflict_titles = ", ".join(c.title for c in clashes)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Instrument clash with existing run(s): {conflict_titles}",
            )

    if payload.protocol_id:
        proto = db.scalar(
            select(Protocol).where(
                Protocol.id == payload.protocol_id,
                Protocol.workspace_id == ctx.workspace.id,
            )
        )
        if proto is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Protocol not found"
            )

    run = ExperimentRun(
        workspace_id=ctx.workspace.id,
        protocol_id=payload.protocol_id,
        title=payload.title.strip(),
        instrument_id=payload.instrument_id,
        start_time=payload.start_time,
        end_time=payload.end_time,
        status=payload.status,
        notes=payload.notes,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return ExperimentRunOut.model_validate(run)


@router.post("/runs/suggest-slot", response_model=SlotSuggestionResponse)
def suggest_slot(
    payload: SlotSuggestionRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SlotSuggestionResponse:
    inst = db.scalar(
        select(Instrument).where(
            Instrument.id == payload.instrument_id,
            Instrument.workspace_id == ctx.workspace.id,
        )
    )
    if inst is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instrument not found")

    start, end, shifted = suggest_next_non_clashing_slot(
        db=db,
        workspace_id=ctx.workspace.id,
        instrument_id=payload.instrument_id,
        preferred_start=payload.preferred_start,
        duration_minutes=payload.duration_minutes,
    )
    return SlotSuggestionResponse(
        instrument_id=payload.instrument_id,
        suggested_start=start,
        suggested_end=end,
        shifted=shifted,
    )


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_experiment_run(
    run_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    run = db.scalar(
        select(ExperimentRun).where(
            ExperimentRun.id == run_id, ExperimentRun.workspace_id == ctx.workspace.id
        )
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Experiment run not found"
        )
    db.delete(run)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
