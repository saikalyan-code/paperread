from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from paperread.ingestion.pipeline import ingest_pdf
from paperread.storage.files import file_storage

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ingest"])


class IngestRequest(BaseModel):
    paper_id: str
    filename: str


class IngestResponse(BaseModel):
    paper_id: str
    title: str | None = None
    page_count: int = 0
    section_count: int = 0
    reference_count: int = 0
    parser: str | None = None


@router.get("/health")
async def ingest_health() -> dict:
    return {"status": "ok", "service": "paperread-mcp-ingest"}


@router.post("/ingest", response_model=IngestResponse)
async def ingest_paper_http(body: IngestRequest) -> IngestResponse:
    pdf_path = file_storage.pdf_path(body.paper_id, body.filename)
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"PDF not found for paper_id {body.paper_id}")

    try:
        document = await asyncio.to_thread(
            ingest_pdf, pdf_path, body.paper_id, body.filename
        )
    except Exception as exc:
        logger.exception("Ingest failed for %s", body.paper_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return IngestResponse(
        paper_id=body.paper_id,
        title=document.title,
        page_count=document.page_count,
        section_count=len(document.sections),
        reference_count=len(document.references),
        parser=document.metadata.get("parser"),
    )
