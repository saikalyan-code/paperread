from __future__ import annotations

import logging
from pathlib import Path

import httpx

from paperread.config import settings
from paperread.models.schemas import PaperDocument
from paperread.storage.files import file_storage

logger = logging.getLogger(__name__)


class IngestionDelegateError(Exception):
    pass


async def ingest_via_mcp_service(paper_id: str, filename: str) -> PaperDocument:
    """Run PDF ingestion on the MCP service (Docling runs there only)."""
    base = settings.mcp_service_url.rstrip("/")
    url = f"{base}/ingest"
    payload = {"paper_id": paper_id, "filename": filename}
    timeout = httpx.Timeout(settings.mcp_ingest_timeout, connect=30.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise IngestionDelegateError(f"MCP ingest request failed: {exc}") from exc

    if response.status_code != 200:
        detail = (response.text or "")[:500]
        raise IngestionDelegateError(f"MCP ingest HTTP {response.status_code}: {detail}")

    doc = file_storage.load_document(paper_id)
    if doc is None:
        raise IngestionDelegateError("MCP ingest succeeded but document.json is missing")
    return doc
