from __future__ import annotations

import asyncio
import traceback
from pathlib import Path

from paperread.agents.graph import run_analysis
from paperread.agents.state import PaperAnalysisState
from paperread.ingestion.pipeline import ingest_pdf
from paperread.models.schemas import JobStatus, ReportSectionId
from paperread.storage import db
from paperread.storage.files import file_storage

ALL_SECTIONS = [sid.value for sid in ReportSectionId if sid != ReportSectionId.ASSETS]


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

        progress["ingestion"] = "completed"
        await db.update_job(job_id, progress=progress)

        state: PaperAnalysisState = {
            "paper_id": paper_id,
            "job_id": job_id,
            "document": document,
            "report_sections": {},
            "errors": [],
            "requested_sections": requested_sections or ALL_SECTIONS,
        }

        for sid in state["requested_sections"]:
            progress[sid] = "running"
        await db.update_job(job_id, progress=progress)

        markdown, sections = await asyncio.to_thread(run_analysis, state)

        for sid in state["requested_sections"]:
            progress[sid] = "completed"
        progress["compile"] = "completed"
        await db.update_job(job_id, progress=progress)

        file_storage.save_report(paper_id, markdown, sections)
        await db.update_job(job_id, status=JobStatus.COMPLETED, progress=progress)
    except Exception as exc:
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
    return asyncio.create_task(
        run_paper_analysis(job_id, paper_id, pdf_path, filename, requested_sections)
    )
