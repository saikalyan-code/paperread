from __future__ import annotations

import re

from paperread.models.schemas import Section, TextBlock

CANONICAL_ALIASES: dict[str, list[str]] = {
    "abstract": ["abstract", "summary"],
    "introduction": ["introduction", "intro", "background and motivation"],
    "related_work": ["related work", "literature review", "prior work", "background"],
    "methods": ["methods", "methodology", "approach", "proposed method", "model", "proposed approach"],
    "experiments": ["experiments", "experimental setup", "experimental evaluation", "evaluation setup"],
    "results": ["results", "experimental results", "findings"],
    "discussion": ["discussion", "analysis"],
    "conclusion": ["conclusion", "conclusions", "concluding remarks"],
    "limitations": ["limitations", "limitation", "future work", "future directions"],
    "references": ["references", "bibliography"],
    "datasets": ["datasets", "data", "dataset"],
    "appendix": ["appendix", "supplementary"],
}

BACK_MATTER_CANONICAL = frozenset({"references", "appendix", "supplementary"})


def _canonicalize(title: str) -> str | None:
    normalized = re.sub(r"^\d+(\.\d+)*\s*", "", title.lower()).strip()
    normalized = re.sub(r"[^a-z0-9\s]", "", normalized)
    for canonical, aliases in CANONICAL_ALIASES.items():
        for alias in aliases:
            if normalized == alias or normalized.startswith(alias + " "):
                return canonical
    return None


def _is_title_line(text: str, title: str | None) -> bool:
    if not title:
        return False
    line = text.strip().lower()
    full = title.strip().lower()
    return line in full or full.startswith(line) or line.startswith(full.split()[0])


def _is_heading(block: TextBlock, median_size: float, *, title: str | None = None) -> bool:
    text = block.text.strip()
    if not text or len(text) > 120:
        return False
    if block.page == 1 and title and _is_title_line(text, title):
        return False
    if block.font_size >= median_size * 1.15:
        return True
    if re.match(r"^\d+(\.\d+)*\s+[A-Z]", text):
        return True
    if text.isupper() and len(text.split()) <= 8:
        return True
    return _canonicalize(text) is not None


def map_sections(blocks: list[TextBlock], *, title: str | None = None) -> list[Section]:
    if not blocks:
        return []

    sizes = [b.font_size for b in blocks if b.font_size > 0]
    median_size = sorted(sizes)[len(sizes) // 2] if sizes else 12.0

    sections: list[Section] = []
    current: Section | None = None
    buffer: list[str] = []

    def flush() -> None:
        nonlocal current, buffer
        if current is not None:
            current.content = "\n".join(buffer).strip()
            if current.content:
                sections.append(current)
        current = None
        buffer = []

    for block in blocks:
        if _is_heading(block, median_size, title=title):
            flush()
            title = block.text.strip()
            current = Section(
                title=title,
                canonical=_canonicalize(title),
                level=1 if block.font_size >= median_size * 1.3 else 2,
                page_start=block.page,
                page_end=block.page,
            )
        else:
            if current is None:
                current = Section(title="Preamble", canonical="preamble", page_start=block.page)
            buffer.append(block.text)
            current.page_end = block.page

    flush()

    if not sections and blocks:
        sections.append(
            Section(
                title="Full Document",
                canonical="full",
                content="\n".join(b.text for b in blocks),
                page_start=blocks[0].page,
                page_end=blocks[-1].page,
            )
        )
    return sections


def block_canonicals(
    blocks: list[TextBlock],
    *,
    title: str | None = None,
) -> list[str | None]:
    """Document-order canonical label per block (same rules as map_sections)."""
    if not blocks:
        return []

    sizes = [b.font_size for b in blocks if b.font_size > 0]
    median_size = sorted(sizes)[len(sizes) // 2] if sizes else 12.0
    current_canonical: str | None = None
    heading_title = title
    out: list[str | None] = []

    for block in blocks:
        if _is_heading(block, median_size, title=heading_title):
            heading_title = block.text.strip()
            current_canonical = _canonicalize(heading_title)
            out.append(current_canonical)
        else:
            if current_canonical is None:
                current_canonical = "preamble"
            out.append(current_canonical)
    return out


def filter_body_blocks(
    blocks: list[TextBlock],
    *,
    title: str | None = None,
) -> list[TextBlock]:
    """Drop references / appendix / supplementary tail; keep same-page body before those headings."""
    labels = block_canonicals(blocks, title=title)
    return [
        block
        for block, canonical in zip(blocks, labels)
        if canonical not in BACK_MATTER_CANONICAL
    ]


def get_section_text(sections: list[Section], *canonical_names: str) -> str:
    parts: list[str] = []
    for section in sections:
        if section.canonical in canonical_names:
            parts.append(f"## {section.title}\n{section.content}")
        for sub in section.subsections:
            if sub.canonical in canonical_names:
                parts.append(f"### {sub.title}\n{sub.content}")
    return "\n\n".join(parts)


def get_all_body_text(sections: list[Section], exclude: set[str] | None = None) -> str:
    exclude = exclude or {"references", "appendix"}
    parts = []
    for section in sections:
        if section.canonical not in exclude:
            parts.append(section.content)
    return "\n\n".join(parts)
