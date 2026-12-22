"""Deep reading service: in-memory PDF extraction, plant gene ID linker, and 6-slot card generator.

Privacy & Copyright:
- Uploaded PDFs are extracted strictly in memory via pypdf.
- retain_pdf defaults to False: raw PDF bytes are never written to disk unless the user explicitly opts in.
- AI extraction supports BYOK OpenAI-compatible endpoints, local Ollama, and a deterministic rule-based fallback
  so PlantLab works out-of-the-box with zero API keys.
"""

from __future__ import annotations

import io
import json
import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pypdf import PdfReader

from app.config import Settings

logger = logging.getLogger("plantlab.reader")

GENE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Arabidopsis thaliana", re.compile(r"\bAT[1-5MC]G\d{5}(?:\.\d+)?\b", re.I)),
    ("Oryza sativa", re.compile(r"\bLOC_Os\d{2}g\d{5}(?:\.\d+)?\b")),
    ("Oryza sativa", re.compile(r"\bOs\d{2}g\d{7}\b")),
    ("Solanum lycopersicum", re.compile(r"\bSolyc\d{2}g\d{6}(?:\.\d+)?\b")),
    ("Nicotiana benthamiana", re.compile(r"\bNiben101Scf\d+g\d+\b")),
    ("Nicotiana tabacum", re.compile(r"\bNitab4\.5_\d+g\d+\b")),
]

SPECIES_HINTS: list[tuple[str, re.Pattern[str]]] = [
    ("Arabidopsis thaliana", re.compile(r"\b(arabidopsis(?:\s+thaliana)?|col-0|ler)\b", re.I)),
    ("Oryza sativa", re.compile(r"\b(oryza\s+sativa|rice|nipponbare|zh11|kitaake)\b", re.I)),
    ("Solanum lycopersicum", re.compile(r"\b(solanum\s+lycopersicum|tomato|micro-?tom|moneymaker)\b", re.I)),
    ("Nicotiana benthamiana", re.compile(r"\b(nicotiana\s+benthamiana|n\.\s*benthamiana)\b", re.I)),
    ("Nicotiana tabacum", re.compile(r"\b(nicotiana\s+tabacum|tobacco)\b", re.I)),
]

METHOD_CATALOG: list[tuple[str, re.Pattern[str]]] = [
    ("CRISPR-Cas9 gene editing", re.compile(r"\b(crispr|cas9|cas12a|base\s+edit|prime\s+edit)\b", re.I)),
    ("Agrobacterium-mediated transformation", re.compile(r"\b(agrobacterium|floral\s+dip|agroinfiltration)\b", re.I)),
    ("RNA-seq transcriptome profiling", re.compile(r"\b(rna-?seq|transcriptom(?:e|ics))\b", re.I)),
    ("Single-cell RNA-seq", re.compile(r"\b(scrna-?seq|single-?cell\s+rna|snrna-?seq)\b", re.I)),
    ("ChIP-seq / CUT&Tag chromatin profiling", re.compile(r"\b(chip-?seq|cut&tag|cut&run)\b", re.I)),
    ("DAP-seq TF binding assay", re.compile(r"\bdap-?seq\b", re.I)),
    ("ATAC-seq chromatin accessibility", re.compile(r"\batac-?seq\b", re.I)),
    ("RT-qPCR expression validation", re.compile(r"\b(rt-?qpcr|qrrt-?pcr|quantitative\s+real-?time\s+pcr)\b", re.I)),
    ("Co-immunoprecipitation (Co-IP)", re.compile(r"\b(co-?ip|co-?immunoprecipitation)\b", re.I)),
    ("Yeast two-hybrid (Y2H)", re.compile(r"\b(y2h|yeast\s+two-?hybrid)\b", re.I)),
    ("Bimolecular fluorescence complementation (BiFC)", re.compile(r"\b(bifc|bimolecular\s+fluorescence)\b", re.I)),
    ("Western blot / immunoblotting", re.compile(r"\b(western\s+blot|immunoblot)\b", re.I)),
    ("Protoplast transient expression", re.compile(r"\bprotoplast\b", re.I)),
    ("Confocal fluorescence microscopy", re.compile(r"\bconfocal\b", re.I)),
    ("LC-MS/MS proteomics / metabolomics", re.compile(r"\b(lc-?ms/ms|mass\s+spectrometry|proteom(?:e|ics)|metabolom(?:e|ics))\b", re.I)),
]


