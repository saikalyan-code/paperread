from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from paperread.config import settings
from paperread.service import run_paper_analysis
from paperread.storage import db
from paperread.storage.files import file_storage, new_paper_id

mcp = FastMCP("paperread")


@mcp.tool()
async def upload_paper(file_path: str) -> dict:
    """Upload a PDF from a local file path and start analysis. Returns paper_id and job_id."""
    path = Path(file_path)
    if not path.exists() or path.suffix.lower() != ".pdf":
        return {"error": "File not found or not a PDF"}

    paper_id = new_paper_id()
    content = path.read_bytes()
    file_storage.save_pdf(paper_id, path.name, content)
    job = await db.create_job(paper_id)

    asyncio.create_task(
        run_paper_analysis(job.job_id, paper_id, file_storage.pdf_path(paper_id, path.name), path.name)
    )
    return {"paper_id": paper_id, "job_id": job.job_id, "filename": path.name}


@mcp.tool()
async def upload_paper_base64(filename: str, content_base64: str) -> dict:
    """Upload a PDF via base64-encoded content."""
    if not filename.lower().endswith(".pdf"):
        return {"error": "Filename must end with .pdf"}

    paper_id = new_paper_id()
    content = base64.b64decode(content_base64)
    file_storage.save_pdf(paper_id, filename, content)
    job = await db.create_job(paper_id)

    asyncio.create_task(
        run_paper_analysis(job.job_id, paper_id, file_storage.pdf_path(paper_id, filename), filename)
    )
    return {"paper_id": paper_id, "job_id": job.job_id}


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
    job = await db.create_job(paper_id)
    asyncio.create_task(run_paper_analysis(job.job_id, paper_id, pdf_path, filename, requested))
    return {"job_id": job.job_id, "paper_id": paper_id, "sections": requested or "all"}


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
async def extract_assets(paper_id: str) -> str:
    """List extracted figures, tables, and pseudocode for a paper."""
    doc = file_storage.load_document(paper_id)
    if not doc:
        return "Document not found. Run analysis first."
    return json.dumps([a.model_dump() for a in doc.assets], indent=2)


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
    """Run MCP as a standalone Streamable HTTP server (Docker service on port 8002)."""
    import asyncio

    import uvicorn

    asyncio.run(_ensure_storage())
    uvicorn.run(
        mcp.streamable_http_app(),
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
