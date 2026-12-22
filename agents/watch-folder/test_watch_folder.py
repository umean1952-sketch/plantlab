"""Unit tests for PlantLab Watch Folder parsers and deduplicated CLI scanner."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from parsers import SCHEMA_VERSION, parse_instrument_file
from watcher import DedupeState, main as watcher_main, scan_directory_once


def test_parse_biorad_cfx_qpcr_csv(tmp_path: Path) -> None:
    csv_file = tmp_path / "cfx96_salt_stress_qpcr.csv"
    csv_file.write_text(
        "\n".join(
            [
                "Run Started,2026-12-22 09:00:00",
                "Instrument,Bio-Rad CFX96",
                "",
                "Well,Fluor,Target,Content,Sample,Cq,Cq Mean",
                "A01,SYBR,AT1G01010,Unkn,Col-0_Ctrl,21.40,21.50",
                "A02,SYBR,AT1G01010,Unkn,Col-0_Ctrl,21.60,21.50",
                "B01,SYBR,ACTIN2,Unkn,Col-0_Ctrl,18.25,",
                "C01,SYBR,AT1G01010,NTC,Water,N/A,",
            ]
        ),
        encoding="utf-8",
    )

    result = parse_instrument_file(csv_file)
    assert result["schema"] == SCHEMA_VERSION
    assert result["parser"] == "biorad_cfx_qpcr"
    assert result["instrument"]["type"] == "qpcr"
    assert result["source_file"]["filename"] == csv_file.name
    assert result["source_file"]["sha256"] == hashlib.sha256(csv_file.read_bytes()).hexdigest()
    assert len(result["measurements"]) == 4

    first = result["measurements"][0]
    assert first["well"] == "A01"
    assert first["sample"] == "Col-0_Ctrl"
    assert first["target"] == "AT1G01010"
    assert first["cq"] == 21.4
    assert first["cq_mean"] == 21.5

    # Missing Cq Mean populated from group mean
    actin = result["measurements"][2]
    assert actin["cq"] == 18.25
    assert actin["cq_mean"] == 18.25

    # N/A remains None (never fabricated)
    ntc = result["measurements"][3]
    assert ntc["cq"] is None


def test_parse_nanodrop_tsv_and_plate_reader_csv(tmp_path: Path) -> None:
    tsv_file = tmp_path / "nanodrop_rna_qc.tsv"
    tsv_file.write_text(
        "\n".join(
            [
                "Sample ID\tNucleic Acid(ng/uL)\tA260\tA280\t260/280\t260/230",
                "WT_Rep1\t425.6\t10.64\t5.12\t2.08\t2.15",
                "Mut_Rep1\t389.2\t9.73\t4.75\t2.05\t2.02",
            ]
        ),
        encoding="utf-8",
    )

    nd = parse_instrument_file(tsv_file)
    assert nd["schema"] == SCHEMA_VERSION
    assert nd["parser"] == "plate_reader_uvvis"
    assert nd["instrument"]["type"] == "uv_vis_plate_reader"
    assert len(nd["measurements"]) == 2
    assert nd["measurements"][0]["sample"] == "WT_Rep1"
    assert nd["measurements"][0]["concentration"] == 425.6
    assert nd["measurements"][0]["concentration_unit"] == "ng/uL"
    assert nd["measurements"][0]["a260_280"] == 2.08

    plate_csv = tmp_path / "plate_od600.csv"
    plate_csv.write_text(
        "Sample,Wavelength,Absorbance\nAgro_GV3101_1,600,0.84\nAgro_GV3101_2,600,0.91\n",
        encoding="utf-8",
    )
    pr = parse_instrument_file(plate_csv)
    assert pr["parser"] == "plate_reader_uvvis"
    assert pr["measurements"][0]["wavelength_nm"] == 600.0
    assert pr["measurements"][0]["absorbance"] == 0.84


def test_parse_agilent_thermo_xml_and_generic_csv(tmp_path: Path) -> None:
    xml_file = tmp_path / "agilent_hplc_summary.xml"
    xml_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<ChromatogramReport instrument="Agilent 1260 Infinity II">
  <Summary>
    <Method>ABA_Hormone_LCMS</Method>
    <Operator>LiLab</Operator>
  </Summary>
  <Peaks>
    <Peak id="1">
      <Compound>ABA</Compound>
      <RetentionTime>6.42</RetentionTime>
      <Area>18420.5</Area>
    </Peak>
    <Peak id="2">
      <Compound>JA</Compound>
      <RetentionTime>9.15</RetentionTime>
      <Area>11230.0</Area>
    </Peak>
  </Peaks>
</ChromatogramReport>
""",
        encoding="utf-8",
    )

    xml_res = parse_instrument_file(xml_file)
    assert xml_res["schema"] == SCHEMA_VERSION
    assert xml_res["parser"] == "agilent_thermo_generic"
    assert xml_res["instrument"]["vendor"] == "Agilent"
    assert xml_res["metadata"]["method"] == "ABA_Hormone_LCMS"
    assert len(xml_res["measurements"]) == 2
    assert xml_res["measurements"][0]["compound"] == "ABA"
    assert xml_res["measurements"][0]["area"] == 18420.5

    generic_csv = tmp_path / "thermo_peak_table.csv"
    generic_csv.write_text(
        "Peak,Compound,RT_min,Peak_Area\n1,IAA,4.12,9500.2\n2,SA,7.88,15400.8\n",
        encoding="utf-8",
    )
    csv_res = parse_instrument_file(generic_csv)
    assert csv_res["parser"] == "agilent_thermo_generic"
    assert csv_res["instrument"]["vendor"] == "Thermo Fisher"
    assert len(csv_res["measurements"]) == 2
    assert csv_res["measurements"][1]["peak_area"] == 15400.8


