"""PlantLab FastAPI application factory and entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings
from app.db import build_engine, build_session_factory, init_db
from app.routers import (
    auth,
    health,
    institution,
    integrations,
    papers,
    planning,
    scheduler,
    topics,
    watch,
)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or Settings()
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = build_session_factory(engine)

    app = FastAPI(
        title="PlantLab API",
        version="0.1.0",
        description="Free open-source plant molecular biology literature discovery, institutional-access deep reading, and experiment planning API.",
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins or ["*"],
        allow_origin_regex=r"^(chrome-extension|moz-extension)://.*$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(institution.router)
    app.include_router(integrations.router)
    app.include_router(topics.router)
    app.include_router(papers.router)
    app.include_router(planning.router)
    app.include_router(scheduler.router)
    app.include_router(watch.router)

    return app


app = create_app()