def detect_plant_genes(text: str) -> list[dict[str, Any]]:
    seen: set[str] = set()
    detected: list[dict[str, Any]] = []
    for species, pattern in GENE_PATTERNS:
        for match in pattern.findall(text):
            gene_id = match.upper() if species == "Arabidopsis thaliana" else match
            base_locus = gene_id.split(".")[0]
            if gene_id in seen:
                continue
            seen.add(gene_id)
            tair_url = (
                f"https://www.arabidopsis.org/servlets/TairObject?type=locus&name={quote(base_locus)}"
                if species == "Arabidopsis thaliana"
                else None
            )
            ensembl_url = f"https://plants.ensembl.org/Multi/Search/Results?q={quote(base_locus)}"
            plantcare_url = "https://bioinformatics.psb.ugent.be/webtools/plantcare/html/"
            detected.append(
                {
                    "gene_id": gene_id,
                    "species": species,
                    "links": {
                        "tair": tair_url,
                        "ensembl_plants": ensembl_url,
                        "plantcare": plantcare_url,
                    },
                }
            )
    return detected


def extract_text_from_pdf_bytes(
    pdf_bytes: bytes,
    max_pages: int = 25,
    *,
    settings: Settings | None = None,
    override: LlmOverride | None = None,
    enable_ocr_fallback: bool = False,
    min_text_chars: int = 40,
) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    chunks: list[str] = []
    for page in reader.pages[:max_pages]:
        txt = page.extract_text() or ""
        if txt.strip():
            chunks.append(txt.strip())
    extracted = "\n\n".join(chunks).strip()

    if len(extracted) < min_text_chars and enable_ocr_fallback and settings is not None:
        from app.services.ocr_vision import VisionOverride, extract_scanned_pdf_text_via_ocr

        vision_override = (
            VisionOverride(
                vision_base_url=override.vision_base_url,
                llm_base_url=override.llm_base_url,
                llm_api_key=override.llm_api_key,
                vision_model=override.vision_model,
                ollama_base_url=override.ollama_base_url,
                ollama_vision_model=override.ollama_vision_model,
            )
            if override is not None
            else None
        )
        ocr_text, provider = extract_scanned_pdf_text_via_ocr(
            pdf_bytes=pdf_bytes,
            settings=settings,
            override=vision_override,
            max_pages=min(max_pages, 5),
        )
        if ocr_text:
            logger.info("Used %s OCR fallback for scanned PDF (%d chars)", provider, len(ocr_text))
            return f"{extracted}\n\n{ocr_text}".strip() if extracted else ocr_text

    return extracted


def maybe_store_private_pdf(
    pdf_bytes: bytes,
    original_filename: str | None,
    workspace_id: str,
    retain_pdf: bool,
    private_upload_dir: str,
) -> str | None:
    if not retain_pdf:
        return None
    safe_ws = re.sub(r"[^a-zA-Z0-9_-]", "", workspace_id) or "default"
    target_dir = Path(private_upload_dir) / safe_ws
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(original_filename or "paper.pdf").stem
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", stem)[:48] or "paper"
    filename = f"{safe_stem}_{uuid.uuid4().hex[:8]}.pdf"
    (target_dir / filename).write_bytes(pdf_bytes)
    return filename


def _split_sentences(text: str) -> list[str]:
    compact = re.sub(r"\s+", " ", text).strip()
    if not compact:
        return []
    parts = re.split(r"(?<=[.!?。！？])\s+", compact)
    return [p.strip() for p in parts if len(p.strip()) >= 15]


