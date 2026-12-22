"""SQLAlchemy 2 database engine and session management."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_experiment_run_columns(engine: Engine) -> None:
    """Safely add V2 JSON columns to pre-existing SQLite experiment_runs tables."""
    inspector = inspect(engine)
    if "experiment_runs" not in inspector.get_table_names():
        return
    existing_cols = {col["name"] for col in inspector.get_columns("experiment_runs")}
    migrations = [
        ("result_files_json", "TEXT DEFAULT '[]'"),
        ("actual_params_json", "TEXT DEFAULT '{}'"),
        ("ai_reviews_json", "TEXT DEFAULT '[]'"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE experiment_runs ADD COLUMN {col_name} {col_def}"))


def init_db(engine: Engine) -> None:
    # Ensure models are imported before creating tables
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_experiment_run_columns(engine)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
