"""Tests for Track B: OR-Tools weekly scheduler, fallback engine, and Watch Folder ingest API."""

from __future__ import annotations

import builtins
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import ExperimentRun
from app.services.scheduler_ortools import (
    InstrumentInput,
    InventoryReagentInput,
    RequiredReagentInput,
    SchedulerStepInput,
    optimize_weekly_schedule,
)


def _build_app_and_client(tmp_path: Path, auth_mode: str = "single") -> tuple[Any, TestClient]:
    db_path = tmp_path / f"plantlab_sched_watch_{auth_mode}.db"
    digest_path = tmp_path / "papers-index.json"
    digest_path.write_text(
        json.dumps({"generated_at": None, "sources": [], "papers": []}),
        encoding="utf-8",
    )
    settings = Settings(
        auth_mode=auth_mode,
        database_url=f"sqlite:///{db_path}",
        secret_key="test-secret-track-b",
        retain_pdf_default=False,
        llm_base_url="",
        llm_api_key="",
        ollama_base_url="",
        digest_index_path=str(digest_path),
        private_upload_dir=str(tmp_path / "uploads"),
    )
    app = create_app(settings)
    return app, TestClient(app)


def _iso_dt(val: str) -> datetime:
    return datetime.fromisoformat(val)


def test_ortools_precedence_wait_window_parallel_overlap_and_instrument_exclusion() -> None:
    """Verify CP-SAT enforces precedence + overnight wait, instrument non-overlap, and wait overlap."""
    instruments = [
        InstrumentInput(id="inst_pcr", name="Bio-Rad CFX96", category="qPCR Machine"),
        InstrumentInput(id="inst_chamber", name="Conviron Chamber", category="Growth Chamber"),
    ]
    inventory = [
        InventoryReagentInput(
            id="r1",
            name="SYBR Green Master Mix",
            quantity=2.0,
            unit="mL",
            storage_location="-20C Box 1",
            expiry_date="2027-06-01",
        ),
        InventoryReagentInput(
            id="r2",
            name="Expired Ligase",
            quantity=5.0,
            unit="mL",
            storage_location="-20C Box 2",
            expiry_date="2025-01-01",
        ),
    ]

    steps = [
        # Step 1: 60m active + 2-day (2880m) plant incubation wait
        SchedulerStepInput(
            id="s1_infiltrate",
            title="Agroinfiltration",
            phase="transformation",
            duration_min=60,
            wait_min=2880,
            parallelizable=False,
            depends_on=[],
            instrument_type="Growth Chamber",
            required_reagents=[RequiredReagentInput(name="Acetosyringone", quantity=1.0, unit="mL")],
        ),
        # Step 2: depends on s1 -> must start >= s1.end + 2880m (Day 3+)
        SchedulerStepInput(
            id="s2_qpcr",
            title="RT-qPCR validation",
            phase="quantification",
            duration_min=90,
            wait_min=0,
            parallelizable=True,
            depends_on=["s1_infiltrate"],
            instrument_type="qPCR Machine",
            required_reagents=[
                RequiredReagentInput(name="SYBR Green Master Mix", quantity=5.0, unit="mL"),
                RequiredReagentInput(name="Expired Ligase", quantity=1.0, unit="mL"),
            ],
        ),
        # Step 3: independent parallelizable qPCR step -> runs during s1's 2-day wait window!
        SchedulerStepInput(
            id="s3_parallel_a",
            title="Parallel qPCR plate A",
            phase="quantification",
            duration_min=90,
            wait_min=0,
            parallelizable=True,
            depends_on=[],
            instrument_type="qPCR Machine",
        ),
        # Step 4: second independent qPCR step on SAME instrument -> cannot overlap s3_parallel_a!
        SchedulerStepInput(
            id="s4_parallel_b",
            title="Parallel qPCR plate B",
            phase="quantification",
            duration_min=90,
            wait_min=0,
            parallelizable=True,
            depends_on=[],
            instrument_type="qPCR Machine",
        ),
    ]

    res = optimize_weekly_schedule(
        steps=steps,
        week_start_date="2026-12-21",
        workday_start="08:30",
        workday_end="18:00",
        instruments=instruments,
        inventory_reagents=inventory,
    )

    assert res["solver"] == "ortools_cp_sat"
    assert res["status"] in ("optimal", "feasible")
    assert res["next_week_carryover"] == []

    by_id = {item["step_id"]: item for item in res["scheduled_items"]}
    assert set(by_id.keys()) == {"s1_infiltrate", "s2_qpcr", "s3_parallel_a", "s4_parallel_b"}

    # 1. Precedence + 2-day wait_min (2880 min = 48h) enforced
    s1_end = _iso_dt(by_id["s1_infiltrate"]["end_time"])
    s1_wait_end = _iso_dt(by_id["s1_infiltrate"]["wait_end_time"])
    s2_start = _iso_dt(by_id["s2_qpcr"]["start_time"])
    assert int((s1_wait_end - s1_end).total_seconds() // 60) == 2880
    assert s2_start >= s1_wait_end
    assert by_id["s2_qpcr"]["day_index"] >= by_id["s1_infiltrate"]["day_index"] + 2

    # 2. Instrument mutual exclusion for s3 and s4 (both assigned to inst_pcr)
    s3_s, s3_e = _iso_dt(by_id["s3_parallel_a"]["start_time"]), _iso_dt(by_id["s3_parallel_a"]["end_time"])
    s4_s, s4_e = _iso_dt(by_id["s4_parallel_b"]["start_time"]), _iso_dt(by_id["s4_parallel_b"]["end_time"])
    assert by_id["s3_parallel_a"]["instrument_id"] == "inst_pcr"
    assert by_id["s4_parallel_b"]["instrument_id"] == "inst_pcr"
    assert not (s3_s < s4_e and s3_e > s4_s), "Two active steps on the same instrument overlapped!"

    # 3. Parallelizable step overlaps s1's wait window (runs before s2!)
    assert s3_s < s1_wait_end or s4_s < s1_wait_end
    assert (
        "s1_infiltrate" in by_id["s3_parallel_a"]["overlaps_wait_of"]
        or "s1_infiltrate" in by_id["s4_parallel_b"]["overlaps_wait_of"]
    )

    # 4. Daily working window respected (08:30-18:00 UTC)
    for item in res["scheduled_items"]:
        st = _iso_dt(item["start_time"])
        en = _iso_dt(item["end_time"])
        assert st.hour * 60 + st.minute >= 8 * 60 + 30
        assert en.hour * 60 + en.minute <= 18 * 60

    # 5. Reagent warnings: missing Acetosyringone, low_stock SYBR Green, expired Expired Ligase
    warnings_by_name = {(w["reagent_name"], w["severity"]) for w in res["reagent_warnings"]}
    assert ("Acetosyringone", "missing") in warnings_by_name
    assert ("SYBR Green Master Mix", "low_stock") in warnings_by_name
    assert ("Expired Ligase", "expired") in warnings_by_name
    assert len(res["prep_checklist"]) >= 3


def test_next_week_carryover_for_multiday_plant_cycle() -> None:
    """A 10-day plant growth wait forces downstream harvest into next_week_carryover."""
    steps = [
        SchedulerStepInput(
            id="sow",
            title="Seed sterilization & MS plating",
            phase="prep",
            duration_min=60,
            wait_min=8 * 1440,  # 8-day seedling growth
            parallelizable=True,
        ),
        SchedulerStepInput(
            id="harvest",
            title="Seedling RNA harvest",
            phase="wetlab",
            duration_min=90,
            wait_min=0,
            parallelizable=True,
            depends_on=["sow"],
        ),
    ]

    res = optimize_weekly_schedule(steps=steps, week_start_date="2026-12-21")
    assert res["solver"] == "ortools_cp_sat"
    assert res["status"] in ("optimal", "feasible")
    assert [i["step_id"] for i in res["scheduled_items"]] == ["sow"]
    assert [i["step_id"] for i in res["next_week_carryover"]] == ["harvest"]
    assert res["next_week_carryover"][0]["day_index"] >= 7
    assert res["next_week_carryover"][0]["carryover"] is True


def test_greedy_fallback_when_ortools_unavailable_or_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    """Graceful fallback works both when forced and when ortools import raises ImportError."""
    steps = [
        SchedulerStepInput(
            id="a",
            title="Step A",
            duration_min=60,
            wait_min=1440,
            parallelizable=False,
            instrument_type="PCR",
        ),
        SchedulerStepInput(
            id="b",
            title="Step B",
            duration_min=60,
            wait_min=0,
            parallelizable=True,
            depends_on=["a"],
            instrument_type="PCR",
        ),
    ]
    instruments = [InstrumentInput(id="pcr1", name="PCR-1", category="PCR")]

    # 1. Forced fallback
    forced = optimize_weekly_schedule(
        steps=steps,
        week_start_date="2026-12-21",
        instruments=instruments,
        force_fallback=True,
    )
    assert forced["solver"] == "greedy_fallback"
    assert forced["status"] == "feasible"
    assert forced["fallback_reason"] == "forced_fallback"
    assert len(forced["scheduled_items"]) == 2
    by_id = {x["step_id"]: x for x in forced["scheduled_items"]}
    assert _iso_dt(by_id["b"]["start_time"]) >= _iso_dt(by_id["a"]["wait_end_time"])

    # 2. Simulated ImportError when importing ortools
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "ortools" or name.startswith("ortools."):
            raise ImportError("Simulated missing ortools")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    auto_fb = optimize_weekly_schedule(
        steps=steps,
        week_start_date="2026-12-21",
        instruments=instruments,
        force_fallback=False,
    )
    assert auto_fb["solver"] == "greedy_fallback"
    assert auto_fb["status"] == "feasible"
    assert auto_fb["fallback_reason"] == "ortools_unavailable"
    assert len(auto_fb["scheduled_items"]) == 2


def test_scheduler_api_optimize_and_commit_with_workspace_isolation(tmp_path: Path) -> None:
    _, client = _build_app_and_client(tmp_path, auth_mode="multi")

    reg_a = client.post(
        "/api/auth/register",
        json={
            "email": "sched_a@lab.org",
            "password": "password123",
            "display_name": "Alice",
            "workspace_name": "Lab A",
        },
    )
    assert reg_a.status_code == 201
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    reg_b = client.post(
        "/api/auth/register",
        json={
            "email": "sched_b@lab.org",
            "password": "password123",
            "display_name": "Bob",
            "workspace_name": "Lab B",
        },
    )
    assert reg_b.status_code == 201
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # Alice registers a qPCR instrument and a low-stock reagent
    inst = client.post(
        "/api/planning/instruments",
        headers=headers_a,
        json={"name": "Bio-Rad CFX96", "category": "qPCR Machine", "location": "Room 302"},
    )
    assert inst.status_code == 201
    client.post(
        "/api/planning/reagents",
        headers=headers_a,
        json={"name": "SYBR Master Mix", "quantity": 1.0, "unit": "mL"},
    )

    # Preview without commit -> DB runs remain empty
    opt_preview = client.post(
        "/api/scheduler/optimize",
        headers=headers_a,
        json={
            "week_start": "2026-12-21",
            "workday_start": "08:30",
            "workday_end": "18:00",
            "commit": False,
            "steps": [
                {
                    "id": "st1",
                    "title": "cDNA synthesis",
                    "phase": "prep",
                    "duration_min": 60,
                    "wait_min": 120,
                    "parallelizable": True,
                },
                {
                    "id": "st2",
                    "title": "RT-qPCR run",
                    "phase": "quantification",
                    "duration_min": 90,
                    "wait_min": 0,
                    "parallelizable": True,
                    "depends_on": ["st1"],
                    "instrument_type": "qPCR Machine",
                    "required_reagents": [
                        {"name": "SYBR Master Mix", "quantity": 5.0, "unit": "mL"}
                    ],
                },
            ],
        },
    )
    assert opt_preview.status_code == 200
    body = opt_preview.json()
    assert body["solver"] == "ortools_cp_sat"
    assert body["committed"] is False
    assert len(body["scheduled_items"]) == 2
    assert any(w["severity"] == "low_stock" for w in body["reagent_warnings"])
    assert client.get("/api/planning/runs", headers=headers_a).json() == []

    # Commit=True persists ExperimentRuns in Alice's workspace only
    opt_commit = client.post(
        "/api/scheduler/optimize",
        headers=headers_a,
        json={
            "week_start": "2026-12-21",
            "commit": True,
            "steps": [
                {"id": "st1", "title": "cDNA synthesis", "duration_min": 60},
                {
                    "id": "st2",
                    "title": "RT-qPCR run",
                    "duration_min": 90,
                    "depends_on": ["st1"],
                    "instrument_type": "qPCR Machine",
                },
            ],
        },
    )
    assert opt_commit.status_code == 200
    assert opt_commit.json()["committed"] is True
    assert len(opt_commit.json()["committed_runs"]) == 2
    assert len(client.get("/api/planning/runs", headers=headers_a).json()) == 2
    # Bob sees zero runs
    assert client.get("/api/planning/runs", headers=headers_b).json() == []


def test_watch_ingest_memory_hook_and_workspace_isolation(tmp_path: Path) -> None:
    app, client = _build_app_and_client(tmp_path, auth_mode="multi")

    reg_a = client.post(
        "/api/auth/register",
        json={
            "email": "watch_a@lab.org",
            "password": "password123",
            "display_name": "Alice",
            "workspace_name": "Watch Lab A",
        },
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

    reg_b = client.post(
        "/api/auth/register",
        json={
            "email": "watch_b@lab.org",
            "password": "password123",
            "display_name": "Bob",
            "workspace_name": "Watch Lab B",
        },
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # Alice creates an ExperimentRun
    run_resp = client.post(
        "/api/planning/runs",
        headers=headers_a,
        json={
            "title": "Arabidopsis Salt qPCR Run",
            "start_time": "2026-12-22T09:00:00Z",
            "end_time": "2026-12-22T10:30:00Z",
        },
    )
    assert run_resp.status_code == 201
    run_id_a = run_resp.json()["id"]

    asm_payload = {
        "schema": "plantlab.asm.v1",
        "parser": "biorad_cfx_qpcr",
        "instrument": {
            "name": "Bio-Rad CFX96",
            "vendor": "Bio-Rad",
            "type": "qpcr",
        },
        "source_file": {
            "filename": "cfx96_salt_plate1.csv",
            "byte_size": 512,
            "sha256": hashlib.sha256(b"cfx96_salt_plate1.csv").hexdigest(),
            "mime_type": "text/csv",
            "detected_at": "2026-12-22T10:35:00+00:00",
        },
        "metadata": {"run": "salt_150mM"},
        "measurements": [
            {"well": "A01", "sample": "Col-0", "target": "AT1G01010", "cq": 20.0},
            {"well": "A02", "sample": "Col-0", "target": "AT1G01010", "cq": 22.0},
            {"well": "B01", "sample": "Mut1", "target": "ACTIN2", "cq": 18.0},
        ],
        "summary": {"row_count": 3},
    }

    # Bob cannot attach an ingest to Alice's experiment_run_id (workspace isolation -> 404)
    cross_ingest = client.post(
        "/api/watch/ingest",
        headers=headers_b,
        json={"asm": asm_payload, "experiment_run_id": run_id_a},
    )
    assert cross_ingest.status_code == 404

    # Alice ingests linked to her run
    ingest_a = client.post(
        "/api/watch/ingest",
        headers=headers_a,
        json={"asm": asm_payload, "experiment_run_id": run_id_a},
    )
    assert ingest_a.status_code == 201
    ing_body = ingest_a.json()
    assert ing_body["linked_run_updated"] is True
    assert ing_body["summary_stats"]["row_count"] == 3
    assert ing_body["summary_stats"]["sample_count"] == 2
    assert ing_body["summary_stats"]["target_count"] == 2
    assert ing_body["summary_stats"]["metrics"]["cq"] == {
        "count": 3,
        "min": 18.0,
        "max": 22.0,
        "mean": 20.0,
    }
    assert ing_body["ai_review"]["mode"] == "deterministic"
    assert "cfx96_salt_plate1.csv" in ing_body["ai_review"]["summary"]

    # Verify ExperimentRun columns (result_files_json, actual_params_json, ai_reviews_json) updated
    with app.state.session_factory() as db:
        run_obj = db.scalar(select(ExperimentRun).where(ExperimentRun.id == run_id_a))
        assert run_obj is not None
        result_files = json.loads(run_obj.result_files_json)
        actual_params = json.loads(run_obj.actual_params_json)
        ai_reviews = json.loads(run_obj.ai_reviews_json)
        assert len(result_files) == 1
        assert result_files[0]["filename"] == "cfx96_salt_plate1.csv"
        assert actual_params["parser"] == "biorad_cfx_qpcr"
        assert len(ai_reviews) == 1
        assert ai_reviews[0]["mode"] == "deterministic"

    # Alice also ingests an unlinked raw_manifest (direct flat payload form)
    raw_manifest_flat = {
        "schema": "plantlab.asm.v1",
        "parser": "raw_manifest",
        "instrument": {"name": "Gel Imager", "vendor": None, "type": "raw_attachment"},
        "source_file": {
            "filename": "gel_band_01.tif",
            "byte_size": 2048,
            "sha256": hashlib.sha256(b"gel_band_01.tif").hexdigest(),
            "mime_type": "image/tiff",
            "detected_at": "2026-12-22T11:00:00+00:00",
        },
        "measurements": [],
    }
    ingest_raw = client.post("/api/watch/ingest", headers=headers_a, json=raw_manifest_flat)
    assert ingest_raw.status_code == 201
    assert ingest_raw.json()["linked_run_updated"] is False
    assert ingest_raw.json()["summary_stats"]["row_count"] == 0

    # Recent listing respects workspace isolation
    recent_a = client.get("/api/watch/recent", headers=headers_a)
    assert recent_a.status_code == 200
    assert len(recent_a.json()) == 2

    recent_b = client.get("/api/watch/recent", headers=headers_b)
    assert recent_b.status_code == 200
    assert recent_b.json() == []
