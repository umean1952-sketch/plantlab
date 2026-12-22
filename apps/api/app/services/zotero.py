"""Zotero Local API bridge (read-only local desktop integration).

Privacy & Copyright:
- Connects ONLY to the user's local Zotero desktop HTTP API (default http://127.0.0.1:23119/api/users/0).
- Rejects non-local hosts to prevent SSRF or remote paywall fetching.
- Never asks for or stores Zotero cloud credentials or university passwords.
- Local PDF attachments are imported only on explicit user opt-in and respect retain_pdf=False by default.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("plantlab.zotero")

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}

ZOTERO_SETUP_NOTE = (
    "无法连接到 Zotero 桌面端本地 API。请打开 Zotero 7+ 客户端，进入 "
    "设置 → 高级 → 勾选「允许此计算机上的其他应用程序与 Zotero 通信」，并确认 "
    "http://127.0.0.1:23119 可访问。"
)


def normalize_zotero_base_url(url: str | None, default_url: str) -> str:
    candidate = (url or default_url or "http://127.0.0.1:23119/api/users/0").strip().rstrip("/")
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("zotero_url must be a valid local http(s) URL")
    if parsed.hostname.lower() not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            "zotero_url must point to a local Zotero desktop host (127.0.0.1, localhost, ::1, or host.docker.internal)"
        )
    return candidate


def _format_creators(creators: Any) -> list[str]:
    if not isinstance(creators, list):
        return []
    names: list[str] = []
    for c in creators:
        if not isinstance(c, dict):
            continue
        if c.get("name"):
            names.append(str(c["name"]).strip())
        else:
            first = str(c.get("firstName") or "").strip()
            last = str(c.get("lastName") or "").strip()
            full = f"{first} {last}".strip()
            if full:
                names.append(full)
    return names


def _parse_collection(raw: dict[str, Any]) -> dict[str, Any]:
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    return {
        "key": str(raw.get("key") or data.get("key") or ""),
        "name": str(data.get("name") or "Untitled Collection"),
        "num_items": int(meta.get("numItems") or 0),
    }


def _parse_attachment(raw: dict[str, Any], base_url: str) -> dict[str, Any] | None:
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    content_type = str(data.get("contentType") or "").lower()
    filename = str(data.get("filename") or data.get("title") or "").strip()
    if content_type != "application/pdf" and not filename.lower().endswith(".pdf"):
        return None
    key = str(raw.get("key") or data.get("key") or "").strip()
    if not key:
        return None
    return {
        "key": key,
        "parent_key": str(data.get("parentItem") or "").strip() or None,
        "filename": filename or f"{key}.pdf",
        "content_type": content_type or "application/pdf",
        "file_url": f"{base_url}/items/{key}/file",
    }


def _parse_item(
    raw: dict[str, Any],
    base_url: str,
    attachments_by_parent: dict[str, list[dict[str, Any]]],
) -> dict[str, Any] | None:
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    item_type = str(data.get("itemType") or "")
    if item_type in {"attachment", "note", "annotation"}:
        return None

    key = str(raw.get("key") or data.get("key") or "").strip()
    if not key:
        return None

    attachments = list(attachments_by_parent.get(key, []))
    # Also check Zotero v3 embedded links.attachment if present
    links = raw.get("links") if isinstance(raw.get("links"), dict) else {}
    att_link = links.get("attachment")
    if isinstance(att_link, dict):
        att_type = str(att_link.get("attachmentType") or "").lower()
        href = str(att_link.get("href") or "")
        if att_type == "application/pdf" and "/items/" in href:
            att_key = href.rstrip("/").split("/items/")[-1].split("/")[0]
            if att_key and not any(a["key"] == att_key for a in attachments):
                attachments.append(
                    {
                        "key": att_key,
                        "parent_key": key,
                        "filename": str(att_link.get("title") or f"{att_key}.pdf"),
                        "content_type": "application/pdf",
                        "file_url": f"{base_url}/items/{att_key}/file",
                    }
                )

    venue = (
        str(data.get("publicationTitle") or "").strip()
        or str(data.get("journalAbbreviation") or "").strip()
        or str(data.get("proceedingsTitle") or "").strip()
        or None
    )

    return {
        "key": key,
        "item_type": item_type or "journalArticle",
        "title": str(data.get("title") or "Untitled Item").strip(),
        "authors": _format_creators(data.get("creators")),
        "doi": str(data.get("DOI") or "").strip() or None,
        "url": str(data.get("url") or "").strip() or None,
        "abstract": str(data.get("abstractNote") or "").strip() or None,
        "venue": venue,
        "date": str(data.get("date") or "").strip() or None,
        "pdf_attachments": attachments,
    }


def check_zotero_status(base_url: str) -> dict[str, Any]:
    """Probe local Zotero desktop API and return collections or zotero_unreachable."""
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(f"{base_url}/collections", params={"limit": 50})
            resp.raise_for_status()
            raw_cols = resp.json()
            collections = [
                _parse_collection(c) for c in raw_cols if isinstance(c, dict)
            ] if isinstance(raw_cols, list) else []
            return {
                "status": "connected",
                "reachable": True,
                "base_url": base_url,
                "collections_count": len(collections),
                "collections": collections,
                "setup_note": None,
                "error": None,
            }
    except Exception as exc:
        logger.info("Zotero local API unreachable at %s: %s", base_url, exc)
        return {
            "status": "zotero_unreachable",
            "reachable": False,
            "base_url": base_url,
            "collections_count": 0,
            "collections": [],
            "setup_note": ZOTERO_SETUP_NOTE,
            "error": str(exc),
        }


def list_zotero_items(
    base_url: str,
    *,
    collection_key: str | None = None,
    q: str | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """List collections, bibliographic items, and local PDF attachments from Zotero desktop."""
    safe_limit = max(1, min(limit, 100))
    try:
        with httpx.Client(timeout=5.0) as client:
            cols_resp = client.get(f"{base_url}/collections", params={"limit": 50})
            cols_resp.raise_for_status()
            raw_cols = cols_resp.json()
            collections = [
                _parse_collection(c) for c in raw_cols if isinstance(c, dict)
            ] if isinstance(raw_cols, list) else []

            items_path = (
                f"{base_url}/collections/{collection_key}/items/top"
                if collection_key
                else f"{base_url}/items/top"
            )
            params: dict[str, Any] = {"limit": safe_limit}
            if q and q.strip():
                params["q"] = q.strip()
            items_resp = client.get(items_path, params=params)
            items_resp.raise_for_status()
            raw_items = items_resp.json()

            attachments_by_parent: dict[str, list[dict[str, Any]]] = {}
            try:
                att_resp = client.get(
                    f"{base_url}/items",
                    params={"itemType": "attachment", "limit": 100},
                )
                if att_resp.status_code == 200:
                    raw_atts = att_resp.json()
                    if isinstance(raw_atts, list):
                        for raw_att in raw_atts:
                            if not isinstance(raw_att, dict):
                                continue
                            parsed_att = _parse_attachment(raw_att, base_url)
                            if parsed_att and parsed_att["parent_key"]:
                                attachments_by_parent.setdefault(
                                    parsed_att["parent_key"], []
                                ).append(parsed_att)
            except Exception as exc:
                logger.debug("Optional attachment batch fetch skipped: %s", exc)

            parsed_items: list[dict[str, Any]] = []
            if isinstance(raw_items, list):
                for raw_item in raw_items:
                    if not isinstance(raw_item, dict):
                        continue
                    item = _parse_item(raw_item, base_url, attachments_by_parent)
                    if item is not None:
                        parsed_items.append(item)

            return {
                "status": "connected",
                "reachable": True,
                "base_url": base_url,
                "collections": collections,
                "items": parsed_items,
                "setup_note": None,
                "error": None,
            }
    except Exception as exc:
        logger.info("Zotero local API unreachable while listing items at %s: %s", base_url, exc)
        return {
            "status": "zotero_unreachable",
            "reachable": False,
            "base_url": base_url,
            "collections": [],
            "items": [],
            "setup_note": ZOTERO_SETUP_NOTE,
            "error": str(exc),
        }


def fetch_zotero_item_for_import(
    base_url: str,
    item_key: str,
    *,
    attachment_key: str | None = None,
    include_pdf: bool = False,
) -> dict[str, Any]:
    """Fetch a single item's metadata and optional local PDF attachment bytes from Zotero desktop."""
    with httpx.Client(timeout=10.0) as client:
        item_resp = client.get(f"{base_url}/items/{item_key}")
        item_resp.raise_for_status()
        raw_item = item_resp.json()
        if not isinstance(raw_item, dict):
            raise ValueError("Unexpected Zotero item response format")

        attachments_by_parent: dict[str, list[dict[str, Any]]] = {}
        try:
            children_resp = client.get(f"{base_url}/items/{item_key}/children")
            if children_resp.status_code == 200:
                raw_children = children_resp.json()
                if isinstance(raw_children, list):
                    for child in raw_children:
                        if not isinstance(child, dict):
                            continue
                        parsed_att = _parse_attachment(child, base_url)
                        if parsed_att:
                            attachments_by_parent.setdefault(item_key, []).append(parsed_att)
        except Exception as exc:
            logger.debug("Fetching Zotero children failed for %s: %s", item_key, exc)

        parsed_item = _parse_item(raw_item, base_url, attachments_by_parent)
        if parsed_item is None:
            raise ValueError("Selected Zotero entry is not a bibliographic item")

        pdf_bytes: bytes | None = None
        pdf_filename: str | None = None

        if include_pdf:
            target_att_key = attachment_key
            if not target_att_key and parsed_item["pdf_attachments"]:
                target_att_key = parsed_item["pdf_attachments"][0]["key"]
                pdf_filename = parsed_item["pdf_attachments"][0]["filename"]
            elif target_att_key:
                for att in parsed_item["pdf_attachments"]:
                    if att["key"] == target_att_key:
                        pdf_filename = att["filename"]
                        break

            if target_att_key:
                file_resp = client.get(f"{base_url}/items/{target_att_key}/file")
                file_resp.raise_for_status()
                content = file_resp.content
                if content and len(content) <= 25 * 1024 * 1024:
                    pdf_bytes = content
                    pdf_filename = pdf_filename or f"{target_att_key}.pdf"

        return {
            "item": parsed_item,
            "pdf_bytes": pdf_bytes,
            "pdf_filename": pdf_filename,
        }
