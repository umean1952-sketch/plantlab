"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.config import Settings
from app.services.digest import load_digest_index

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check(request: Request) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    index_data = load_digest_index(settings.digest_index_path)
    return {
        "status": "ok",
        "auth_mode": settings.auth_mode,
        "ai_mode": settings.ai_mode,
        "retain_pdf_default": settings.retain_pdf_default,
        "digest_paper_count": len(index_data["papers"]),
        "digest_generated_at": index_data["generated_at"],
    }
