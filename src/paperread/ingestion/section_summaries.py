from __future__ import annotations

import re
from collections.abc import Callable

from paperread.ingestion.section_reading_notes import (
    build_reading_note,
    reading_note_markdown,
    summarize_section_with_insights,
)
from paperread.config import settings
from paperread.ingestion.section_mapper import BACK_MATTER_CANONICAL, is_main_section_title
from paperread.models.schemas import PaperDocument, Section

_SNIPPET_SYSTEM = """Summarize the given excerpt from one section of a research paper.
Be factual; do not invent numbers or citations. Use 2–4 sentences."""

_MERGE_SYSTEM = """Merge these partial summaries of one paper section into one coherent summary.
Remove redundancy; keep key claims, methods, and results. Use 3–6 sentences."""

_FINAL_SYSTEM = """Summarize this full section of a research paper in 3–6 sentences.
Be factual; preserve important numbers when present."""


def is_references_heading(section: Section) -> bool:
    if section.canonical == "references":
        return True
    title = re.sub(r"^\d+(\.\d+)*\s*", "", section.title.lower()).strip()
    return title.startswith("reference")


def should_summarize_section(section: Section, *, paper_title: str | None = None) -> bool:
    if is_references_heading(section):
        return False
    if section.canonical in BACK_MATTER_CANONICAL or section.canonical == "preamble":
        return False
    text = section.content.strip()
    if len(text) < 80:
        return False
    return is_main_section_title(section.title, paper_title=paper_title)


def _snippet_char_budget(system: str, section_title: str) -> int:
    from paperread.llm.router import _estimate_tokens, _fit_user_context

    header = f"Section: {section_title}\n\n"
    user_sample = header + "x" * 100
    fitted = _fit_user_context(system, user_sample)
    # _fit_user_context truncates user; derive max body chars from a probe
    reserved = len(header) + 64
    max_tokens = settings.llm_max_context_tokens - settings.llm_max_output_tokens - _estimate_tokens(system) - 64
    return max(800, max_tokens * 3 - reserved)


def chunk_section_text(text: str, max_chars: int) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    paragraphs = re.split(r"\n\s*\n", text)
    chunks: list[str] = []
    buf: list[str] = []
    size = 0
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        extra = len(para) + (2 if buf else 0)
        if buf and size + extra > max_chars:
            chunks.append("\n\n".join(buf))
            buf = [para]
            size = len(para)
        else:
            buf.append(para)
            size += extra
    if buf:
        chunks.append("\n\n".join(buf))
    if not chunks:
        return [text[:max_chars]]
    return chunks


def _summarize_snippet(section_title: str, excerpt: str) -> str:
    from paperread.llm.router import complete

    user = f"Section: {section_title}\n\n{excerpt.strip()}"
    return complete("section_summary", _SNIPPET_SYSTEM, user, temperature=0.2).strip()


def _merge_partials(section_title: str, partials: list[str]) -> str:
    from paperread.llm.router import complete

    body = "\n\n---\n\n".join(p.strip() for p in partials if p.strip())
    user = f"Section: {section_title}\n\nPartial summaries:\n\n{body}"
    return complete("section_summary", _MERGE_SYSTEM, user, temperature=0.2).strip()


def summarize_section_content(section_title: str, content: str) -> str:
    content = content.strip()
    if not content:
        return ""
    budget = _snippet_char_budget(_SNIPPET_SYSTEM, section_title)
    chunks = chunk_section_text(content, budget)
    if len(chunks) == 1:
        from paperread.llm.router import _fit_user_context, complete

        user = f"Section: {section_title}\n\n{chunks[0]}"
        user = _fit_user_context(_FINAL_SYSTEM, user)
        return complete("section_summary", _FINAL_SYSTEM, user, temperature=0.2).strip()
    partials = [_summarize_snippet(section_title, chunk) for chunk in chunks]
    return _merge_partials(section_title, partials)


def count_sections_to_summarize(document: PaperDocument) -> int:
    paper_title = document.title
    past_references = False
    n = 0
    for section in document.sections:
        if past_references or is_references_heading(section):
            if is_references_heading(section):
                past_references = True
            continue
        if should_summarize_section(section, paper_title=paper_title):
            n += 1
    return n


def summarize_document_sections(
    document: PaperDocument,
    after_each: Callable[[PaperDocument, int, int], None] | None = None,
) -> PaperDocument:
    paper_title = document.title
    past_references = False
    planned_total = count_sections_to_summarize(document)
    done = 0
    document.section_insights = []
    document.reading_note = None
    for section in document.sections:
        if past_references or is_references_heading(section):
            section.summary = None
            if is_references_heading(section):
                past_references = True
            continue
        if not should_summarize_section(section, paper_title=paper_title):
            section.summary = None
            continue
        try:
            summary, insight = summarize_section_with_insights(section.title, section.content)
            section.summary = summary or None
            if insight.has_content():
                document.section_insights.append(insight)
        except Exception:
            section.summary = None
        done += 1
        if after_each:
            after_each(document, done, planned_total)
    try:
        document.reading_note = build_reading_note(document)
    except Exception:
        document.reading_note = None
    return document


def section_summaries_markdown(document: PaperDocument) -> str:
    title = document.title or document.filename
    lines = [f"# {title}", "", "## Section summaries", ""]
    past_references = False
    for section in document.sections:
        if is_references_heading(section):
            past_references = True
            continue
        if past_references or section.canonical == "preamble":
            continue
        if not section.summary:
            continue
        lines.append(f"### {section.title}")
        lines.append("")
        lines.append(section.summary.strip())
        lines.append("")
    return "\n".join(lines).strip() + "\n"
