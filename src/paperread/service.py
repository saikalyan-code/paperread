from __future__ import annotations

import asyncio
import logging
import traceback
from pathlib import Path

from paperread.agents.graph import run_analysis
from paperread.agents.state import PaperAnalysisState
from paperread.errors import JobCancelledError
from paperread.ingestion.pipeline import ingest_pdf
from paperread.models.schemas import JobStatus, ReportSectionId
from paperread.storage import db
from paperread.storage.files import file_storage

ALL_SECTIONS = [sid.value for sid in ReportSectionId if sid != ReportSectionId.ASSETS]

logger = logging.getLogger(__name__)
_active_jobs: dict[str, asyncio.Task] = {}


async def run_paper_analysis(
    job_id: str,
    paper_id: str,
    pdf_path: Path,
    filename: str,
    requested_sections: list[str] | None = None,
) -> None:
    progress = {s: "pending" for s in (requested_sections or ALL_SECTIONS)}
    await db.update_job(job_id, status=JobStatus.RUNNING, progress=progress)

    try:
        progress["ingestion"] = "running"
        await db.update_job(job_id, progress=progress)

        document = await asyncio.to_thread(ingest_pdf, pdf_path, paper_id, filename)

        if await db.is_job_cancelled(job_id):
            raise JobCancelledError(job_id)

        progress["ingestion"] = "completed"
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


def schedule_analysis(
    job_id: str,
    paper_id: str,
    pdf_path: Path,
    filename: str,
    requested_sections: list[str] | None = None,
) -> asyncio.Task:
    task = asyncio.create_task(
        run_paper_analysis(job_id, paper_id, pdf_path, filename, requested_sections)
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
