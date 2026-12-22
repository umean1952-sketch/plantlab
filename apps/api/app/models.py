"""SQLAlchemy 2 ORM models for PlantLab."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    owner_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(32), default="owner")


class InstitutionProfile(Base):
    __tablename__ = "institution_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, index=True
    )
    access_mode: Mapped[str] = mapped_column(String(32), default="none")
    institution_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    ezproxy_template: Mapped[str | None] = mapped_column(String(512), nullable=True)
    vpn_portal_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    carsi_idp_hint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    zotero_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class ResearchTopic(Base):
    __tablename__ = "research_topics"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    species_json: Mapped[str] = mapped_column(Text, default="[]")
    methods_json: Mapped[str] = mapped_column(Text, default="[]")
    gene_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Paper(Base):
    __tablename__ = "papers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    workspace_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    authors_json: Mapped[str] = mapped_column(Text, default="[]")
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    pmid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pmcid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="manual")
    species_json: Mapped[str] = mapped_column(Text, default="[]")
    methods_json: Mapped[str] = mapped_column(Text, default="[]")
    gene_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    is_oa: Mapped[bool] = mapped_column(Boolean, default=False)
    oa_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    preprint_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    publisher_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    access_state: Mapped[str] = mapped_column(String(32), default="institutional_only")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PaperCard(Base):
    __tablename__ = "paper_cards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    paper_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(Text)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    research_question: Mapped[str] = mapped_column(Text)
    model_and_materials: Mapped[str] = mapped_column(Text)
    core_methods: Mapped[str] = mapped_column(Text)
    key_findings: Mapped[str] = mapped_column(Text)
    reusable_methods_json: Mapped[str] = mapped_column(Text, default="[]")
    caveats_and_gaps: Mapped[str] = mapped_column(Text)
    detected_gene_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    extractor_mode: Mapped[str] = mapped_column(String(32), default="fallback")
    retain_pdf: Mapped[bool] = mapped_column(Boolean, default=False)
    retained_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Protocol(Base):
    __tablename__ = "protocols"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    source_card_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    steps: Mapped[list[ProtocolStep]] = relationship(
        "ProtocolStep",
        back_populates="protocol",
        cascade="all, delete-orphan",
        order_by="ProtocolStep.step_order",
    )


class ProtocolStep(Base):
    __tablename__ = "protocol_steps"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    protocol_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("protocols.id", ondelete="CASCADE"), index=True
    )
    step_order: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    instrument_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reagents_needed_json: Mapped[str] = mapped_column(Text, default="[]")

    protocol: Mapped[Protocol] = relationship("Protocol", back_populates="steps")


class InventoryReagent(Base):
    __tablename__ = "inventory_reagents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    catalog_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    vendor: Mapped[str | None] = mapped_column(String(120), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    storage_location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expiry_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    booking_slot_minutes: Mapped[int] = mapped_column(Integer, default=60)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    protocol_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("protocols.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255))
    instrument_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("instruments.id", ondelete="SET NULL"), nullable=True
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(32), default="planned")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_files_json: Mapped[str] = mapped_column(Text, default="[]")
    actual_params_json: Mapped[str] = mapped_column(Text, default="{}")
    ai_reviews_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WatchIngestRecord(Base):
    __tablename__ = "watch_ingest_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    experiment_run_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("experiment_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    schema_version: Mapped[str] = mapped_column(String(64), default="plantlab.asm.v1")
    parser: Mapped[str] = mapped_column(String(64), default="raw_manifest")
    instrument_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    instrument_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_filename: Mapped[str] = mapped_column(String(255))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    mime_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    detected_at: Mapped[str] = mapped_column(String(64))
    asm_payload_json: Mapped[str] = mapped_column(Text, default="{}")
    summary_stats_json: Mapped[str] = mapped_column(Text, default="{}")
    ai_review_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