def build_fallback_6slot_card(title: str, text: str) -> dict[str, Any]:
    sentences = _split_sentences(text)
    combined = f"{title}\n{text}"

    species_found = [sp for sp, pat in SPECIES_HINTS if pat.search(combined)]
    methods_found = [label for label, pat in METHOD_CATALOG if pat.search(combined)]
    genes_found = detect_plant_genes(combined)

    question_candidates = [
        s
        for s in sentences
        if re.search(
            r"\b(whether|how|mechanism|unclear|unknown|aim|investigate|role of|function of|regulate)\b",
            s,
            re.I,
        )
    ]
    finding_candidates = [
        s
        for s in sentences
        if re.search(
            r"\b(we show|we found|demonstrat|reveal|indicat|significantly|enhance|repress|activate|identify|conclude)\b",
            s,
            re.I,
        )
    ]
    caveat_candidates = [
        s
        for s in sentences
        if re.search(
            r"\b(limitation|however|remain|future|further study|caveat|although|field trial|off-target|not yet)\b",
            s,
            re.I,
        )
    ]

    research_question = (
        question_candidates[0]
        if question_candidates
        else (sentences[0] if sentences else f"Clarify the molecular mechanism described in: {title}")
    )

    material_parts: list[str] = []
    if species_found:
        material_parts.append("Species / ecotypes: " + ", ".join(species_found))
    if genes_found:
        material_parts.append(
            "Detected loci: " + ", ".join(g["gene_id"] for g in genes_found[:8])
        )
    if not material_parts:
        material_parts.append("No explicit model species or locus IDs detected in provided text.")
    model_and_materials = "; ".join(material_parts)

    core_methods = (
        ", ".join(methods_found)
        if methods_found
        else "Experimental methods not explicitly matched by keyword rules; inspect Methods section."
    )

    key_findings = (
        " ".join(finding_candidates[:2])
        if finding_candidates
        else (" ".join(sentences[1:3]) if len(sentences) > 1 else research_question)
    )

    reusable_methods = methods_found[:6] if methods_found else ["General molecular cloning & validation"]

    caveats_and_gaps = (
        " ".join(caveat_candidates[:2])
        if caveat_candidates
        else "Generated by deterministic non-LLM extractor; verify sample size, biological replicates, and statistical controls directly in the original paper."
    )

    return {
        "research_question": research_question,
        "model_and_materials": model_and_materials,
        "core_methods": core_methods,
        "key_findings": key_findings,
        "reusable_methods": reusable_methods,
        "caveats_and_gaps": caveats_and_gaps,
        "detected_gene_ids": genes_found,
        "extractor_mode": "fallback",
    }


SYSTEM_PROMPT = (
    "You are a plant molecular biology research assistant. "
    "Extract a concise 6-slot structured reading card as strict JSON with keys: "
    "research_question (string), model_and_materials (string), core_methods (string), "
    "key_findings (string), reusable_methods (array of concise lab method strings), "
    "caveats_and_gaps (string). Never fabricate facts not present in the input text."
)


def _parse_llm_json(content: str) -> dict[str, Any] | None:
    cleaned = content.strip()
    match = re.search(r"\{.*\}", cleaned, re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        required = {
            "research_question",
            "model_and_materials",
            "core_methods",
            "key_findings",
            "reusable_methods",
            "caveats_and_gaps",
        }
        if not isinstance(parsed, dict) or not required.issubset(parsed.keys()):
            return None
        if not isinstance(parsed["reusable_methods"], list):
            parsed["reusable_methods"] = [str(parsed["reusable_methods"])]
        return parsed
    except Exception:
        return None


@dataclass
class LlmOverride:
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    vision_base_url: str | None = None
    vision_model: str | None = None
    ollama_vision_model: str | None = None


def generate_6slot_card(
    title: str,
    text: str,
    settings: Settings,
    override: LlmOverride | None = None,
) -> dict[str, Any]:
    genes_found = detect_plant_genes(f"{title}\n{text}")
    trimmed_text = text[:16000]

    base_url = (override.llm_base_url if override and override.llm_base_url else settings.llm_base_url).rstrip("/")
    api_key = override.llm_api_key if override and override.llm_api_key else settings.llm_api_key
    model = (override.llm_model if override and override.llm_model else settings.llm_model) or "gpt-4o-mini"

    ollama_url = (
        override.ollama_base_url if override and override.ollama_base_url else settings.ollama_base_url
    ).rstrip("/")
    ollama_model = (
        override.ollama_model if override and override.ollama_model else settings.ollama_model
    ) or "qwen2.5:7b"

    user_prompt = f"Paper title: {title}\n\nPaper text:\n{trimmed_text}"

    # 1. BYOK OpenAI-compatible endpoint
    if base_url and api_key:
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = _parse_llm_json(content)
                if parsed:
                    parsed["detected_gene_ids"] = genes_found
                    parsed["extractor_mode"] = "byok"
                    return parsed
        except Exception as exc:
            logger.warning("BYOK LLM call failed, falling back to deterministic extractor: %s", exc)

    # 2. Local Ollama endpoint
    if ollama_url:
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    f"{ollama_url}/api/chat",
                    json={
                        "model": ollama_model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json().get("message", {}).get("content", "")
                parsed = _parse_llm_json(content)
                if parsed:
                    parsed["detected_gene_ids"] = genes_found
                    parsed["extractor_mode"] = "ollama"
                    return parsed
        except Exception as exc:
            logger.warning("Ollama call failed, falling back to deterministic extractor: %s", exc)

    # 3. Deterministic non-LLM fallback
    return build_fallback_6slot_card(title, text)