def test_parse_raw_manifest_fallback_without_fabricating_readings(tmp_path: Path) -> None:
    gel_tif = tmp_path / "western_blot_gel.tif"
    raw_bytes = b"II*\x00\x08\x00\x00\x00FAKE_TIFF_HEADER_BYTES"
    gel_tif.write_bytes(raw_bytes)

    res = parse_instrument_file(gel_tif, instrument_name="Tanon Gel Imager")
    assert res["schema"] == SCHEMA_VERSION
    assert res["parser"] == "raw_manifest"
    assert res["instrument"]["name"] == "Tanon Gel Imager"
    assert res["instrument"]["type"] == "raw_attachment"
    assert res["measurements"] == []
    assert res["summary"]["row_count"] == 0
    assert res["source_file"]["filename"] == "western_blot_gel.tif"
    assert res["source_file"]["byte_size"] == len(raw_bytes)
    assert res["source_file"]["sha256"] == hashlib.sha256(raw_bytes).hexdigest()
    assert res["source_file"]["mime_type"] == "image/tiff"
    assert res["source_file"]["detected_at"]

    pdf_file = tmp_path / "instrument_report.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n%EOF\n")
    pdf_res = parse_instrument_file(pdf_file)
    assert pdf_res["parser"] == "raw_manifest"
    assert pdf_res["measurements"] == []
    assert pdf_res["source_file"]["mime_type"] == "application/pdf"


def test_watcher_dedupe_state_and_once_mode(tmp_path: Path) -> None:
    watch_dir = tmp_path / "exports"
    watch_dir.mkdir()
    csv_file = watch_dir / "qpcr_run1.csv"
    csv_file.write_text("Well,Sample,Target,Cq\nA01,WT,AT1G01010,20.5\n", encoding="utf-8")
    gel_file = watch_dir / "gel.tiff"
    gel_file.write_bytes(b"TIFFDATA")

    state_file = watch_dir / ".plantlab-watch-state.json"
    state = DedupeState(state_file)
    uploaded_payloads: list[dict[str, Any]] = []

    def fake_uploader(
        api_url: str,
        payload: dict[str, Any],
        token: str | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        uploaded_payloads.append(payload)
        return {"id": f"ing_{len(uploaded_payloads)}"}

    # First scan uploads both files
    first_run = scan_directory_once(
        watch_dir=watch_dir,
        state=state,
        api_url="http://localhost:8000",
        instrument="Lab CFX",
        run_id="run_123",
        uploader=fake_uploader,
    )
    assert sum(1 for r in first_run if r["status"] == "uploaded") == 2
    assert len(uploaded_payloads) == 2
    assert all(p["experiment_run_id"] == "run_123" for p in uploaded_payloads)

    # Reload state from disk and re-scan -> both skipped as duplicates
    state_reloaded = DedupeState(state_file)
    second_run = scan_directory_once(
        watch_dir=watch_dir,
        state=state_reloaded,
        api_url="http://localhost:8000",
        uploader=fake_uploader,
    )
    assert all(r["status"] == "skipped_duplicate" for r in second_run)
    assert len(uploaded_payloads) == 2

    # Dry-run CLI exit code 0
    exit_code = watcher_main(["--watch-dir", str(watch_dir), "--once", "--dry-run"])
    assert exit_code == 0
