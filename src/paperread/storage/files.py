from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from paperread.config import settings
from paperread.models.schemas import JobProgress, JobStatus, PaperDocument, ReportSection


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FileStorage:
    def __init__(self, base_upload: Path | None = None, base_data: Path | None = None) -> None:
        self.upload_dir = base_upload or settings.upload_dir
        self.data_dir = base_data or settings.data_dir
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def paper_dir(self, paper_id: str) -> Path:
        path = self.upload_dir / paper_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def assets_dir(self, paper_id: str) -> Path:
        path = self.paper_dir(paper_id) / "assets"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def artifact_dir(self, paper_id: str) -> Path:
        path = self.data_dir / "artifacts" / paper_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_pdf(self, paper_id: str, filename: str, content: bytes) -> Path:
        dest = self.paper_dir(paper_id) / filename
        dest.write_bytes(content)
        return dest

    def pdf_path(self, paper_id: str, filename: str) -> Path:
        return self.paper_dir(paper_id) / filename

    def save_document(self, document: PaperDocument) -> Path:
        path = self.artifact_dir(document.paper_id) / "document.json"
        path.write_text(document.model_dump_json(indent=2), encoding="utf-8")
        return path

    def load_document(self, paper_id: str) -> PaperDocument | None:
        path = self.artifact_dir(paper_id) / "document.json"
        if not path.exists():
            return None
        return PaperDocument.model_validate_json(path.read_text(encoding="utf-8"))

    def save_report(self, paper_id: str, markdown: str, sections: list[ReportSection]) -> tuple[Path, Path]:
        artifact = self.artifact_dir(paper_id)
        md_path = artifact / "report.md"
        json_path = artifact / "report.json"
        md_path.write_text(markdown, encoding="utf-8")
        json_path.write_text(
            json.dumps([s.model_dump(mode="json") for s in sections], indent=2),
            encoding="utf-8",
        )
        return md_path, json_path

    def load_report_markdown(self, paper_id: str) -> str | None:
        path = self.artifact_dir(paper_id) / "report.md"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def load_report_json(self, paper_id: str) -> list[dict] | None:
        path = self.artifact_dir(paper_id) / "report.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def asset_path(self, paper_id: str, filename: str) -> Path | None:
        path = self.assets_dir(paper_id) / filename
        return path if path.exists() else None


file_storage = FileStorage()


def new_paper_id() -> str:
    return uuid.uuid4().hex[:12]


def new_job_id() -> str:
    return uuid.uuid4().hex[:16]
