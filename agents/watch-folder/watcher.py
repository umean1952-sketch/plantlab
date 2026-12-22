#!/usr/bin/env python3
"""PlantLab Watch Folder Local Instrument Daemon.

Watches a local directory (e.g. a lab PC export folder for Bio-Rad CFX, Thermo NanoDrop,
Agilent ChemStation/OpenLab, or gel imaging systems), parses newly exported files into
plantlab.asm.v1 JSON, and uploads them to POST /api/watch/ingest with local SHA-256 deduplication.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# Support running both as `python watcher.py` and imported via pytest
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from parsers import parse_instrument_file  # noqa: E402

logger = logging.getLogger("plantlab.watcher")

IGNORED_SUFFIXES = {".tmp", ".part", ".crdownload", ".swp", ".lock"}


def is_ignored_file(path: Path, state_file: Path) -> bool:
    if not path.is_file():
        return True
    try:
        if path.resolve() == state_file.resolve():
            return True
    except OSError:
        pass
    name = path.name
    if name.startswith(".") or name.startswith("~$"):
        return True
    if path.suffix.lower() in IGNORED_SUFFIXES:
        return True
    return False


class DedupeState:
    """Persistent JSON state file tracking uploaded file SHA-256 digests."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = state_path
        self.records: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        if not self.state_path.exists():
            self.records = {}
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("uploaded"), dict):
                self.records = data["uploaded"]
            elif isinstance(data, dict):
                self.records = data
        except Exception as exc:
            logger.warning("Failed to load state file %s: %s", self.state_path, exc)
            self.records = {}

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "uploaded": self.records,
        }
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.state_path)

    def is_uploaded(self, sha256: str) -> bool:
        return sha256 in self.records

    def mark_uploaded(self, sha256: str, filename: str, ingest_id: str | None = None) -> None:
        self.records[sha256] = {
            "filename": filename,
            "ingest_id": ingest_id,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        self.save()


def default_http_post(
    api_url: str,
    payload: dict[str, Any],
    token: str | None = None,
    workspace_id: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    endpoint = f"{api_url.rstrip('/')}/api/watch/ingest"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if workspace_id:
        headers["X-Workspace-Id"] = workspace_id

    try:
        import httpx  # type: ignore[import-untyped]

        with httpx.Client(timeout=timeout) as client:
            resp = client.post(endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()
    except ImportError:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))


def _compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def process_single_file(
    file_path: Path,
    state: DedupeState,
    api_url: str,
    token: str | None = None,
    workspace_id: str | None = None,
    instrument: str | None = None,
    run_id: str | None = None,
    dry_run: bool = False,
    uploader: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Parse and upload one file if its SHA-256 is not already in DedupeState."""
    if is_ignored_file(file_path, state.state_path):
        return {"status": "ignored", "file": str(file_path)}

    sha = _compute_file_sha256(file_path)
    if state.is_uploaded(sha):
        return {"status": "skipped_duplicate", "file": str(file_path), "sha256": sha}

    asm_payload = parse_instrument_file(file_path, instrument_name=instrument)
    request_body: dict[str, Any] = {
        "asm": asm_payload,
        "experiment_run_id": run_id,
    }

    if dry_run:
        logger.info("[dry-run] Parsed %s via %s", file_path.name, asm_payload["parser"])
        return {"status": "dry_run", "file": str(file_path), "payload": request_body}

    post_fn = uploader or default_http_post
    response = post_fn(
        api_url=api_url,
        payload=request_body,
        token=token,
        workspace_id=workspace_id,
    )
    ingest_id = response.get("id") if isinstance(response, dict) else None
    state.mark_uploaded(sha, file_path.name, ingest_id=ingest_id)
    logger.info(
        "Ingested %s (%s) -> ingest_id=%s",
        file_path.name,
        asm_payload["parser"],
        ingest_id,
    )
    return {
        "status": "uploaded",
        "file": str(file_path),
        "sha256": sha,
        "parser": asm_payload["parser"],
        "ingest_id": ingest_id,
        "response": response,
    }


def scan_directory_once(
    watch_dir: Path,
    state: DedupeState,
    api_url: str,
    token: str | None = None,
    workspace_id: str | None = None,
    instrument: str | None = None,
    run_id: str | None = None,
    dry_run: bool = False,
    uploader: Callable[..., dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not watch_dir.exists():
        raise FileNotFoundError(f"Watch directory does not exist: {watch_dir}")

    for path in sorted(watch_dir.rglob("*")):
        if is_ignored_file(path, state.state_path):
            continue
        try:
            res = process_single_file(
                file_path=path,
                state=state,
                api_url=api_url,
                token=token,
                workspace_id=workspace_id,
                instrument=instrument,
                run_id=run_id,
                dry_run=dry_run,
                uploader=uploader,
            )
            results.append(res)
        except Exception as exc:
            logger.error("Failed processing %s: %s", path, exc)
            results.append({"status": "error", "file": str(path), "error": str(exc)})
    return results


def watch_continuously(
    watch_dir: Path,
    state: DedupeState,
    api_url: str,
    token: str | None = None,
    workspace_id: str | None = None,
    instrument: str | None = None,
    run_id: str | None = None,
    dry_run: bool = False,
    poll_interval: float = 2.0,
) -> None:
    """Initial scan followed by continuous watchdog monitoring (with polling fallback)."""
    scan_directory_once(
        watch_dir=watch_dir,
        state=state,
        api_url=api_url,
        token=token,
        workspace_id=workspace_id,
        instrument=instrument,
        run_id=run_id,
        dry_run=dry_run,
    )

    try:
        from watchdog.events import FileSystemEvent, FileSystemEventHandler  # type: ignore[import-untyped]
        from watchdog.observers import Observer  # type: ignore[import-untyped]

        class _PlantLabHandler(FileSystemEventHandler):
            def _handle(self, path_str: str) -> None:
                p = Path(path_str)
                if is_ignored_file(p, state.state_path):
                    return
                # Brief stability pause so instrument software finishes flushing file
                time.sleep(0.3)
                try:
                    process_single_file(
                        file_path=p,
                        state=state,
                        api_url=api_url,
                        token=token,
                        workspace_id=workspace_id,
                        instrument=instrument,
                        run_id=run_id,
                        dry_run=dry_run,
                    )
                except Exception as exc:
                    logger.error("Failed processing event for %s: %s", p, exc)

            def on_created(self, event: FileSystemEvent) -> None:
                if not event.is_directory:
                    self._handle(str(event.src_path))

            def on_modified(self, event: FileSystemEvent) -> None:
                if not event.is_directory:
                    self._handle(str(event.src_path))

            def on_moved(self, event: FileSystemEvent) -> None:
                if not event.is_directory and getattr(event, "dest_path", None):
                    self._handle(str(event.dest_path))

        observer = Observer()
        observer.schedule(_PlantLabHandler(), str(watch_dir), recursive=True)
        observer.start()
        logger.info("Watching %s with watchdog (Ctrl+C to stop)...", watch_dir)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()
    except ImportError:
        logger.warning(
            "watchdog package not installed; falling back to %.1fs polling loop.", poll_interval
        )
        try:
            while True:
                time.sleep(poll_interval)
                scan_directory_once(
                    watch_dir=watch_dir,
                    state=state,
                    api_url=api_url,
                    token=token,
                    workspace_id=workspace_id,
                    instrument=instrument,
                    run_id=run_id,
                    dry_run=dry_run,
                )
        except KeyboardInterrupt:
            pass


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PlantLab Watch Folder Local Instrument Daemon"
    )
    parser.add_argument("--watch-dir", required=True, help="Directory exported to by lab instrument")
    parser.add_argument(
        "--api-url",
        default=os.getenv("PLANTLAB_API_URL", "http://localhost:8000"),
        help="PlantLab API base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("PLANTLAB_TOKEN"),
        help="Bearer auth token (optional in single-user mode)",
    )
    parser.add_argument(
        "--workspace-id",
        default=os.getenv("PLANTLAB_WORKSPACE_ID"),
        help="Optional X-Workspace-Id header",
    )
    parser.add_argument(
        "--instrument",
        default=None,
        help="Override instrument name metadata (e.g. 'Bio-Rad CFX96 Room 302')",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Optional ExperimentRun ID to attach ingested results to",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Path to dedupe JSON state file (default: <watch-dir>/.plantlab-watch-state.json)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Scan existing unprocessed files once and exit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse files locally without sending HTTP requests",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = build_arg_parser().parse_args(argv)
    watch_dir = Path(args.watch_dir).expanduser().resolve()
    state_path = (
        Path(args.state_file).expanduser().resolve()
        if args.state_file
        else watch_dir / ".plantlab-watch-state.json"
    )
    state = DedupeState(state_path)

    if args.once:
        results = scan_directory_once(
            watch_dir=watch_dir,
            state=state,
            api_url=args.api_url,
            token=args.token,
            workspace_id=args.workspace_id,
            instrument=args.instrument,
            run_id=args.run_id,
            dry_run=args.dry_run,
        )
        uploaded = sum(1 for r in results if r["status"] == "uploaded")
        skipped = sum(1 for r in results if r["status"] == "skipped_duplicate")
        errors = sum(1 for r in results if r["status"] == "error")
        logger.info(
            "One-shot scan complete: uploaded=%d skipped_duplicate=%d errors=%d",
            uploaded,
            skipped,
            errors,
        )
        return 1 if errors else 0

    watch_continuously(
        watch_dir=watch_dir,
        state=state,
        api_url=args.api_url,
        token=args.token,
        workspace_id=args.workspace_id,
        instrument=args.instrument,
        run_id=args.run_id,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
