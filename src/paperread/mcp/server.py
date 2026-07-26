from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from paperread.analysis.delegate import AnalysisDelegateError, start_report_on_api
from paperread.config import settings
from paperread.ingestion.docling_parser import convert_pdf_to_markdown, docling_runtime_info
from paperread.ingestion.pipeline import ingest_pdf
from paperread.storage import db
from paperread.storage.files import file_storage, new_paper_id

mcp = FastMCP("paperread")


async def _ingest_on_mcp(paper_id: str, filename: str) -> dict | None:
    try:
        document = await asyncio.to_thread(ingest_pdf, file_storage.pdf_path(paper_id, filename), paper_id, filename)
    except Exception as exc:
        return {"error": str(exc), "paper_id": paper_id}
    return {
        "paper_id": paper_id,
        "title": document.title,
        "parser": document.metadata.get("parser"),
    }


async def _start_analysis_on_paperread(
    paper_id: str,
    requested_sections: list[str] | None = None,
) -> dict:
    try:
        return await start_report_on_api(paper_id, requested_sections)
    except AnalysisDelegateError as exc:
        return {"error": str(exc), "paper_id": paper_id}


@mcp.tool()
async def upload_paper(file_path: str) -> dict:
    """Upload a PDF, ingest on MCP (Docling), then run LLM report on paperread."""
    path = Path(file_path)
    if not path.exists() or path.suffix.lower() != ".pdf":
        return {"error": "File not found or not a PDF"}

    paper_id = new_paper_id()
    content = path.read_bytes()
    file_storage.save_pdf(paper_id, path.name, content)

    ingested = await _ingest_on_mcp(paper_id, path.name)
    if ingested and ingested.get("error"):
        return ingested

    result = await _start_analysis_on_paperread(paper_id)
    if result.get("error"):
        return result
    return {
        "paper_id": paper_id,
        "job_id": result.get("job_id"),
        "filename": path.name,
        **(ingested or {}),
    }


@mcp.tool()
async def upload_paper_base64(filename: str, content_base64: str) -> dict:
    """Upload a PDF via base64-encoded content."""
    if not filename.lower().endswith(".pdf"):
        return {"error": "Filename must end with .pdf"}

    paper_id = new_paper_id()
    content = base64.b64decode(content_base64)
    file_storage.save_pdf(paper_id, filename, content)

    ingested = await _ingest_on_mcp(paper_id, filename)
    if ingested and ingested.get("error"):
        return ingested

    result = await _start_analysis_on_paperread(paper_id)
    if result.get("error"):
        return result
    return {"paper_id": paper_id, "job_id": result.get("job_id"), **(ingested or {})}


@mcp.tool()
async def analyze_paper(paper_id: str, sections: str = "") -> dict:
    """Run or re-run analysis for an uploaded paper. sections: comma-separated ids a-j (empty = all)."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        pdf_files = list(file_storage.paper_dir(paper_id).glob("*.pdf"))
        if not pdf_files:
            return {"error": f"No PDF found for paper_id {paper_id}"}
        pdf_path = pdf_files[0]
        filename = pdf_path.name
    else:
        pdf_path = file_storage.pdf_path(paper_id, doc.filename)
        filename = doc.filename

    requested = [s.strip() for s in sections.split(",") if s.strip()] if sections else None

    if not file_storage.load_document(paper_id):
        ingested = await _ingest_on_mcp(paper_id, filename)
        if ingested and ingested.get("error"):
            return ingested

    result = await _start_analysis_on_paperread(paper_id, requested)
    if result.get("error"):
        return result
    return {"job_id": result.get("job_id"), "paper_id": paper_id, "sections": requested or "all"}


@mcp.tool()
async def get_job_status(job_id: str) -> dict:
    """Get async job status and per-section progress."""
    job = await db.get_job(job_id)
    if not job:
        return {"error": "Job not found"}
    return job.model_dump(mode="json")


@mcp.tool()
async def get_report(paper_id: str, format: str = "markdown") -> str:
    """Fetch the compiled analysis report for a paper."""
    if format == "json":
        data = file_storage.load_report_json(paper_id)
        return json.dumps(data, indent=2) if data else "Report not found"
    md = file_storage.load_report_markdown(paper_id)
    return md or "Report not found"


@mcp.tool()
async def get_section(paper_id: str, section_id: str) -> str:
    """Fetch one report section by id (a-j or k)."""
    sections = file_storage.load_report_json(paper_id)
    if not sections:
        return "Report not found"
    for section in sections:
        if section.get("section_id") == section_id:
            return f"# {section.get('title')}\n\n{section.get('content')}"
    return f"Section {section_id} not found"


@mcp.tool()
async def list_references(paper_id: str) -> str:
    """List structured bibliography extracted from the PDF."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        return "Document not found. Run analysis first."
    return json.dumps([r.model_dump() for r in doc.references], indent=2)


@mcp.tool()
async def get_reading_note(paper_id: str) -> str:
    """Return synthesized NOTE (gap/future digest + web-search opinion) for a paper."""
    doc = file_storage.load_document(paper_id)
    if not doc or not doc.reading_note:
        return "Reading note not found. Run section summarization first."
    return doc.reading_note.model_dump_json(indent=2)


