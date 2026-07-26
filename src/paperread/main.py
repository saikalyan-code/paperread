from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from paperread.config import settings
from paperread.ingestion.overview_figures import overview_figure_assets
from paperread.models.schemas import (
    DocumentSectionsResponse,
    JobProgress,
    OverviewFigureSummary,
    PdfSectionSummary,
    ReportResponse,
    UploadResponse,
)
from paperread.service import cancel_analysis_job, schedule_analysis, schedule_report_only
from paperread.storage import db
from paperread.storage.files import file_storage, new_paper_id

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    await db.init_db()
    yield


app = FastAPI(title="PaperRead", version="0.1.0", lifespan=lifespan)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def web_ui():
    index = STATIC_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=404, detail="Web UI not found")
    return FileResponse(index, media_type="text/html")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "paperread"}


@app.post("/papers/upload", response_model=UploadResponse)
async def upload_paper(
    file: UploadFile = File(...),
    sections: str | None = Query(None, description="Comma-separated section ids a-j"),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")

    paper_id = new_paper_id()
    file_storage.save_pdf(paper_id, file.filename, content)
    pdf_path = file_storage.pdf_path(paper_id, file.filename)

    requested = [s.strip() for s in sections.split(",")] if sections else None
    job = await db.create_job(paper_id)

    schedule_analysis(job.job_id, paper_id, pdf_path, file.filename, requested)

    return UploadResponse(job_id=job.job_id, paper_id=paper_id)


@app.post("/papers/{paper_id}/analyze", response_model=UploadResponse)
async def analyze_paper(
    paper_id: str,
    sections: str | None = Query(None, description="Comma-separated section ids a-j"),
):
    """Run LLM report on an already-ingested paper (ingestion happens on MCP)."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found; ingest via MCP first")

    pdf_path = file_storage.pdf_path(paper_id, doc.filename)
    requested = [s.strip() for s in sections.split(",")] if sections else None
    job = await db.create_job(paper_id)
    schedule_report_only(job.job_id, paper_id, pdf_path, doc.filename, requested)
    return UploadResponse(job_id=job.job_id, paper_id=paper_id)


@app.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    cancelled = await cancel_analysis_job(job_id)
    if not cancelled:
        raise HTTPException(status_code=409, detail="Job is not running or already finished")
    return {"job_id": job_id, "status": "cancelled"}


@app.get("/jobs/{job_id}", response_model=JobProgress)
async def get_job(job_id: str):
    job = await db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/papers/{paper_id}/report", response_model=ReportResponse)
async def get_report(
    paper_id: str,
    format: str = Query("markdown", pattern="^(markdown|json)$"),
):
    if format == "markdown":
        content = file_storage.load_report_markdown(paper_id)
        if content is None:
            raise HTTPException(status_code=404, detail="Report not found")
        return ReportResponse(paper_id=paper_id, format="markdown", content=content)

    sections = file_storage.load_report_json(paper_id)
    if sections is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return ReportResponse(paper_id=paper_id, format="json", content={"sections": sections})


@app.get("/papers/{paper_id}/assets/{asset_name}")
async def get_asset(paper_id: str, asset_name: str):
    path = file_storage.asset_path(paper_id, asset_name)
    if not path:
        raise HTTPException(status_code=404, detail="Asset not found")
    media = "image/png" if asset_name.endswith(".png") else "text/csv" if asset_name.endswith(".csv") else "text/plain"
    return FileResponse(path, media_type=media)


@app.get("/papers/{paper_id}/sections", response_model=DocumentSectionsResponse)
async def get_pdf_sections(paper_id: str):
    doc = file_storage.load_document(paper_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    sections = [
        PdfSectionSummary(
            title=s.title,
            canonical=s.canonical,
            level=s.level,
            page_start=s.page_start,
            page_end=s.page_end,
            content_chars=len(s.content),
            summary=s.summary,
        )
        for s in doc.sections
    ]
    overview = [
        OverviewFigureSummary(filename=a.filename, caption=a.caption, page=a.page)
        for a in overview_figure_assets(doc)
    ]
    return DocumentSectionsResponse(
        paper_id=paper_id,
        title=doc.title,
        section_count=len(sections),
        sections=sections,
        overview_figures=overview,
        reading_note=doc.reading_note,
    )


@app.get("/papers/{paper_id}/document")
async def get_document(paper_id: str):
    doc = file_storage.load_document(paper_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return json.loads(doc.model_dump_json())


def create_app() -> FastAPI:
    return app
