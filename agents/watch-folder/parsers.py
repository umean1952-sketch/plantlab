"""Instrument export parsers emitting simplified ASM-inspired JSON (plantlab.asm.v1).

Supported formats:
1. Bio-Rad CFX qPCR CSV (Well, Sample, Target, Cq/Ct, Cq Mean/Ct Mean)
2. Plate reader / UV-Vis / NanoDrop CSV/TSV (Sample, Wavelength, Absorbance, Concentration, A260/280)
3. Agilent / Thermo generic CSV / XML summary (metadata key-values + measurement rows)
4. Raw manifest fallback (TIFF/gel images, PDFs, unknown binaries): records filename, byte_size,
   sha256, mime_type, detected_at without ever fabricating readings.
"""

from __future__ import annotations

import csv
import hashlib
import io
import mimetypes
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

SCHEMA_VERSION = "plantlab.asm.v1"

TEXT_EXTENSIONS = {".csv", ".tsv", ".txt", ".xml"}
RAW_BINARY_EXTENSIONS = {
    ".tif",
    ".tiff",
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".gif",
    ".pdf",
    ".raw",
    ".d",
    ".qgd",
    ".pcrd",
    ".eds",
    ".bin",
    ".zip",
}

_NULL_TOKENS = {"", "na", "n/a", "nan", "null", "none", "undetermined", "-", "--"}


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".tsv":
        return "text/tab-separated-values"
    if ext == ".csv":
        return "text/csv"
    if ext == ".xml":
        return "application/xml"
    if ext in (".tif", ".tiff"):
        return "image/tiff"
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    if text.lower() in _NULL_TOKENS:
        return None
    # Strip trailing % or unit noise only if pure numeric with comma decimal not ambiguous
    cleaned = text.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", header.strip().lower()).strip("_")


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _build_source_file_info(
    path: Path, raw: bytes, detected_at: str | None = None
) -> dict[str, Any]:
    return {
        "filename": path.name,
        "byte_size": len(raw),
        "sha256": _sha256_bytes(raw),
        "mime_type": _guess_mime(path),
        "detected_at": detected_at or datetime.now(timezone.utc).isoformat(),
    }


