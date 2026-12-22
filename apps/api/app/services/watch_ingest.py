"""Watch Folder ASM ingest service: deterministic statistics and experiment memory review hook."""

from __future__ import annotations

import json
import logging
import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger("plantlab.watch_ingest")


def compute_asm_summary_stats(asm_payload: dict[str, Any]) -> dict[str, Any]:
    """Compute deterministic summary statistics across normalized ASM measurement rows."""
    measurements = asm_payload.get("measurements")
    if not isinstance(measurements, list):
        measurements = []

    numeric_buckets: dict[str, list[float]] = defaultdict(list)
    samples: set[str] = set()
    targets: set[str] = set()

    for row in measurements:
        if not isinstance(row, dict):
            continue
        sample_val = row.get("sample")
        if isinstance(sample_val, str) and sample_val.strip():
            samples.add(sample_val.strip())
        target_val = row.get("target")
        if isinstance(target_val, str) and target_val.strip():
            targets.add(target_val.strip())

        for key, val in row.items():
            if isinstance(val, bool) or val is None:
                continue
            if isinstance(val, (int, float)) and math.isfinite(float(val)):
                numeric_buckets[str(key)].append(float(val))

    metrics: dict[str, dict[str, float | int]] = {}
    for metric_name, values in sorted(numeric_buckets.items()):
        if not values:
            continue
        metrics[metric_name] = {
            "count": len(values),
            "min": round(min(values), 4),
            "max": round(max(values), 4),
            "mean": round(sum(values) / len(values), 4),
        }

    return {
        "row_count": len(measurements),
        "sample_count": len(samples),
        "target_count": len(targets),
        "metrics": metrics,
    }


def _build_deterministic_review(
    asm_payload: dict[str, Any],
    summary_stats: dict[str, Any],
) -> dict[str, Any]:
    source = asm_payload.get("source_file") or {}
    instrument = asm_payload.get("instrument") or {}
    parser = str(asm_payload.get("parser") or "raw_manifest")
    filename = str(source.get("filename") or "unknown")
    inst_name = str(instrument.get("name") or "Unknown Instrument")
    row_count = int(summary_stats.get("row_count") or 0)
    metrics: dict[str, dict[str, Any]] = summary_stats.get("metrics") or {}

    highlights: list[str] = []
    if parser == "raw_manifest" or row_count == 0:
        byte_size = int(source.get("byte_size") or 0)
        mime_type = str(source.get("mime_type") or "application/octet-stream")
        summary = (
            f"Archived raw instrument file '{filename}' ({mime_type}, {byte_size} bytes) "
            f"from {inst_name}. No numeric readings were parsed or fabricated."
        )
        highlights.append(f"SHA-256: {str(source.get('sha256') or '')[:16]}...")
    else:
        metric_snippets: list[str] = []
        for k, st in list(metrics.items())[:4]:
            metric_snippets.append(
                f"{k}: mean={st['mean']} (min={st['min']}, max={st['max']}, n={st['count']})"
            )
            highlights.append(f"{k} mean {st['mean']} [{st['min']}–{st['max']}] (n={st['count']})")

        metrics_text = "; ".join(metric_snippets) if metric_snippets else "no numeric metrics detected"
        summary = (
            f"Ingested {row_count} measurement row(s) from '{filename}' ({inst_name}, parser={parser}). "
            f"Key metrics: {metrics_text}."
        )

    return {
        "mode": "deterministic",
        "summary": summary,
        "highlights": highlights,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def _try_byok_review(
    asm_payload: dict[str, Any],
    summary_stats: dict[str, Any],
    llm_base_url: str,
    llm_api_key: str,
    llm_model: str,
) -> dict[str, Any] | None:
    if not llm_base_url or not llm_api_key:
        return None
    endpoint = llm_base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    compact_context = {
        "parser": asm_payload.get("parser"),
        "instrument": asm_payload.get("instrument"),
        "source_file": asm_payload.get("source_file"),
        "summary_stats": summary_stats,
    }

    prompt = (
        "You are a plant molecular biology lab assistant reviewing an ingested instrument export. "
        "Summarize ONLY the provided JSON statistics in 2 concise sentences and up to 3 short bullet highlights. "
        "Never fabricate numbers or biological claims not present in the input. "
        "Return strict JSON: {\"summary\": \"...\", \"highlights\": [\"...\"]}."
    )

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {llm_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": llm_model or "gpt-4o-mini",
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": json.dumps(compact_context, ensure_ascii=False)},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            if isinstance(parsed, dict) and isinstance(parsed.get("summary"), str):
                highlights = parsed.get("highlights")
                return {
                    "mode": "byok",
                    "summary": parsed["summary"].strip(),
                    "highlights": [str(h) for h in highlights[:5]] if isinstance(highlights, list) else [],
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
    except Exception as exc:
        logger.warning("BYOK watch review failed (%s); using deterministic summary.", exc)
    return None


def build_initial_review(
    asm_payload: dict[str, Any],
    summary_stats: dict[str, Any],
    settings: Settings,
    llm_base_url: str | None = None,
    llm_api_key: str | None = None,
    llm_model: str | None = None,
) -> dict[str, Any]:
    """Produce an initial experiment memory review entry (optional BYOK, honest deterministic default)."""
    base_url = (llm_base_url or settings.llm_base_url or "").strip()
    api_key = (llm_api_key or settings.llm_api_key or "").strip()
    model = (llm_model or settings.llm_model or "gpt-4o-mini").strip()

    if base_url and api_key:
        byok_review = _try_byok_review(asm_payload, summary_stats, base_url, api_key, model)
        if byok_review is not None:
            return byok_review

    return _build_deterministic_review(asm_payload, summary_stats)
