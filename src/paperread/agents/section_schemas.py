from __future__ import annotations

from pydantic import BaseModel, Field


class SectionExtractResponse(BaseModel):
    summary: str = ""
    report_sections: list[str] = Field(default_factory=list)
    contains_research_gap: bool = False
    contains_limitations: bool = False
    gap_text: str = ""
    limitations_text: str = ""
    key_numbers: list[str] = Field(default_factory=list)
    grounded: bool = True
    issues: str = ""


class SectionVerifyResponse(BaseModel):
    summary: str = ""
    gap_text: str = ""
    limitations_text: str = ""
    grounded: bool = True
    issues: str = ""


class PdfSectionUnit(BaseModel):
    unit_id: str
    title: str
    canonical: str | None = None
    page_start: int = 0
    text: str