def _decode_text(raw: bytes) -> str | None:
    if b"\x00" in raw[:4096]:
        return None
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _detect_delimiter(lines: list[str], ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    sample = "\n".join(lines[:15])
    tab_count = sample.count("\t")
    comma_count = sample.count(",")
    if tab_count > comma_count and tab_count >= 2:
        return "\t"
    return ","


def _find_table_header(
    rows: list[list[str]],
) -> tuple[int, list[str], dict[str, str]]:
    """Locate the table header row and capture any preceding key-value preamble lines."""
    metadata: dict[str, str] = {}
    for idx, row in enumerate(rows):
        non_empty = [c.strip() for c in row if c.strip()]
        if not non_empty:
            continue
        # Detect typical 2-column preamble metadata before a wider table header
        if len(non_empty) >= 3:
            # Check if this row looks like a header (mostly non-numeric strings)
            numeric_cells = sum(1 for c in non_empty if _to_float(c) is not None)
            if numeric_cells < len(non_empty) / 2:
                return idx, [c.strip() for c in row], metadata
        if len(non_empty) == 2 and idx + 1 < len(rows):
            next_non_empty = [c.strip() for c in rows[idx + 1] if c.strip()]
            if len(next_non_empty) >= 3:
                metadata[non_empty[0].rstrip(":")] = non_empty[1]
                continue
            # Also handle multi-line 2-col metadata
            if _to_float(non_empty[0]) is None and not re.search(
                r"^(sample|well|wavelength|target|peak)", non_empty[0], re.I
            ):
                metadata[non_empty[0].rstrip(":")] = non_empty[1]
                continue
            return idx, [c.strip() for c in row], metadata
        if len(non_empty) == 1 and ":" in non_empty[0]:
            k, v = non_empty[0].split(":", 1)
            metadata[k.strip()] = v.strip()
            continue

    # Fallback: first non-empty row with >=2 cells
    for idx, row in enumerate(rows):
        if sum(1 for c in row if c.strip()) >= 2:
            return idx, [c.strip() for c in row], metadata
    return -1, [], metadata


def _is_biorad_qpcr(norm_headers: list[str], filename: str, metadata: dict[str, str]) -> bool:
    hset = set(norm_headers)
    has_cq = any(h in hset for h in ("cq", "ct", "cq_mean", "ct_mean"))
    has_target_or_well = any(h in hset for h in ("target", "well", "fluor", "gene"))
    if has_cq and has_target_or_well:
        return True
    hint = f"{filename} {' '.join(metadata.values())}".lower()
    return ("cfx" in hint or "biorad" in hint or "bio-rad" in hint) and has_cq


def _parse_biorad_qpcr(
    headers: list[str],
    data_rows: list[list[str]],
    metadata: dict[str, str],
    source_file: dict[str, Any],
    instrument_override: str | None,
) -> dict[str, Any]:
    norm_headers = [_norm_header(h) for h in headers]

    def col_idx(*candidates: str) -> int | None:
        for cand in candidates:
            if cand in norm_headers:
                return norm_headers.index(cand)
        return None

    well_i = col_idx("well", "well_position")
    sample_i = col_idx("sample", "sample_name", "sample_id")
    target_i = col_idx("target", "target_name", "gene")
    fluor_i = col_idx("fluor", "dye", "reporter")
    content_i = col_idx("content", "task")
    cq_i = col_idx("cq", "ct")
    cq_mean_i = col_idx("cq_mean", "ct_mean", "mean_cq", "mean_ct")
    cq_sd_i = col_idx("cq_stddev", "cq_std_dev", "ct_sd", "cq_sd")

    measurements: list[dict[str, Any]] = []
    grouped_cq: dict[tuple[str, str], list[float]] = defaultdict(list)

    for row in data_rows:
        if not any(c.strip() for c in row):
            continue

        def cell(i: int | None) -> str | None:
            if i is None or i >= len(row):
                return None
            val = row[i].strip()
            return val if val else None

        sample = cell(sample_i)
        target = cell(target_i)
        well = cell(well_i)
        cq_val = _to_float(cell(cq_i))
        cq_mean_val = _to_float(cell(cq_mean_i))
        cq_sd_val = _to_float(cell(cq_sd_i))

        if well is None and sample is None and target is None and cq_val is None:
            continue

        entry: dict[str, Any] = {
            "well": well,
            "sample": sample,
            "target": target,
            "fluor": cell(fluor_i),
            "content": cell(content_i),
            "cq": cq_val,
            "cq_mean": cq_mean_val,
        }
        if cq_sd_val is not None:
            entry["cq_stddev"] = cq_sd_val

        measurements.append(entry)
        if cq_val is not None:
            grouped_cq[(sample or "unknown", target or "unknown")].append(cq_val)

    # Populate missing cq_mean from replicate group means if absent in export
    group_means: list[dict[str, Any]] = []
    mean_lookup: dict[tuple[str, str], float] = {}
    for (s_name, t_name), vals in sorted(grouped_cq.items()):
        mean_v = round(sum(vals) / len(vals), 4)
        mean_lookup[(s_name, t_name)] = mean_v
        group_means.append(
            {
                "sample": s_name,
                "target": t_name,
                "n": len(vals),
                "cq_mean": mean_v,
                "cq_min": round(min(vals), 4),
                "cq_max": round(max(vals), 4),
            }
        )

    for m in measurements:
        if m["cq_mean"] is None:
            key = (m["sample"] or "unknown", m["target"] or "unknown")
            if key in mean_lookup:
                m["cq_mean"] = mean_lookup[key]

    return {
        "schema": SCHEMA_VERSION,
        "parser": "biorad_cfx_qpcr",
        "instrument": {
            "name": instrument_override or metadata.get("Instrument") or "Bio-Rad CFX qPCR",
            "vendor": "Bio-Rad",
            "type": "qpcr",
        },
        "source_file": source_file,
        "metadata": metadata,
        "measurements": measurements,
        "summary": {
            "row_count": len(measurements),
            "sample_target_means": group_means,
        },
    }


def _is_plate_or_uvvis(norm_headers: list[str], filename: str, metadata: dict[str, str]) -> bool:
    hset = set(norm_headers)
    uv_markers = (
        "a260",
        "a280",
        "260_280",
        "a260_280",
        "a260_a280",
        "260_230",
        "a260_230",
        "absorbance",
        "wavelength",
        "wavelength_nm",
        "od600",
        "od_600",
        "nucleic_acid_ng_ul",
        "nucleic_acid",
        "conc",
        "concentration",
    )
    if any(m in hset for m in uv_markers):
        return True
    if any(
        "260" in h or "absorb" in h or "wavelength" in h or "nucleic_acid" in h or "od600" in h
        for h in norm_headers
    ):
        return True
    hint = f"{filename} {' '.join(metadata.values())}".lower()
    return any(k in hint for k in ("nanodrop", "uv-vis", "uvvis", "plate_reader", "platereader", "spectrophotometer"))


def _parse_plate_or_uvvis(
    headers: list[str],
    data_rows: list[list[str]],
    metadata: dict[str, str],
    source_file: dict[str, Any],
    instrument_override: str | None,
) -> dict[str, Any]:
    norm_headers = [_norm_header(h) for h in headers]

    def find_col(patterns: tuple[str, ...]) -> int | None:
        for pat in patterns:
            for idx, nh in enumerate(norm_headers):
                if nh == pat or pat in nh:
                    return idx
        return None

    sample_i = find_col(("sample_id", "sample_name", "sample", "well"))
    well_i = find_col(("well", "well_position"))
    wl_i = find_col(("wavelength_nm", "wavelength", "lambda"))
    abs_i = find_col(("absorbance", "od600", "od_600", "abs"))
    conc_i = find_col(("nucleic_acid", "concentration", "conc"))
    a260_i = find_col(("a260",))
    a280_i = find_col(("a280",))
    ratio_260_280_i = find_col(("a260_280", "a260_a280", "260_280"))
    ratio_260_230_i = find_col(("a260_230", "a260_a230", "260_230"))
    unit_i = find_col(("unit", "units"))

    # Avoid matching A260/280 ratio column as plain A260 or A280
    if a260_i is not None and "280" in norm_headers[a260_i]:
        a260_i = next((i for i, nh in enumerate(norm_headers) if nh in ("a260", "a_260", "abs_260")), None)
    if a280_i is not None and "260" in norm_headers[a280_i]:
        a280_i = next((i for i, nh in enumerate(norm_headers) if nh in ("a280", "a_280", "abs_280")), None)

    # Extract concentration unit hint from header e.g. "Nucleic Acid(ng/uL)"
    conc_unit_from_header: str | None = None
    if conc_i is not None:
        m = re.search(r"\(([^)]+)\)", headers[conc_i])
        if m:
            conc_unit_from_header = m.group(1).strip()

    measurements: list[dict[str, Any]] = []
    for row in data_rows:
        if not any(c.strip() for c in row):
            continue

        def cell(i: int | None) -> str | None:
            if i is None or i >= len(row):
                return None
            val = row[i].strip()
            return val if val else None

        sample = cell(sample_i)
        well = cell(well_i) if well_i != sample_i else None
        wavelength = _to_float(cell(wl_i))
        absorbance = _to_float(cell(abs_i))
        concentration = _to_float(cell(conc_i))
        a260 = _to_float(cell(a260_i))
        a280 = _to_float(cell(a280_i))
        a260_280 = _to_float(cell(ratio_260_280_i))
        a260_230 = _to_float(cell(ratio_260_230_i))

        if a260_280 is None and a260 is not None and a280 is not None and a280 != 0:
            a260_280 = round(a260 / a280, 4)

        entry: dict[str, Any] = {
            "sample": sample,
        }
        if well is not None:
            entry["well"] = well
        if wavelength is not None:
            entry["wavelength_nm"] = wavelength
        if absorbance is not None:
            entry["absorbance"] = absorbance
        if concentration is not None:
            entry["concentration"] = concentration
            entry["concentration_unit"] = cell(unit_i) or conc_unit_from_header
        if a260 is not None:
            entry["a260"] = a260
        if a280 is not None:
            entry["a280"] = a280
        if a260_280 is not None:
            entry["a260_280"] = a260_280
        if a260_230 is not None:
            entry["a260_230"] = a260_230

        # Skip completely empty rows
        if len(entry) == 1 and entry["sample"] is None:
            continue
        measurements.append(entry)

    vendor = "Thermo Fisher" if "nanodrop" in source_file["filename"].lower() else "Plate Reader / UV-Vis"
    default_name = "NanoDrop Spectrophotometer" if vendor == "Thermo Fisher" else "Plate Reader / UV-Vis"

    return {
        "schema": SCHEMA_VERSION,
        "parser": "plate_reader_uvvis",
        "instrument": {
            "name": instrument_override or metadata.get("Instrument") or default_name,
            "vendor": vendor,
            "type": "uv_vis_plate_reader",
        },
        "source_file": source_file,
        "metadata": metadata,
        "measurements": measurements,
        "summary": {
            "row_count": len(measurements),
        },
    }


def _parse_generic_csv(
    headers: list[str],
    data_rows: list[list[str]],
    metadata: dict[str, str],
    source_file: dict[str, Any],
    instrument_override: str | None,
) -> dict[str, Any]:
    norm_headers = [_norm_header(h) or f"col_{idx}" for idx, h in enumerate(headers)]
    measurements: list[dict[str, Any]] = []

    for row in data_rows:
        if not any(c.strip() for c in row):
            continue
        rec: dict[str, Any] = {}
        for idx, key in enumerate(norm_headers):
            raw_val = row[idx].strip() if idx < len(row) else ""
            if raw_val == "":
                continue
            num = _to_float(raw_val)
            rec[key] = num if num is not None else raw_val
        if rec:
            measurements.append(rec)

    hint = f"{source_file['filename']} {' '.join(metadata.values())}".lower()
    if "agilent" in hint:
        vendor = "Agilent"
    elif "thermo" in hint or "chromeleon" in hint or "xcalibur" in hint:
        vendor = "Thermo Fisher"
    else:
        vendor = "Generic Analytical"

    return {
        "schema": SCHEMA_VERSION,
        "parser": "agilent_thermo_generic",
        "instrument": {
            "name": instrument_override or metadata.get("Instrument") or f"{vendor} Instrument",
            "vendor": vendor,
            "type": "generic_analytical",
        },
        "source_file": source_file,
        "metadata": metadata,
        "measurements": measurements,
        "summary": {
            "row_count": len(measurements),
            "columns": norm_headers,
        },
    }


def _parse_xml_summary(
    text: str,
    source_file: dict[str, Any],
    instrument_override: str | None,
) -> dict[str, Any] | None:
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None

    metadata: dict[str, str] = {}
    measurements: list[dict[str, Any]] = []

    # Collect root attributes as metadata
    for k, v in root.attrib.items():
        metadata[_norm_header(k)] = v.strip()

    row_tags = {
        "row",
        "record",
        "peak",
        "sample",
        "result",
        "measurement",
        "compound",
        "injection",
        "well",
        "item",
    }

    def elem_to_record(elem: ET.Element) -> dict[str, Any]:
        rec: dict[str, Any] = {}
        for ak, av in elem.attrib.items():
            key = _norm_header(ak)
            num = _to_float(av)
            rec[key] = num if num is not None else av.strip()
        for child in elem:
            if len(child) == 0:
                key = _norm_header(_strip_ns(child.tag))
                val_txt = (child.text or "").strip()
                if val_txt:
                    num = _to_float(val_txt)
                    rec[key] = num if num is not None else val_txt
        return rec

    def walk(node: ET.Element, depth: int = 0) -> None:
        children = list(node)
        if not children:
            return
        # Detect repeating sibling group of structured rows
        tag_counts: dict[str, int] = defaultdict(int)
        for ch in children:
            tag_counts[_strip_ns(ch.tag).lower()] += 1

        for ch in children:
            tag_l = _strip_ns(ch.tag).lower()
            has_leaf_children = any(len(gc) == 0 for gc in ch)
            if (tag_l in row_tags or tag_counts[tag_l] >= 2) and (has_leaf_children or ch.attrib):
                rec = elem_to_record(ch)
                if rec:
                    measurements.append(rec)
                continue
            if len(ch) == 0:
                val_txt = (ch.text or "").strip()
                if val_txt:
                    metadata[_norm_header(_strip_ns(ch.tag))] = val_txt
            else:
                # Recurse into containers like <Summary>, <Peaks>, <Samples>
                for ak, av in ch.attrib.items():
                    metadata[f"{_norm_header(_strip_ns(ch.tag))}_{_norm_header(ak)}"] = av.strip()
                walk(ch, depth + 1)

    walk(root)

    hint = f"{source_file['filename']} {' '.join(metadata.values())}".lower()
    if "agilent" in hint:
        vendor = "Agilent"
    elif "thermo" in hint:
        vendor = "Thermo Fisher"
    else:
        vendor = "Generic Analytical"

    return {
        "schema": SCHEMA_VERSION,
        "parser": "agilent_thermo_generic",
        "instrument": {
            "name": instrument_override or metadata.get("instrument") or f"{vendor} XML Summary",
            "vendor": vendor,
            "type": "generic_analytical",
        },
        "source_file": source_file,
        "metadata": metadata,
        "measurements": measurements,
        "summary": {
            "row_count": len(measurements),
            "root_tag": _strip_ns(root.tag),
        },
    }


def _build_raw_manifest(
    source_file: dict[str, Any],
    instrument_override: str | None,
    reason: str = "unsupported_or_binary_format",
) -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "parser": "raw_manifest",
        "instrument": {
            "name": instrument_override or "Lab Instrument Attachment",
            "vendor": None,
            "type": "raw_attachment",
        },
        "source_file": source_file,
        "metadata": {
            "raw_only": True,
            "fallback_reason": reason,
        },
        "measurements": [],
        "summary": {
            "row_count": 0,
        },
    }


