"""Experiment planning services: method-to-steps builder, instrument clash checker, and OCR staging parser."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExperimentRun
from app.schemas import OcrPreviewItem

METHOD_STEP_TEMPLATES: list[tuple[re.Pattern[str], list[dict[str, Any]]]] = [
    (
        re.compile(r"crispr|cas9|cas12a|base\s+edit|prime\s+edit", re.I),
        [
            {
                "title": "Design sgRNA & Golden Gate vector assembly",
                "description": "Select 20 bp protospacers with minimal off-target score and clone into plant CRISPR binary vector.",
                "duration_minutes": 90,
                "instrument_category": "PCR / Thermal Cycler",
                "reagents_needed": ["BsaI restriction enzyme", "T4 DNA Ligase", "sgRNA oligos"],
            },
            {
                "title": "Colony PCR & Sanger confirmation",
                "description": "Verify sgRNA insertion in E. coli and transform verified binary plasmid into Agrobacterium GV3101/EHA105.",
                "duration_minutes": 60,
                "instrument_category": "PCR / Thermal Cycler",
                "reagents_needed": ["Taq Master Mix", "Kanamycin", "Rifampicin"],
            },
        ],
    ),
    (
        re.compile(r"agrobacterium|floral\s+dip|agroinfiltration", re.I),
        [
            {
                "title": "Agrobacterium culture & resuspension",
                "description": "Grow Agrobacterium overnight at 28°C to OD600 0.8–1.0 and resuspend in infiltration/sucrose buffer.",
                "duration_minutes": 60,
                "instrument_category": "Shaking Incubator",
                "reagents_needed": ["LB medium", "Acetosyringone", "MES buffer", "Silwet L-77"],
            },
            {
                "title": "Plant transformation / agroinfiltration",
                "description": "Perform floral dip (Arabidopsis) or needleless syringe leaf infiltration (N. benthamiana) and keep plants humid overnight.",
                "duration_minutes": 90,
                "instrument_category": "Growth Chamber",
                "reagents_needed": ["Healthy host plants"],
            },
        ],
    ),
    (
        re.compile(r"rna-?seq|transcriptom|scrna", re.I),
        [
            {
                "title": "Total plant RNA extraction & DNase treatment",
                "description": "Grind flash-frozen plant tissue in liquid nitrogen, isolate total RNA, and remove genomic DNA.",
                "duration_minutes": 90,
                "instrument_category": "Centrifuge",
                "reagents_needed": ["TRIzol / Plant RNA Kit", "DNase I", "RNase-free water"],
            },
            {
                "title": "RNA quality control (NanoDrop / Bioanalyzer)",
                "description": "Confirm A260/280 and RIN >= 7.0 before strand-specific mRNA library construction.",
                "duration_minutes": 45,
                "instrument_category": "Spectrophotometer / Bioanalyzer",
                "reagents_needed": ["RNA QC chip / reagents"],
            },
        ],
    ),
    (
        re.compile(r"rt-?qpcr|real-?time\s+pcr", re.I),
        [
            {
                "title": "cDNA first-strand synthesis",
                "description": "Reverse-transcribe 1 µg DNase-treated RNA using oligo(dT) primers.",
                "duration_minutes": 60,
                "instrument_category": "PCR / Thermal Cycler",
                "reagents_needed": ["Reverse Transcriptase Kit", "RNase-free water"],
            },
            {
                "title": "RT-qPCR plate run (3 biological x 3 technical replicates)",
                "description": "Run SYBR Green qPCR with reference gene (e.g., ACTIN2 / UBQ10) and target primers.",
                "duration_minutes": 90,
                "instrument_category": "qPCR Machine",
                "reagents_needed": ["SYBR Green Master Mix", "Gene-specific primers"],
            },
        ],
    ),
    (
        re.compile(r"chip-?seq|cut&tag|cut&run|dap-?seq|atac-?seq", re.I),
        [
            {
                "title": "Crosslinking / nuclei isolation & chromatin shearing",
                "description": "Isolate intact plant nuclei and shear or tagment chromatin to 200–500 bp fragments.",
                "duration_minutes": 120,
                "instrument_category": "Sonicator / Centrifuge",
                "reagents_needed": ["Formaldehyde", "Glycine", "Protease Inhibitor Cocktail"],
            },
            {
                "title": "Immunoprecipitation / binding & library prep",
                "description": "Incubate chromatin with validated antibody or HaloTag TF, wash, elute DNA, and amplify sequencing library.",
                "duration_minutes": 120,
                "instrument_category": "PCR / Thermal Cycler",
                "reagents_needed": ["Protein A/G Magnetic Beads", "Validated Antibody", "DNA Purification Kit"],
            },
        ],
    ),
    (
        re.compile(r"co-?ip|immunoprecipitation|western|immunoblot", re.I),
        [
            {
                "title": "Plant protein extraction & Co-IP pull-down",
                "description": "Extract native soluble proteins on ice, incubate with affinity beads, and wash 3–5 times.",
                "duration_minutes": 120,
                "instrument_category": "Centrifuge",
                "reagents_needed": ["Native Lysis Buffer", "Anti-GFP/FLAG Beads", "Protease Inhibitor"],
            },
            {
                "title": "SDS-PAGE & Western blot detection",
                "description": "Separate proteins by SDS-PAGE, transfer to PVDF membrane, probe with antibodies, and image chemiluminescence.",
                "duration_minutes": 150,
                "instrument_category": "Gel Electrophoresis / Imager",
                "reagents_needed": ["SDS-PAGE gel", "PVDF membrane", "ECL substrate"],
            },
        ],
    ),
    (
        re.compile(r"bifc|confocal|microscop", re.I),
        [
            {
                "title": "Sample mounting & confocal fluorescence imaging",
                "description": "Mount infiltrated leaf discs or root tips and capture YFP/GFP/mCherry channels with identical laser settings.",
                "duration_minutes": 60,
                "instrument_category": "Confocal Microscope",
                "reagents_needed": ["Glass slides & coverslips", "ddH2O / Propidium Iodide"],
            },
        ],
    ),
    (
        re.compile(r"y2h|yeast\s+two-?hybrid", re.I),
        [
            {
                "title": "Yeast co-transformation & dropout plate selection",
                "description": "Co-transform bait (BD) and prey (AD) plasmids into AH109/Y2HGold and spot serial dilutions on SD/-LW and SD/-LWHA.",
                "duration_minutes": 90,
                "instrument_category": "Incubator",
                "reagents_needed": ["PEG/LiAc", "SD/-Leu/-Trp plates", "SD/-Leu/-Trp/-His/-Ade plates"],
            },
        ],
    ),
]


def methods_to_protocol_steps(reusable_methods: list[str]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for method in reusable_methods:
        cleaned = method.strip()
        if not cleaned:
            continue
        matched_any = False
        for pattern, template_steps in METHOD_STEP_TEMPLATES:
            if pattern.search(cleaned):
                matched_any = True
                for tpl in template_steps:
                    if tpl["title"] not in seen_titles:
                        seen_titles.add(tpl["title"])
                        steps.append(dict(tpl))
        if not matched_any:
            title = f"Execute {cleaned}"
            if title not in seen_titles:
                seen_titles.add(title)
                steps.append(
                    {
                        "title": title,
                        "description": f"Prepare samples, controls, and replicates for {cleaned}.",
                        "duration_minutes": 60,
                        "instrument_category": None,
                        "reagents_needed": [],
                    }
                )

    for idx, step in enumerate(steps, start=1):
        step["step_order"] = idx
    return steps


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def find_instrument_clashes(
    db: Session,
    workspace_id: str,
    instrument_id: str | None,
    start_time: datetime,
    end_time: datetime,
    exclude_run_id: str | None = None,
) -> list[ExperimentRun]:
    if not instrument_id:
        return []
    req_start = _ensure_utc(start_time)
    req_end = _ensure_utc(end_time)

    stmt = select(ExperimentRun).where(
        ExperimentRun.workspace_id == workspace_id,
        ExperimentRun.instrument_id == instrument_id,
        ExperimentRun.status != "cancelled",
    )
    existing_runs = db.scalars(stmt).all()
    clashes: list[ExperimentRun] = []
    for run in existing_runs:
        if exclude_run_id and run.id == exclude_run_id:
            continue
        run_start = _ensure_utc(run.start_time)
        run_end = _ensure_utc(run.end_time)
        if req_start < run_end and req_end > run_start:
            clashes.append(run)
    return clashes


def suggest_next_non_clashing_slot(
    db: Session,
    workspace_id: str,
    instrument_id: str,
    preferred_start: datetime,
    duration_minutes: int,
) -> tuple[datetime, datetime, bool]:
    """Find the earliest non-clashing slot starting at or after preferred_start (30-min increments)."""
    candidate_start = _ensure_utc(preferred_start)
    duration = timedelta(minutes=duration_minutes)
    shifted = False

    for _ in range(7 * 48):
        candidate_end = candidate_start + duration
        clashes = find_instrument_clashes(
            db, workspace_id, instrument_id, candidate_start, candidate_end
        )
        if not clashes:
            return candidate_start, candidate_end, shifted
        latest_clash_end = max(_ensure_utc(c.end_time) for c in clashes)
        candidate_start = max(candidate_start + timedelta(minutes=30), latest_clash_end)
        shifted = True

    return candidate_start, candidate_start + duration, shifted


def parse_ocr_preview(
    target_type: str, raw_text: str, filename: str | None = None
) -> list[OcrPreviewItem]:
    """
    Deterministic OCR staging parser (V1).
    V2 hook: replace or augment with PaddleOCR-VL / Qwen2.5-VL vision extraction while
    preserving the strict preview -> user confirmation -> DB write contract.
    """
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    items: list[OcrPreviewItem] = []

    for line in lines:
        # Support either pipe/comma/tab separated rows or freeform label text
        cat_match = re.search(r"(?:cat(?:\.|alog)?|货号)[:：\s#-]*([A-Za-z0-9._-]+)", line, re.I)
        qty_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(mL|ml|µL|uL|L|mg|g|kg|rxns|tests|瓶|盒|支)\b",
            line,
        )
        exp_match = re.search(
            r"(?:exp(?:iry)?|有效期)[:：\s]*(\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?)",
            line,
            re.I,
        )
        loc_match = re.search(r"(?:loc(?:ation)?|位置|冰箱)[:：\s]*([^,|;，；]+)", line, re.I)
        vendor_match = re.search(r"(?:vendor|brand|品牌|厂家)[:：\s]*([^,|;，；]+)", line, re.I)

        primary_name = re.split(r"[|,;，；]", line)[0].strip()
        primary_name = re.sub(r"^(?:name|品名|试剂|仪器)[:：\s]*", "", primary_name, flags=re.I).strip()
        if not primary_name:
            primary_name = filename or "Untitled item"

        if target_type == "instrument":
            items.append(
                OcrPreviewItem(
                    target_type="instrument",
                    name=primary_name[:200],
                    category=vendor_match.group(1).strip() if vendor_match else None,
                    location=loc_match.group(1).strip() if loc_match else None,
                    notes=f"Staged from {filename}" if filename else None,
                )
            )
        else:
            items.append(
                OcrPreviewItem(
                    target_type="reagent",
                    name=primary_name[:200],
                    catalog_number=cat_match.group(1).strip() if cat_match else None,
                    vendor=vendor_match.group(1).strip() if vendor_match else None,
                    quantity=float(qty_match.group(1)) if qty_match else None,
                    unit=qty_match.group(2) if qty_match else None,
                    storage_location=loc_match.group(1).strip() if loc_match else None,
                    expiry_date=exp_match.group(1) if exp_match else None,
                    notes=f"Staged from {filename}" if filename else None,
                )
            )

    return items