@mcp.tool()
async def extract_overview_figures(paper_id: str) -> dict:
    """Re-extract up to two overview figures (LLM caption check via llama.cpp) and refresh report markdown."""
    from paperread.ingestion.overview_figures import refresh_overview_figures_for_paper

    try:
        figures = await asyncio.to_thread(refresh_overview_figures_for_paper, paper_id)
    except ValueError as exc:
        return {"error": str(exc), "paper_id": paper_id}
    except Exception as exc:
        return {"error": str(exc), "paper_id": paper_id}
    return {
        "paper_id": paper_id,
        "overview_figure_count": len(figures),
        "figures": [
            {"id": a.id, "filename": a.filename, "caption": a.caption, "page": a.page}
            for a in figures
        ],
    }


@mcp.tool()
async def extract_assets(paper_id: str) -> str:
    """List extracted figures and pseudocode for a paper."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        return "Document not found. Run analysis first."
    return json.dumps([a.model_dump() for a in doc.assets], indent=2)


@mcp.tool()
async def docling_status() -> dict:
    """Check Docling parser availability and configuration."""
    return await asyncio.to_thread(docling_runtime_info)


@mcp.tool()
async def ingest_paper(paper_id: str) -> dict:
    """Re-run PDF ingestion (Docling parser) for an uploaded paper; no LLM report."""
    doc = file_storage.load_document(paper_id)
    if doc:
        pdf_path = file_storage.pdf_path(paper_id, doc.filename)
        filename = doc.filename
    else:
        pdf_files = list(file_storage.paper_dir(paper_id).glob("*.pdf"))
        if not pdf_files:
            return {"error": f"No PDF found for paper_id {paper_id}"}
        pdf_path = pdf_files[0]
        filename = pdf_path.name

    if not pdf_path.exists():
        return {"error": f"PDF missing at {pdf_path}"}

    try:
        document = await asyncio.to_thread(ingest_pdf, pdf_path, paper_id, filename)
    except Exception as exc:
        return {"error": str(exc), "paper_id": paper_id}

    return {
        "paper_id": paper_id,
        "title": document.title,
        "page_count": document.page_count,
        "section_count": len(document.sections),
        "reference_count": len(document.references),
        "parser": document.metadata.get("parser", settings.pdf_parser_backend),
    }


@mcp.tool()
async def ingest_paper_file(file_path: str) -> dict:
    """Save a local PDF, ingest via Docling, and return paper_id (no LLM report)."""
    path = Path(file_path)
    if not path.exists() or path.suffix.lower() != ".pdf":
        return {"error": "File not found or not a PDF"}

    paper_id = new_paper_id()
    content = path.read_bytes()
    file_storage.save_pdf(paper_id, path.name, content)
    pdf_path = file_storage.pdf_path(paper_id, path.name)

    try:
        document = await asyncio.to_thread(ingest_pdf, pdf_path, paper_id, path.name)
    except Exception as exc:
        return {"error": str(exc), "paper_id": paper_id}

    return {
        "paper_id": paper_id,
        "filename": path.name,
        "title": document.title,
        "page_count": document.page_count,
        "section_count": len(document.sections),
        "reference_count": len(document.references),
        "parser": document.metadata.get("parser", settings.pdf_parser_backend),
    }


@mcp.tool()
async def docling_markdown_from_file(file_path: str) -> str:
    """Return Docling Markdown export for a local PDF (parse only, no storage)."""
    path = Path(file_path)
    if not path.exists() or path.suffix.lower() != ".pdf":
        return "Error: file not found or not a PDF"
    try:
        md = await asyncio.to_thread(convert_pdf_to_markdown, path)
    except Exception as exc:
        return f"Error: {exc}"
    return md


@mcp.tool()
async def get_document_sections(paper_id: str) -> str:
    """List ingested section titles and canonical labels for a paper."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        return "Document not found. Run ingest_paper or analysis first."
    payload = [
        {
            "title": s.title,
            "canonical": s.canonical,
            "page_start": s.page_start,
            "page_end": s.page_end,
            "content_chars": len(s.content),
        }
        for s in doc.sections
    ]
    return json.dumps(payload, indent=2)


@mcp.resource("paper://{paper_id}/document")
def paper_document_resource(paper_id: str) -> str:
    doc = file_storage.load_document(paper_id)
    return doc.model_dump_json(indent=2) if doc else "{}"


@mcp.resource("paper://{paper_id}/report.md")
def paper_report_resource(paper_id: str) -> str:
    return file_storage.load_report_markdown(paper_id) or ""


def main_stdio() -> None:
    import asyncio

    asyncio.run(_ensure_storage())
    mcp.run(transport="stdio")


def main_http() -> None:
    """MCP Streamable HTTP + ingest API (Docling runs in this service)."""
    import asyncio

    import uvicorn
    from fastapi import FastAPI

    from paperread.mcp.ingest_http import router as ingest_router

    asyncio.run(_ensure_storage())

    api = FastAPI(title="PaperRead MCP", version="0.1.0")
    api.include_router(ingest_router)
    api.mount("/", mcp.streamable_http_app())

    uvicorn.run(
        api,
        host=settings.mcp_host,
        port=settings.mcp_port,
        log_level="info",
    )


async def _ensure_storage() -> None:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    await db.init_db()


if __name__ == "__main__":
    main_stdio()
