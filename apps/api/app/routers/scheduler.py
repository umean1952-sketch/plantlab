"""Weekly & cross-cycle OR-Tools scheduler API endpoints."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import AuthContext, get_auth_context
from app.db import get_db
from app.models import ExperimentRun, Instrument, InventoryReagent, Protocol
from app.schemas import ExperimentRunOut
from app.services.scheduler_ortools import (
    ExistingRunInput,
    InstrumentInput,
    InventoryReagentInput,
    RequiredReagentInput,
    SchedulerStepInput,
    optimize_weekly_schedule,
)

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


class RequiredReagentIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    quantity: float | None = Field(default=None, ge=0)
    unit: str | None = Field(default=None, max_length=64)


class SchedulerStepIn(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=255)
    phase: str = Field(default="wetlab", max_length=64)
    duration_min: int = Field(default=60, ge=1, le=1440)
    wait_min: int = Field(default=0, ge=0, le=60 * 24 * 60)
    parallelizable: bool = True
    depends_on: list[str] = Field(default_factory=list)
    instrument_type: str | None = Field(default=None, max_length=160)
    required_reagents: list[RequiredReagentIn | str] = Field(default_factory=list)


class SchedulerOptimizeRequest(BaseModel):
    protocol_id: str | None = None
    steps: list[SchedulerStepIn] | None = None
    week_start: str | None = Field(default=None, description="ISO YYYY-MM-DD week start date")
    workday_start: str = Field(default="08:30", description="Daily bench start HH:MM")
    workday_end: str = Field(default="18:00", description="Daily bench end HH:MM")
    commit: bool = False
    include_carryover_on_commit: bool = False
    force_fallback: bool = False


class ScheduledItemOut(BaseModel):
    step_id: str
    title: str
    phase: str
    day_index: int
    start_time: str
    end_time: str
    wait_end_time: str
    duration_min: int
    wait_min: int
    parallelizable: bool
    depends_on: list[str]
    instrument_type: str | None = None
    instrument_id: str | None = None
    instrument_name: str | None = None
    overlaps_wait_of: list[str] = Field(default_factory=list)
    carryover: bool = False


class PrepChecklistItemOut(BaseModel):
    category: str
    item: str
    status: str
    location: str | None = None
    detail: str
    step_ids: list[str] = Field(default_factory=list)


class ReagentWarningOut(BaseModel):
    severity: Literal["missing", "low_stock", "expired"]
    reagent_name: str
    required_quantity: float | None = None
    required_unit: str | None = None
    available_quantity: float | None = None
    available_unit: str | None = None
    step_ids: list[str] = Field(default_factory=list)
    message: str


class InstrumentConflictOut(BaseModel):
    step_id: str | None = None
    step_title: str | None = None
    instrument_type: str | None = None
    severity: str
    message: str


class SchedulerOptimizeResponse(BaseModel):
    solver: Literal["ortools_cp_sat", "greedy_fallback"]
    status: Literal["optimal", "feasible", "infeasible"]
    fallback_reason: str | None = None
    week_start: str
    workday_start: str
    workday_end: str
    scheduled_items: list[ScheduledItemOut] = Field(default_factory=list)
    next_week_carryover: list[ScheduledItemOut] = Field(default_factory=list)
    prep_checklist: list[PrepChecklistItemOut] = Field(default_factory=list)
    reagent_warnings: list[ReagentWarningOut] = Field(default_factory=list)
    instrument_conflicts: list[InstrumentConflictOut] = Field(default_factory=list)
    committed: bool = False
    committed_runs: list[ExperimentRunOut] = Field(default_factory=list)


def _normalize_reagent_inputs(items: list[RequiredReagentIn | str]) -> list[RequiredReagentInput]:
    out: list[RequiredReagentInput] = []
    for item in items:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned:
                out.append(RequiredReagentInput(name=cleaned))
        else:
            out.append(
                RequiredReagentInput(
                    name=item.name.strip(),
                    quantity=item.quantity,
                    unit=item.unit,
                )
            )
    return out


def _protocol_to_scheduler_steps(proto: Protocol) -> list[SchedulerStepInput]:
    ordered = sorted(proto.steps, key=lambda s: s.step_order)
    steps: list[SchedulerStepInput] = []
    prev_id: str | None = None
    for s in ordered:
        raw_reagents: list[Any] = json.loads(s.reagents_needed_json or "[]")
        req_reagents: list[RequiredReagentInput] = []
        for r in raw_reagents:
            if isinstance(r, str) and r.strip():
                req_reagents.append(RequiredReagentInput(name=r.strip()))
            elif isinstance(r, dict) and r.get("name"):
                req_reagents.append(
                    RequiredReagentInput(
                        name=str(r["name"]).strip(),
                        quantity=float(r["quantity"]) if r.get("quantity") is not None else None,
                        unit=str(r["unit"]) if r.get("unit") else None,
                    )
                )
        steps.append(
            SchedulerStepInput(
                id=s.id,
                title=s.title,
                phase="wetlab",
                duration_min=max(1, int(s.duration_minutes or 30)),
                wait_min=0,
                parallelizable=True,
                depends_on=[prev_id] if prev_id else [],
                instrument_type=s.instrument_category,
                required_reagents=req_reagents,
            )
        )
        prev_id = s.id
    return steps


@router.post("/optimize", response_model=SchedulerOptimizeResponse)
def optimize_schedule(
    payload: SchedulerOptimizeRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SchedulerOptimizeResponse:
    if payload.steps is None and not payload.protocol_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide either protocol_id or inline steps.",
        )

    protocol: Protocol | None = None
    if payload.protocol_id:
        protocol = db.scalar(
            select(Protocol)
            .options(selectinload(Protocol.steps))
            .where(
                Protocol.id == payload.protocol_id,
                Protocol.workspace_id == ctx.workspace.id,
            )
        )
        if protocol is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Protocol not found in current workspace.",
            )

    if payload.steps is not None:
        step_inputs = [
            SchedulerStepInput(
                id=s.id.strip(),
                title=s.title.strip(),
                phase=s.phase.strip() or "wetlab",
                duration_min=s.duration_min,
                wait_min=s.wait_min,
                parallelizable=s.parallelizable,
                depends_on=[d.strip() for d in s.depends_on if d.strip()],
                instrument_type=s.instrument_type,
                required_reagents=_normalize_reagent_inputs(s.required_reagents),
            )
            for s in payload.steps
        ]
    else:
        assert protocol is not None
        step_inputs = _protocol_to_scheduler_steps(protocol)

    # Load workspace-scoped instruments, inventory reagents, and existing active runs
    ws_instruments = db.scalars(
        select(Instrument).where(Instrument.workspace_id == ctx.workspace.id)
    ).all()
    ws_reagents = db.scalars(
        select(InventoryReagent).where(InventoryReagent.workspace_id == ctx.workspace.id)
    ).all()
    ws_runs = db.scalars(
        select(ExperimentRun).where(
            ExperimentRun.workspace_id == ctx.workspace.id,
            ExperimentRun.status != "cancelled",
        )
    ).all()

    try:
        result = optimize_weekly_schedule(
            steps=step_inputs,
            week_start_date=payload.week_start,
            workday_start=payload.workday_start,
            workday_end=payload.workday_end,
            instruments=[
                InstrumentInput(id=i.id, name=i.name, category=i.category)
                for i in ws_instruments
            ],
            inventory_reagents=[
                InventoryReagentInput(
                    id=r.id,
                    name=r.name,
                    quantity=r.quantity,
                    unit=r.unit,
                    storage_location=r.storage_location,
                    expiry_date=r.expiry_date,
                )
                for r in ws_reagents
            ],
            existing_runs=[
                ExistingRunInput(
                    id=run.id,
                    title=run.title,
                    instrument_id=run.instrument_id,
                    start_time=run.start_time,
                    end_time=run.end_time,
                    status=run.status,
                )
                for run in ws_runs
            ],
            force_fallback=payload.force_fallback,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    committed_runs: list[ExperimentRun] = []
    if payload.commit and result["status"] != "infeasible":
        items_to_commit = list(result["scheduled_items"])
        if payload.include_carryover_on_commit:
            items_to_commit.extend(result["next_week_carryover"])

        for item in items_to_commit:
            note_parts = [f"solver={result['solver']}", f"phase={item['phase']}"]
            if item["wait_min"] > 0:
                note_parts.append(
                    f"wait={item['wait_min']}m (ready {item['wait_end_time']})"
                )
            run = ExperimentRun(
                workspace_id=ctx.workspace.id,
                protocol_id=protocol.id if protocol else None,
                title=item["title"],
                instrument_id=item["instrument_id"],
                start_time=datetime.fromisoformat(item["start_time"]),
                end_time=datetime.fromisoformat(item["end_time"]),
                status="planned",
                notes=" | ".join(note_parts),
            )
            db.add(run)
            committed_runs.append(run)

        if committed_runs:
            db.commit()
            for run in committed_runs:
                db.refresh(run)

    return SchedulerOptimizeResponse(
        **result,
        committed=bool(payload.commit and committed_runs),
        committed_runs=[ExperimentRunOut.model_validate(r) for r in committed_runs],
    )
