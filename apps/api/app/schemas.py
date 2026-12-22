"""Pydantic v2 request and response schemas for PlantLab API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# --- Auth & Workspaces ---


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str


class WorkspaceOut(BaseModel):
    id: str
    name: str
    owner_id: str


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field(default="Researcher", min_length=1, max_length=120)
    workspace_name: str = Field(default="My Plant Lab", min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    workspace: WorkspaceOut


class AuthMeResponse(BaseModel):
    auth_mode: str
    user: UserOut
    workspace: WorkspaceOut
    workspaces: list[WorkspaceOut]


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


# --- Institution Access ---


AccessMode = Literal["none", "vpn", "carsi", "ezproxy", "zotero"]


class InstitutionProfileIn(BaseModel):
    access_mode: AccessMode = "none"
    institution_name: str | None = Field(default=None, max_length=160)
    ezproxy_template: str | None = Field(default=None, max_length=512)
    vpn_portal_url: str | None = Field(default=None, max_length=512)
    carsi_idp_hint: str | None = Field(default=None, max_length=200)
    zotero_enabled: bool = False


class InstitutionProfileOut(InstitutionProfileIn):
    id: str
    workspace_id: str
    updated_at: datetime | None = None
    warnings: list[str] = Field(default_factory=list)


class InstitutionResolveRequest(BaseModel):
    target_url: str
    doi: str | None = None


class InstitutionResolveResponse(BaseModel):
    access_mode: AccessMode
    resolved_url: str | None
    action_label: str
    guidance: str
    warnings: list[str] = Field(default_factory=list)


# --- Research Topics ---


class ResearchTopicIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    keywords: list[str] = Field(default_factory=list)
    species: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)
    gene_ids: list[str] = Field(default_factory=list)


class ResearchTopicOut(ResearchTopicIn):
    id: str
    workspace_id: str
    created_at: datetime


# --- Digest & Reader ---


class PaperAccessAction(BaseModel):
    state: Literal["oa_direct", "preprint_direct", "institutional_only"]
    primary_url: str | None = None
    primary_label: str
    institutional_url: str | None = None
    guidance: str | None = None
    warnings: list[str] = Field(default_factory=list)


class DigestPaperOut(BaseModel):
    id: str
    title: str
    abstract: str | None = None
    authors: list[str] = Field(default_factory=list)
    venue: str | None = None
    published_date: str | None = None
    doi: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    source: str
    sources: list[str] = Field(default_factory=list)
    species: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)
    gene_ids: list[str] = Field(default_factory=list)
    is_oa: bool = False
    oa_url: str | None = None
    preprint_url: str | None = None
    publisher_url: str | None = None
    access_state: Literal["oa_direct", "preprint_direct", "institutional_only"]
    relevance_score: float = 0.0
    matched_topics: list[str] = Field(default_factory=list)
    access_action: PaperAccessAction


class DigestResponse(BaseModel):
    generated_at: str | None = None
    sources: list[str] = Field(default_factory=list)
    total: int
    papers: list[DigestPaperOut]


class GeneLinkOut(BaseModel):
    gene_id: str
    species: str
    links: dict[str, str | None]


class PaperReadTextRequest(BaseModel):
    title: str = Field(..., min_length=1)
    doi: str | None = None
    paper_id: str | None = None
    text: str = Field(..., min_length=10)
    retain_pdf: bool = False
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None


class PaperCardOut(BaseModel):
    id: str
    workspace_id: str
    paper_id: str | None = None
    title: str
    doi: str | None = None
    research_question: str
    model_and_materials: str
    core_methods: str
    key_findings: str
    reusable_methods: list[str] = Field(default_factory=list)
    caveats_and_gaps: str
    detected_gene_ids: list[GeneLinkOut] = Field(default_factory=list)
    extractor_mode: Literal["byok", "ollama", "fallback"]
    retain_pdf: bool = False
    retained_filename: str | None = None
    created_at: datetime


# --- Planning: Protocols, Reagents, Instruments, OCR Staging, Runs ---


class ProtocolStepIn(BaseModel):
    step_order: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    duration_minutes: int = Field(default=30, ge=1)
    instrument_category: str | None = None
    reagents_needed: list[str] = Field(default_factory=list)


class ProtocolStepOut(ProtocolStepIn):
    id: str


class ProtocolCreateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    source_card_id: str | None = None
    summary: str | None = None
    steps: list[ProtocolStepIn] = Field(default_factory=list)


class ProtocolFromMethodsIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    source_card_id: str | None = None
    reusable_methods: list[str] = Field(..., min_length=1)


class ProtocolOut(BaseModel):
    id: str
    workspace_id: str
    title: str
    source_card_id: str | None = None
    summary: str | None = None
    steps: list[ProtocolStepOut] = Field(default_factory=list)
    created_at: datetime


class ReagentIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    catalog_number: str | None = None
    vendor: str | None = None
    quantity: float | None = None
    unit: str | None = None
    storage_location: str | None = None
    expiry_date: str | None = None
    notes: str | None = None


class ReagentOut(ReagentIn):
    id: str
    workspace_id: str
    created_at: datetime


class InstrumentIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    category: str | None = None
    location: str | None = None
    booking_slot_minutes: int = Field(default=60, ge=5, le=1440)
    notes: str | None = None


class InstrumentOut(InstrumentIn):
    id: str
    workspace_id: str
    created_at: datetime


class OcrPreviewRequest(BaseModel):
    target_type: Literal["reagent", "instrument"] = "reagent"
    raw_text: str = Field(..., min_length=1)
    filename: str | None = None


class OcrPreviewItem(BaseModel):
    target_type: Literal["reagent", "instrument"]
    name: str
    catalog_number: str | None = None
    vendor: str | None = None
    quantity: float | None = None
    unit: str | None = None
    storage_location: str | None = None
    expiry_date: str | None = None
    category: str | None = None
    location: str | None = None
    notes: str | None = None


class OcrPreviewResponse(BaseModel):
    engine: str
    committed: bool = False
    items: list[OcrPreviewItem]


class OcrConfirmRequest(BaseModel):
    items: list[OcrPreviewItem] = Field(..., min_length=1)


class OcrConfirmResponse(BaseModel):
    reagents_created: list[ReagentOut] = Field(default_factory=list)
    instruments_created: list[InstrumentOut] = Field(default_factory=list)


RunStatus = Literal["planned", "in_progress", "completed", "cancelled"]


class ExperimentRunIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    protocol_id: str | None = None
    instrument_id: str | None = None
    start_time: datetime
    end_time: datetime
    status: RunStatus = "planned"
    notes: str | None = None


class ExperimentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    protocol_id: str | None = None
    title: str
    instrument_id: str | None = None
    start_time: datetime
    end_time: datetime
    status: RunStatus
    notes: str | None = None
    created_at: datetime


class SlotSuggestionRequest(BaseModel):
    instrument_id: str
    preferred_start: datetime
    duration_minutes: int = Field(default=60, ge=15, le=720)


class SlotSuggestionResponse(BaseModel):
    instrument_id: str
    suggested_start: datetime
    suggested_end: datetime
    shifted: bool
