"""Watch Folder ingest and experiment memory hook API endpoints."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.config import Settings
from app.db import get_db
from app.models import ExperimentRun, WatchIngestRecord
from app.services.watch_ingest import build_initial_review, compute_asm_summary_stats

router = APIRouter(prefix="/api/watch", tags=["watch"])

ParserKind = Literal[
    "biorad_cfx_qpcr",
    "plate_reader_uvvis",
    "agilent_thermo_generic",
    "raw_manifest",
]

InstrumentKind = Literal[
    "qpcr",
    "uv_vis_plate_reader",
    "generic_analytical",
    "raw_attachment",
]


class AsmInstrumentInfo(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(..., min_length=1, max_length=255)
    vendor: str | None = Field(default=None, max_length=120)
    type: InstrumentKind = "raw_attachment"


class AsmSourceFileInfo(BaseModel):
    model_config = ConfigDict(extra="allow")

    filename: str = Field(..., min_length=1, max_length=255)
    byte_size: int = Field(..., ge=0)
    sha256: str = Field(..., min_length=64, max_length=64)
    mime_type: str = Field(..., min_length=1, max_length=120)
    detected_at: str = Field(..., min_length=1, max_length=64)

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, v: str) -> str:
        if not re.fullmatch(r"[a-fA-F0-9]{64}", v):
            raise ValueError("sha256 must be a 64-character hex string")
        return v.lower()


class AsmPayloadIn(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    schema_version: Literal["plantlab.asm.v1"] = Field(..., alias="schema")
    parser: ParserKind
    instrument: AsmInstrumentInfo
    source_file: AsmSourceFileInfo
    metadata: dict[str, Any] = Field(default_factory=dict)
    measurements: list[dict[str, Any]] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class WatchIngestRequest(BaseModel):
    """Accepts either wrapped {asm: {...}, experiment_run_id} or direct plantlab.asm.v1 JSON."""

    asm: AsmPayloadIn
    experiment_run_id: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_flat_or_wrapped(cls, data: Any) -> Any:
        if isinstance(data, dict) and "asm" not in data and "schema" in data:
            data = dict(data)
            exp_run_id = data.pop("experiment_run_id", None)
            llm_base_url = data.pop("llm_base_url", None)
            llm_api_key = data.pop("llm_api_key", None)
            llm_model = data.pop("llm_model", None)
            return {
                "asm": data,
                "experiment_run_id": exp_run_id,
                "llm_base_url": llm_base_url,
                "llm_api_key": llm_api_key,
                "llm_model": llm_model,
            }
        return data


class MetricStatsOut(BaseModel):
    count: int
    min: float
    max: float
    mean: float


class WatchSummaryStatsOut(BaseModel):
    row_count: int
    sample_count: int = 0
    target_count: int = 0
    metrics: dict[str, MetricStatsOut] = Field(default_factory=dict)


class WatchAiReviewOut(BaseModel):
    mode: Literal["deterministic", "byok", "ollama"]
    summary: str
    highlights: list[str] = Field(default_factory=list)
    created_at: str


class WatchIngestRecordOut(BaseModel):
    id: str
    workspace_id: str
    experiment_run_id: str | None = None
    linked_run_updated: bool = False
    schema_version: str
    parser: str
    instrument_name: str | None = None
    instrument_type: str | None = None
    source_filename: str
    file_sha256: str
    byte_size: int
    mime_type: str
    detected_at: str
    summary_stats: WatchSummaryStatsOut
    ai_review: WatchAiReviewOut
    created_at: datetime


def _record_to_out(rec: WatchIngestRecord, linked_run_updated: bool = False) -> WatchIngestRecordOut:
    stats_dict = json.loads(rec.summary_stats_json or "{}")
    review_dict = json.loads(rec.ai_review_json or "{}")
    return WatchIngestRecordOut(
        id=rec.id,
        workspace_id=rec.workspace_id,
        experiment_run_id=rec.experiment_run_id,
        linked_run_updated=linked_run_updated,
        schema_version=rec.schema_version,
        parser=rec.parser,
        instrument_name=rec.instrument_name,
        instrument_type=rec.instrument_type,
        source_filename=rec.source_filename,
        file_sha256=rec.file_sha256,
        byte_size=rec.byte_size,
        mime_type=rec.mime_type,
        detected_at=rec.detected_at,
        summary_stats=WatchSummaryStatsOut(**stats_dict),
        ai_review=WatchAiReviewOut(**review_dict),
        created_at=rec.created_at,
    )


@router.post("/ingest", response_model=WatchIngestRecordOut, status_code=status.HTTP_201_CREATED)
def ingest_watch_result(
    payload: WatchIngestRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WatchIngestRecordOut:
    asm_dict = payload.asm.model_dump(by_alias=True)
    target_run: ExperimentRun | None = None

    if payload.experiment_run_id:
        target_run = db.scalar(
            select(ExperimentRun).where(
                ExperimentRun.id == payload.experiment_run_id,
                ExperimentRun.workspace_id == ctx.workspace.id,
            )
        )
        if target_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Experiment run not found in current workspace.",
            )

    summary_stats = compute_asm_summary_stats(asm_dict)
    settings: Settings = request.app.state.settings
    ai_review = build_initial_review(
        asm_payload=asm_dict,
        summary_stats=summary_stats,
        settings=settings,
        llm_base_url=payload.llm_base_url,
        llm_api_key=payload.llm_api_key,
        llm_model=payload.llm_model,
    )

    rec = WatchIngestRecord(
        workspace_id=ctx.workspace.id,
        experiment_run_id=target_run.id if target_run else None,
        schema_version=payload.asm.schema_version,
        parser=payload.asm.parser,
        instrument_name=payload.asm.instrument.name,
        instrument_type=payload.asm.instrument.type,
        source_filename=payload.asm.source_file.filename,
        file_sha256=payload.asm.source_file.sha256,
        byte_size=payload.asm.source_file.byte_size,
        mime_type=payload.asm.source_file.mime_type,
        detected_at=payload.asm.source_file.detected_at,
        asm_payload_json=json.dumps(asm_dict, ensure_ascii=False),
        summary_stats_json=json.dumps(summary_stats, ensure_ascii=False),
        ai_review_json=json.dumps(ai_review, ensure_ascii=False),
    )
    db.add(rec)
    db.flush()

    linked_updated = False
    if target_run is not None:
        result_files: list[dict[str, Any]] = json.loads(target_run.result_files_json or "[]")
        result_files.append(
            {
                "ingest_id": rec.id,
                "filename": rec.source_filename,
                "sha256": rec.file_sha256,
                "byte_size": rec.byte_size,
                "mime_type": rec.mime_type,
                "parser": rec.parser,
                "detected_at": rec.detected_at,
            }
        )
        target_run.result_files_json = json.dumps(result_files, ensure_ascii=False)

        actual_params: dict[str, Any] = json.loads(target_run.actual_params_json or "{}")
        actual_params.update(
            {
                "last_ingest_id": rec.id,
                "instrument_name": rec.instrument_name,
                "instrument_type": rec.instrument_type,
                "parser": rec.parser,
                "summary_stats": summary_stats,
            }
        )
        target_run.actual_params_json = json.dumps(actual_params, ensure_ascii=False)

        ai_reviews: list[dict[str, Any]] = json.loads(target_run.ai_reviews_json or "[]")
        ai_reviews.append(
            {
                "ingest_id": rec.id,
                **ai_review,
            }
        )
        target_run.ai_reviews_json = json.dumps(ai_reviews, ensure_ascii=False)
        linked_updated = True

    db.commit()
    db.refresh(rec)
    return _record_to_out(rec, linked_run_updated=linked_updated)


@router.get("/recent", response_model=list[WatchIngestRecordOut])
def list_recent_watch_ingests(
    limit: int = Query(default=20, ge=1, le=100),
    experiment_run_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[WatchIngestRecordOut]:
    stmt = select(WatchIngestRecord).where(
        WatchIngestRecord.workspace_id == ctx.workspace.id
    )
    if experiment_run_id:
        stmt = stmt.where(WatchIngestRecord.experiment_run_id == experiment_run_id)
    stmt = stmt.order_by(WatchIngestRecord.created_at.desc()).limit(limit)
    rows = db.scalars(stmt).all()
    return [_record_to_out(r, linked_run_updated=bool(r.experiment_run_id)) for r in rows]
