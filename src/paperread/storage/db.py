from __future__ import annotations

import json
from datetime import datetime, timezone

import aiosqlite

from paperread.config import settings
from paperread.models.schemas import JobProgress, JobStatus
from paperread.storage.files import new_job_id

_DB_PATH = settings.data_dir / "paperread.db"


def _db_path() -> str:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return str(_DB_PATH)


async def init_db() -> None:
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                paper_id TEXT NOT NULL,
                status TEXT NOT NULL,
                progress TEXT NOT NULL DEFAULT '{}',
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        await db.commit()


async def create_job(paper_id: str) -> JobProgress:
    job_id = new_job_id()
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            "INSERT INTO jobs (job_id, paper_id, status, progress, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, paper_id, JobStatus.PENDING.value, "{}", now, now),
        )
        await db.commit()
    return JobProgress(
        job_id=job_id,
        paper_id=paper_id,
        status=JobStatus.PENDING,
        created_at=datetime.fromisoformat(now),
        updated_at=datetime.fromisoformat(now),
    )


async def get_job(job_id: str) -> JobProgress | None:
    async with aiosqlite.connect(_db_path()) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)) as cursor:
            row = await cursor.fetchone()
    if not row:
        return None
    return JobProgress(
        job_id=row["job_id"],
        paper_id=row["paper_id"],
        status=JobStatus(row["status"]),
        progress=json.loads(row["progress"]),
        error=row["error"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


async def update_job(
    job_id: str,
    *,
    status: JobStatus | None = None,
    progress: dict[str, str] | None = None,
    error: str | None = None,
) -> None:
    job = await get_job(job_id)
    if not job:
        return
    new_status = status or job.status
    new_progress = progress if progress is not None else job.progress
    new_error = error if error is not None else job.error
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(_db_path()) as db:
        await db.execute(
            "UPDATE jobs SET status = ?, progress = ?, error = ?, updated_at = ? WHERE job_id = ?",
            (new_status.value, json.dumps(new_progress), new_error, now, job_id),
        )
        await db.commit()


def merge_job_progress_sync(job_id: str, **entries: str) -> None:
    """Thread-safe progress patch for sync graph nodes (asyncio.to_thread)."""
    import sqlite3

    conn = sqlite3.connect(_db_path())
    try:
        row = conn.execute("SELECT progress FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return
        current = json.loads(row[0])
        current.update(entries)
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE jobs SET progress = ?, updated_at = ? WHERE job_id = ?",
            (json.dumps(current), now, job_id),
        )
        conn.commit()
    finally:
        conn.close()


def is_job_cancelled_sync(job_id: str) -> bool:
    import sqlite3

    conn = sqlite3.connect(_db_path())
    try:
        row = conn.execute("SELECT status FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return bool(row and row[0] == JobStatus.CANCELLED.value)
    finally:
        conn.close()


async def is_job_cancelled(job_id: str) -> bool:
    job = await get_job(job_id)
    return job is not None and job.status == JobStatus.CANCELLED
