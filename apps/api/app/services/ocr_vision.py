"""Vision OCR service for lab reagent labels, instrument readouts, and scanned PDF pages.

Design principles:
- Supports OpenAI-compatible vision endpoints (VISION_BASE_URL / LLM_BASE_URL + LLM_API_KEY + VISION_MODEL)
  and local Ollama vision endpoints (OLLAMA_BASE_URL + OLLAMA_VISION_MODEL).
- Never fabricates reagent lots, concentrations, instrument readouts, or OCR text when unconfigured.
- Always reports an honest `provider`: 'openai_compat_vision' | 'ollama_vision' | 'manual_fallback'.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pypdf import PdfReader

from app.config import Settings

logger = logging.getLogger("plantlab.ocr_vision")

OcrTargetType = Literal["reagent_label", "instrument_readout", "scanned_pdf_page"]
OcrProvider = Literal["openai_compat_vision", "ollama_vision", "manual_fallback"]

REAGENT_LABEL_FIELDS = (
    "name",
    "cas",
    "lot",
    "concentration",
    "qty",
    "unit",
    "storage_temp",
    "expiry",
    "hazard_notes",
)

INSTRUMENT_READOUT_FIELDS = (
    "instrument",
    "metric",
    "value",
    "unit",
    "recorded_at",
)

PROMPTS: dict[OcrTargetType, tuple[str, str]] = {
    "reagent_label": (
        "You are a laboratory inventory OCR assistant. Extract ONLY text clearly visible on the reagent label image. "
        "Never guess or fabricate values; use null for any field not clearly visible. "
        "Return strict JSON with keys: name (string|null), cas (string|null), lot (string|null), "
        "concentration (string|null), qty (number|null), unit (string|null), storage_temp (string|null), "
        "expiry (string|null), hazard_notes (string|null), field_confidence (object mapping extracted field names to numbers between 0 and 1).",
        "Read this laboratory reagent bottle or tube label and output strict JSON.",
    ),
    "instrument_readout": (
        "You are a laboratory instrument OCR assistant. Extract ONLY values clearly visible on the instrument screen or printout. "
        "Never fabricate readings; use null for missing fields. "
        "Return strict JSON with keys: instrument (string|null), metric (string|null), value (string|number|null), "
        "unit (string|null), recorded_at (string|null), field_confidence (object mapping extracted field names to numbers between 0 and 1).",
        "Read this laboratory instrument display or readout and output strict JSON.",
    ),
    "scanned_pdf_page": (
        "You are a scientific document OCR assistant. Transcribe the visible text of this page faithfully as clean Markdown. "
        "Do not invent text not present in the image. "
        "Return strict JSON with keys: markdown (string), field_confidence (object with optional 'markdown' float between 0 and 1).",
        "Transcribe all legible text on this scanned scientific document page into Markdown and output strict JSON.",
    ),
}


@dataclass
class VisionOverride:
    vision_base_url: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    vision_model: str | None = None
    ollama_base_url: str | None = None
    ollama_vision_model: str | None = None


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return str(val)
    text = str(val).strip()
    return text if text else None


def _clean_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip()
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _clean_confidence(raw: Any, allowed_keys: tuple[str, ...]) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, float] = {}
    for key, val in raw.items():
        if key not in allowed_keys:
            continue
        score = _clean_float(val)
        if score is not None:
            cleaned[key] = round(max(0.0, min(1.0, score)), 4)
    return cleaned


def _extract_json_object(content: str) -> dict[str, Any] | None:
    cleaned = content.strip()
    if not cleaned:
        return None
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S | re.I)
    candidate = fence_match.group(1) if fence_match else cleaned
    if not candidate.startswith("{"):
        brace_match = re.search(r"\{.*\}", candidate, re.S)
        if not brace_match:
            return None
        candidate = brace_match.group(0)
    try:
        parsed = json.loads(candidate)
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


def _empty_payload(target_type: OcrTargetType) -> dict[str, Any]:
    if target_type == "reagent_label":
        return {
            "name": None,
            "cas": None,
            "lot": None,
            "concentration": None,
            "qty": None,
            "unit": None,
            "storage_temp": None,
            "expiry": None,
            "hazard_notes": None,
            "field_confidence": {},
        }
    if target_type == "instrument_readout":
        return {
            "instrument": None,
            "metric": None,
            "value": None,
            "unit": None,
            "recorded_at": None,
            "field_confidence": {},
        }
    return {
        "markdown": "",
        "text": "",
        "field_confidence": {},
    }


def _validate_extracted_payload(
    target_type: OcrTargetType, raw: dict[str, Any] | None, fallback_text: str | None = None
) -> dict[str, Any] | None:
    if raw is None:
        if target_type == "scanned_pdf_page" and fallback_text and fallback_text.strip():
            text = fallback_text.strip()
            return {"markdown": text, "text": text, "field_confidence": {}}
        return None

    if target_type == "reagent_label":
        conf = _clean_confidence(raw.get("field_confidence"), REAGENT_LABEL_FIELDS)
        return {
            "name": _clean_str(raw.get("name")),
            "cas": _clean_str(raw.get("cas")),
            "lot": _clean_str(raw.get("lot")),
            "concentration": _clean_str(raw.get("concentration")),
            "qty": _clean_float(raw.get("qty") if "qty" in raw else raw.get("quantity")),
            "unit": _clean_str(raw.get("unit")),
            "storage_temp": _clean_str(
                raw.get("storage_temp") if "storage_temp" in raw else raw.get("storage_location")
            ),
            "expiry": _clean_str(raw.get("expiry") if "expiry" in raw else raw.get("expiry_date")),
            "hazard_notes": _clean_str(raw.get("hazard_notes")),
            "field_confidence": conf,
        }

    if target_type == "instrument_readout":
        conf = _clean_confidence(raw.get("field_confidence"), INSTRUMENT_READOUT_FIELDS)
        raw_val = raw.get("value")
        cleaned_val: float | str | None
        if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
            cleaned_val = float(raw_val)
        else:
            cleaned_val = _clean_str(raw_val)
        return {
            "instrument": _clean_str(raw.get("instrument")),
            "metric": _clean_str(raw.get("metric")),
            "value": cleaned_val,
            "unit": _clean_str(raw.get("unit")),
            "recorded_at": _clean_str(raw.get("recorded_at")),
            "field_confidence": conf,
        }

    # scanned_pdf_page
    markdown = _clean_str(raw.get("markdown")) or _clean_str(raw.get("text")) or ""
    conf = _clean_confidence(raw.get("field_confidence"), ("markdown", "text"))
    return {
        "markdown": markdown,
        "text": markdown,
        "field_confidence": conf,
    }


def _guess_mime_type(file_bytes: bytes, content_type: str | None, filename: str | None) -> str:
    if file_bytes.startswith(b"%PDF"):
        return "application/pdf"
    if file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if file_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if file_bytes.startswith(b"RIFF") and file_bytes[8:12] == b"WEBP":
        return "image/webp"
    if content_type and content_type.strip():
        return content_type.split(";", 1)[0].strip().lower()
    lower = (filename or "").lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".webp"):
        return "image/webp"
    if lower.endswith(".pdf"):
        return "application/pdf"
    return "image/png"


def extract_embedded_images_from_pdf(
    pdf_bytes: bytes, max_pages: int = 5
) -> list[tuple[bytes, str]]:
    """Extract embedded raster images from PDF pages (in memory, no external binaries)."""
    extracted: list[tuple[bytes, str]] = []
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception:
        return extracted

    for page in reader.pages[:max_pages]:
        try:
            images = list(page.images)
        except Exception:
            images = []
        for img in images:
            data = getattr(img, "data", None)
            name = getattr(img, "name", "")
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                raw_bytes = bytes(data)
                mime = _guess_mime_type(raw_bytes, None, name)
                if mime.startswith("image/"):
                    extracted.append((raw_bytes, mime))
                    break
    return extracted


def _resolve_endpoints(
    settings: Settings, override: VisionOverride | None
) -> tuple[str, str, str, str, str]:
    vision_base_url = (
        (override.vision_base_url if override and override.vision_base_url else "")
        or settings.vision_base_url
        or (override.llm_base_url if override and override.llm_base_url else "")
        or settings.llm_base_url
    ).strip().rstrip("/")
    api_key = (
        (override.llm_api_key if override and override.llm_api_key else "")
        or settings.llm_api_key
    ).strip()
    vision_model = (
        (override.vision_model if override and override.vision_model else "")
        or settings.vision_model
        or "qwen2.5-vl"
    ).strip()

    ollama_base_url = (
        (override.ollama_base_url if override and override.ollama_base_url else "")
        or settings.ollama_base_url
    ).strip().rstrip("/")
    ollama_vision_model = (
        (override.ollama_vision_model if override and override.ollama_vision_model else "")
        or settings.ollama_vision_model
        or "qwen2.5vl"
    ).strip()

    return vision_base_url, api_key, vision_model, ollama_base_url, ollama_vision_model


def is_vision_configured(settings: Settings, override: VisionOverride | None = None) -> bool:
    vision_base_url, api_key, _, ollama_base_url, _ = _resolve_endpoints(settings, override)
    return bool((vision_base_url and api_key) or ollama_base_url)


def _call_openai_compat_vision(
    base_url: str,
    api_key: str,
    model: str,
    target_type: OcrTargetType,
    image_b64: str,
    mime_type: str,
) -> str:
    system_prompt, user_prompt = PROMPTS[target_type]
    data_uri = f"data:{mime_type};base64,{image_b64}"
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "temperature": 0.0,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_prompt},
                            {"type": "image_url", "image_url": {"url": data_uri}},
                        ],
                    },
                ],
            },
        )
        resp.raise_for_status()
        body = resp.json()
        return str(body["choices"][0]["message"]["content"])


def _call_ollama_vision(
    ollama_base_url: str,
    model: str,
    target_type: OcrTargetType,
    image_b64: str,
) -> str:
    system_prompt, user_prompt = PROMPTS[target_type]
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            f"{ollama_base_url}/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": user_prompt,
                        "images": [image_b64],
                    },
                ],
            },
        )
        resp.raise_for_status()
        body = resp.json()
        return str(body.get("message", {}).get("content", ""))


def analyze_vision_ocr(
    file_bytes: bytes,
    target_type: OcrTargetType,
    settings: Settings,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    override: VisionOverride | None = None,
) -> dict[str, Any]:
    """Analyze an image or scanned PDF page with configured Vision OCR or honest manual fallback."""
    mime_type = _guess_mime_type(file_bytes, content_type, filename)
    payload_bytes = file_bytes
    payload_mime = mime_type

    if mime_type == "application/pdf":
        embedded = extract_embedded_images_from_pdf(file_bytes, max_pages=1)
        if embedded:
            payload_bytes, payload_mime = embedded[0]

    image_b64 = base64.b64encode(payload_bytes).decode("ascii")
    vision_base_url, api_key, vision_model, ollama_base_url, ollama_vision_model = _resolve_endpoints(
        settings, override
    )

    warnings: list[str] = []

    # 1. OpenAI-compatible Vision endpoint
    if vision_base_url and api_key:
        try:
            raw_content = _call_openai_compat_vision(
                base_url=vision_base_url,
                api_key=api_key,
                model=vision_model,
                target_type=target_type,
                image_b64=image_b64,
                mime_type=payload_mime,
            )
            parsed = _extract_json_object(raw_content)
            validated = _validate_extracted_payload(
                target_type,
                parsed,
                fallback_text=raw_content if target_type == "scanned_pdf_page" else None,
            )
            if validated is not None:
                return {
                    "target_type": target_type,
                    "provider": "openai_compat_vision",
                    "model": vision_model,
                    "committed": False,
                    "filename": filename,
                    "warning": None,
                    "data": validated,
                    "field_confidence": validated.get("field_confidence", {}),
                }
            warnings.append("OpenAI-compatible vision endpoint returned non-JSON output.")
        except Exception as exc:
            logger.warning("OpenAI-compatible vision OCR failed: %s", exc)
            warnings.append(f"OpenAI-compatible vision OCR failed: {exc}")

    # 2. Local Ollama Vision endpoint
    if ollama_base_url:
        try:
            raw_content = _call_ollama_vision(
                ollama_base_url=ollama_base_url,
                model=ollama_vision_model,
                target_type=target_type,
                image_b64=image_b64,
            )
            parsed = _extract_json_object(raw_content)
            validated = _validate_extracted_payload(
                target_type,
                parsed,
                fallback_text=raw_content if target_type == "scanned_pdf_page" else None,
            )
            if validated is not None:
                return {
                    "target_type": target_type,
                    "provider": "ollama_vision",
                    "model": ollama_vision_model,
                    "committed": False,
                    "filename": filename,
                    "warning": None,
                    "data": validated,
                    "field_confidence": validated.get("field_confidence", {}),
                }
            warnings.append("Ollama vision endpoint returned non-JSON output.")
        except Exception as exc:
            logger.warning("Ollama vision OCR failed: %s", exc)
            warnings.append(f"Ollama vision OCR failed: {exc}")

    # 3. Honest manual fallback (never fabricates OCR values)
    empty_data = _empty_payload(target_type)
    if not warnings:
        warning_msg = (
            "No vision OCR model is configured (set VISION_BASE_URL/LLM_API_KEY or OLLAMA_BASE_URL). "
            "Returned empty fields for manual entry."
        )
    else:
        warning_msg = " ".join(warnings) + " Returned empty fields for manual entry."

    return {
        "target_type": target_type,
        "provider": "manual_fallback",
        "model": None,
        "committed": False,
        "filename": filename,
        "warning": warning_msg,
        "data": empty_data,
        "field_confidence": {},
    }


def extract_scanned_pdf_text_via_ocr(
    pdf_bytes: bytes,
    settings: Settings,
    override: VisionOverride | None = None,
    max_pages: int = 5,
) -> tuple[str, OcrProvider]:
    """Run vision OCR on embedded images of a scanned PDF (or raw PDF bytes if provider supports it)."""
    if not is_vision_configured(settings, override):
        return "", "manual_fallback"

    embedded_pages = extract_embedded_images_from_pdf(pdf_bytes, max_pages=max_pages)
    if embedded_pages:
        chunks: list[str] = []
        used_provider: OcrProvider = "manual_fallback"
        for idx, (img_bytes, mime) in enumerate(embedded_pages, start=1):
            res = analyze_vision_ocr(
                img_bytes,
                "scanned_pdf_page",
                settings,
                filename=f"page_{idx}",
                content_type=mime,
                override=override,
            )
            if res["provider"] != "manual_fallback":
                used_provider = res["provider"]
                text = (res["data"].get("markdown") or res["data"].get("text") or "").strip()
                if text:
                    chunks.append(text)
        return "\n\n".join(chunks).strip(), used_provider

    # Fallback: submit PDF directly to vision endpoint if no raster image was extracted
    res = analyze_vision_ocr(
        pdf_bytes,
        "scanned_pdf_page",
        settings,
        filename="scanned.pdf",
        content_type="application/pdf",
        override=override,
    )
    if res["provider"] != "manual_fallback":
        text = (res["data"].get("markdown") or res["data"].get("text") or "").strip()
        return text, res["provider"]
    return "", "manual_fallback"