def parse_instrument_file(
    file_path: str | Path,
    instrument_name: str | None = None,
    detected_at: str | None = None,
) -> dict[str, Any]:
    """Parse an instrument export file into a plantlab.asm.v1 JSON dictionary.

    Never fabricates readings for unsupported formats, gel images, TIFFs, or PDFs.
    """
    path = Path(file_path)
    raw = path.read_bytes()
    source_file = _build_source_file_info(path, raw, detected_at=detected_at)
    ext = path.suffix.lower()

    if ext in RAW_BINARY_EXTENSIONS or ext not in TEXT_EXTENSIONS:
        return _build_raw_manifest(source_file, instrument_name, reason=f"raw_extension:{ext or 'none'}")

    text = _decode_text(raw)
    if text is None or not text.strip():
        return _build_raw_manifest(source_file, instrument_name, reason="unreadable_or_empty_text")

    if ext == ".xml" or text.lstrip().startswith("<?xml"):
        xml_result = _parse_xml_summary(text, source_file, instrument_name)
        if xml_result is not None:
            return xml_result
        return _build_raw_manifest(source_file, instrument_name, reason="invalid_xml")

    lines = [ln for ln in text.splitlines() if ln.strip()]
    delimiter = _detect_delimiter(lines, ext)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    header_idx, headers, metadata = _find_table_header(rows)

    if header_idx < 0 or len(headers) < 2:
        return _build_raw_manifest(source_file, instrument_name, reason="no_structured_table")

    data_rows = rows[header_idx + 1 :]
    norm_headers = [_norm_header(h) for h in headers]

    if _is_biorad_qpcr(norm_headers, path.name, metadata):
        return _parse_biorad_qpcr(headers, data_rows, metadata, source_file, instrument_name)

    if _is_plate_or_uvvis(norm_headers, path.name, metadata):
        return _parse_plate_or_uvvis(headers, data_rows, metadata, source_file, instrument_name)

    return _parse_generic_csv(headers, data_rows, metadata, source_file, instrument_name)
