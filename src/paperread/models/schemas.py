from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from paperread.models.reading_notes_schemas import PaperReadingNote, SectionInsightExtract


class ReportSectionId(str, Enum):
    INTRO = "a"
    LIT_REVIEW = "b"
    RESEARCH_GAP = "c"
    METHOD = "d"
    DATASETS = "e"
    EXPERIMENTS = "f"
    RESULTS = "g"
    NEW_METRICS = "h"
    CONCLUSION = "i"
    LIMITATIONS = "j"
    ASSETS = "k"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TextBlock(BaseModel):
    text: str
    page: int
    font_size: float = 0.0
    bbox: list[float] = Field(default_factory=list)
    docling_label: str | None = None
    heading_level: int | None = None


class Section(BaseModel):
    title: str
    canonical: str | None = None
    level: int = 1
    content: str = ""
    page_start: int = 0
    page_end: int = 0
    summary: str | None = None
    subsections: list["Section"] = Field(default_factory=list)


Section.model_rebuild()


class Reference(BaseModel):
    id: str
    raw: str
    title: str | None = None
    authors: str | None = None
    year: str | None = None
    inline_mentions: list[str] = Field(default_factory=list)


class Asset(BaseModel):
    id: str
    asset_type: str  # figure, table, pseudocode, equation_image
    filename: str
    caption: str | None = None
    page: int = 0
    section_hint: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Equation(BaseModel):
    id: str
    number: str | None = None
    latex_or_text: str = ""
    context: str = ""
    page: int = 0
    is_image: bool = False
    image_filename: str | None = None


class PaperDocument(BaseModel):
    paper_id: str
    filename: str
    title: str | None = None
    page_count: int = 0
    full_text: str = ""
    markdown: str = ""
    sections: list[Section] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    assets: list[Asset] = Field(default_factory=list)
    equations: list[Equation] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    section_insights: list[SectionInsightExtract] = Field(default_factory=list)
    reading_note: PaperReadingNote | None = None


class ReportSection(BaseModel):
    section_id: ReportSectionId
    title: str
    content: str
    assets: list[str] = Field(default_factory=list)


class JobProgress(BaseModel):
    job_id: str
    paper_id: str
    status: JobStatus
    progress: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class UploadResponse(BaseModel):
    job_id: str
    paper_id: str
    message: str = "Analysis started"


class ReportResponse(BaseModel):
    paper_id: str
    format: str
    content: str | dict[str, Any]


class PdfSectionSummary(BaseModel):
    title: str
    canonical: str | None = None
    level: int = 1
    page_start: int = 0
    page_end: int = 0
    content_chars: int = 0
    summary: str | None = None


class OverviewFigureSummary(BaseModel):
    filename: str
    caption: str | None = None
    page: int = 0


class DocumentSectionsResponse(BaseModel):
    paper_id: str
    title: str | None = None
    section_count: int
    sections: list[PdfSectionSummary]
    overview_figures: list[OverviewFigureSummary] = Field(default_factory=list)
    reading_note: PaperReadingNote | None = None
