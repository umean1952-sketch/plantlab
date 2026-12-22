"""Application settings for PlantLab API."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_digest_path() -> str:
    env_val = os.getenv("DIGEST_INDEX_PATH")
    if env_val:
        return env_val
    # Resolve repo root/data/papers-index.json relative to apps/api/app/config.py
    candidate = Path(__file__).resolve().parents[3] / "data" / "papers-index.json"
    return str(candidate)


def _default_private_upload_dir() -> str:
    env_val = os.getenv("PRIVATE_UPLOAD_DIR")
    if env_val:
        return env_val
    return str(Path(__file__).resolve().parents[1] / "private_uploads")


@dataclass
class Settings:
    auth_mode: str = field(default_factory=lambda: os.getenv("AUTH_MODE", "single").lower())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./plantlab.db"))
    secret_key: str = field(
        default_factory=lambda: os.getenv("SECRET_KEY", "change-me-in-production-plantlab-secret")
    )
    retain_pdf_default: bool = field(
        default_factory=lambda: os.getenv("RETAIN_PDF_DEFAULT", "false").lower() == "true"
    )
    llm_base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "").strip())
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", "").strip())
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini").strip())
    vision_base_url: str = field(default_factory=lambda: os.getenv("VISION_BASE_URL", "").strip())
    vision_model: str = field(default_factory=lambda: os.getenv("VISION_MODEL", "qwen2.5-vl").strip())
    ollama_base_url: str = field(default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "").strip())
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip())
    ollama_vision_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl").strip()
    )
    zotero_local_api_url: str = field(
        default_factory=lambda: os.getenv(
            "ZOTERO_LOCAL_API_URL", "http://127.0.0.1:23119/api/users/0"
        ).strip()
    )
    digest_index_path: str = field(default_factory=_default_digest_path)
    private_upload_dir: str = field(default_factory=_default_private_upload_dir)
    cors_origins: list[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
            if origin.strip()
        ]
    )

    @property
    def ai_mode(self) -> str:
        if self.llm_base_url and self.llm_api_key:
            return "byok"
        if self.ollama_base_url:
            return "ollama"
        return "fallback"
