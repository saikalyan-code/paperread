from __future__ import annotations

from pydantic import BaseModel, Field


class SectionInsightExtract(BaseModel):
    """Per-section LLM extraction while summarizing."""

    section_title: str = ""
    mentions_research_gap: bool = False
    research_gap_points: list[str] = Field(default_factory=list)
    mentions_future_scope: bool = False
    future_scope_points: list[str] = Field(default_factory=list)

    def has_content(self) -> bool:
        return bool(self.research_gap_points or self.future_scope_points)


class SimilarWorkLink(BaseModel):
    title: str
    url: str


class ReadingNoteOpinion(BaseModel):
    research_gap_comment: str = ""
    similar_work: list[SimilarWorkLink] = Field(default_factory=list)
    future_scope_comment: str = ""


class PaperReadingNote(BaseModel):
    """Synthesized NOTE block stored on the document after all sections are summarized."""

    details_paragraph: str = ""
    opinion: ReadingNoteOpinion = Field(default_factory=ReadingNoteOpinion)
    research_gap_bullets: list[str] = Field(default_factory=list)
    future_scope_bullets: list[str] = Field(default_factory=list)
