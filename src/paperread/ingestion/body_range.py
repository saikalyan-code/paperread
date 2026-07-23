from __future__ import annotations

from paperread.ingestion.paragraphs import Paragraph, segment_paragraphs
from paperread.ingestion.section_mapper import BACK_MATTER_CANONICAL, block_canonicals, filter_body_blocks
from paperread.models.schemas import Section, TextBlock


def back_matter_mask(blocks: list[TextBlock], *, title: str | None = None) -> list[bool]:
    labels = block_canonicals(blocks, title=title)
    return [c in BACK_MATTER_CANONICAL for c in labels]


def excluded_pages(sections: list[Section]) -> set[int]:
    """Pages touched by back-matter sections (coarse; prefer block-level filters)."""
    pages: set[int] = set()
    for section in sections:
        if section.canonical in BACK_MATTER_CANONICAL:
            for page in range(section.page_start, section.page_end + 1):
                pages.add(page)
    return pages


def body_paragraphs(
    blocks: list[TextBlock],
    _sections: list[Section] | None = None,
    *,
    title: str | None = None,
) -> list[Paragraph]:
    filtered = filter_body_blocks(blocks, title=title)
    return segment_paragraphs(filtered)
