from __future__ import annotations

import asyncio
import logging
import traceback
from pathlib import Path

from paperread.agents.graph import run_analysis
from paperread.agents.state import PaperAnalysisState
from paperread.agents import staging_store
from paperread.config import settings
from paperread.errors import JobCancelledError
from paperread.ingestion.delegate import ingest_via_mcp_service
from paperread.ingestion.pipeline import ingest_pdf
from paperread.models.schemas import JobStatus, ReportSectionId
from paperread.storage import db
from paperread.storage.files import file_storage

ALL_SECTIONS = [sid.value for sid in ReportSectionId if sid != ReportSectionId.ASSETS]

PROGRESS_STEPS = ["ingestion"]
_pipeline = settings.report_pipeline.lower().strip()
if _pipeline == "staging":
    PROGRESS_STEPS.append("staging")
elif _pipeline == "section":
    PROGRESS_STEPS.append("section_index")
PROGRESS_STEPS.extend(ALL_SECTIONS)
PROGRESS_STEPS.append("compile")

logger = logging.getLogger(__name__)
_active_jobs: dict[str, asyncio.Task] = {}


async def _run_ingestion(paper_id: str, pdf_path: Path, filename: str):
    mode = settings.ingestion_mode.lower().strip()
    if mode == "mcp":
        return await ingest_via_mcp_service(paper_id, filename)
    return await asyncio.to_thread(ingest_pdf, pdf_path, paper_id, filename)


async def run_paper_analysis(
    job_id: str,
    paper_id: str,
    pdf_path: Path,
    filename: str,
    requested_sections: list[str] | None = None,
    *,
    skip_ingestion: bool = False,
) -> None:
    progress = {s: "pending" for s in PROGRESS_STEPS}
    await db.update_job(job_id, status=JobStatus.RUNNING, progress=progress)

    try:
        if skip_ingestion:
            document = file_storage.load_document(paper_id)
            if document is None:
                raise ValueError(f"No ingested document for paper_id {paper_id}")
            progress["ingestion"] = "completed"
            await db.update_job(job_id, progress=progress)
        else:
            progress["ingestion"] = "running"
            await db.update_job(job_id, progress=progress)

            document = await _run_ingestion(paper_id, pdf_path, filename)

            if await db.is_job_cancelled(job_id):
                raise JobCancelledError(job_id)

            progress["ingestion"] = "completed"
            await db.update_job(job_id, progress=progress)

        progress["compile"] = "pending"
        await db.update_job(job_id, progress=progress)

        state: PaperAnalysisState = {
            "paper_id": paper_id,
            "job_id": job_id,
            "document": document,
            "report_sections": {},
            "errors": [],
            "requested_sections": requested_sections or ALL_SECTIONS,
        }

        markdown, sections = await asyncio.to_thread(run_analysis, state)

        if await db.is_job_cancelled(job_id):
            raise JobCancelledError(job_id)

        file_storage.save_report(paper_id, markdown, sections)
        if not settings.keep_report_staging:
            staging_store.clear_staging(paper_id)
        await db.update_job(job_id, status=JobStatus.COMPLETED)
    except JobCancelledError:
        return
    except Exception as exc:
        if await db.is_job_cancelled(job_id):
            return
        logger.exception("Job %s failed for paper %s", job_id, paper_id)
        await db.update_job(
            job_id,
            status=JobStatus.FAILED,
            error=str(exc),
            progress={**progress, "error": traceback.format_exc()},
        )


def schedule_report_only(
    job_id: str,
    paper_id: str,
    pdf_path: Path,
    filename: str,
    requested_sections: list[str] | None = None,
) -> asyncio.Task:
    return schedule_analysis(
        job_id,
        paper_id,
        pdf_path,
        filename,
        requested_sections,
        skip_ingestion=True,
    )


def schedule_analysis(
    job_id: str,
    paper_id: str,
    pdf_path: Path,
    filename: str,
    requested_sections: list[str] | None = None,
    *,
    skip_ingestion: bool = False,
) -> asyncio.Task:
    task = asyncio.create_task(
        run_paper_analysis(
            job_id,
            paper_id,
            pdf_path,
            filename,
            requested_sections,
            skip_ingestion=skip_ingestion,
        )
    )
    _active_jobs[job_id] = task

    def _cleanup(t: asyncio.Task) -> None:
        _active_jobs.pop(job_id, None)

    task.add_done_callback(_cleanup)
    return task


async def cancel_analysis_job(job_id: str) -> bool:
    job = await db.get_job(job_id)
    if not job or job.status not in (JobStatus.PENDING, JobStatus.RUNNING):
        return False
    await db.update_job(job_id, status=JobStatus.CANCELLED)
    task = _active_jobs.get(job_id)
    if task and not task.done():
        task.cancel()
    return True
