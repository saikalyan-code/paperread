from __future__ import annotations

import re

from paperread.models.schemas import Section, TextBlock

CANONICAL_ALIASES: dict[str, list[str]] = {
    "abstract": ["abstract", "summary"],
    "introduction": ["introduction", "intro", "background and motivation"],
    "related_work": ["related work", "related works", "literature review", "prior work", "background"],
    "methods": ["methods", "methodology", "approach", "proposed method", "model", "proposed approach"],
    "experiments": ["experiments", "experimental setup", "experimental evaluation", "evaluation setup"],
    "results": ["results", "experimental results", "findings"],
    "discussion": ["discussion", "analysis"],
    "conclusion": ["conclusion", "conclusions", "concluding remarks"],
    "limitations": ["limitations", "limitation", "future work", "future directions"],
    "references": ["references", "bibliography"],
    "datasets": ["datasets", "dataset"],
    "appendix": ["appendix", "supplementary"],
}

BACK_MATTER_CANONICAL = frozenset({"references", "appendix", "supplementary"})

_ARXIV_RE = re.compile(r"arxiv:\s*\d", re.I)
_URL_RE = re.compile(r"^(https?://|www\.)", re.I)
_NUMBERED_HEADING_RE = re.compile(r"^\d+(\.\d+)+\s+\S")
_APPENDIX_HEADING_RE = re.compile(r"^[A-Z]\.?\d+(\.\d+)*\s+\S")
_METRIC_ONLY_RE = re.compile(r"^[NH]@\d+$", re.I)
_PIPE_ONLY_RE = re.compile(r"^\|[^|]+\|$")


def uses_docling_blocks(blocks: list[TextBlock]) -> bool:
    return any(b.docling_label for b in blocks)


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


def _is_docling_section_header(block: TextBlock) -> bool:
    label = (block.docling_label or "").lower()
    return "section_header" in label


_SUBSECTION_NUMBER_RE = re.compile(r"^\d+\.\d+")
_TOP_LEVEL_CHAPTER_RE = re.compile(r"^\d+\s+[A-Za-z]")
_JUNK_HEADER_RE = re.compile(
    r"^(rule\s+\d|stage-|prompt|context:|meta-prompt|system prompt|instructions:|output format:|domain context|user prompt)",
    re.I,
)


def is_main_section_title(text: str, *, paper_title: str | None = None) -> bool:
    """Top-level paper sections only (no 2.1 / appendix / prompt blocks)."""
    text = text.strip()
    if not text:
        return False
    if _SUBSECTION_NUMBER_RE.match(text) or _APPENDIX_HEADING_RE.match(text):
        return False
    if re.match(r"^[A-Z]\s+[A-Za-z]", text) and _canonicalize(text) is None:
        return False
    if _JUNK_HEADER_RE.match(text):
        return False
    if text.endswith(":") and _canonicalize(text) is None:
        return False
    if not is_plausible_section_title(text, paper_title=paper_title):
        return False
    if _canonicalize(text):
        return True
    return bool(_TOP_LEVEL_CHAPTER_RE.match(text))


def _truncate_after_references(sections: list[Section]) -> list[Section]:
    out: list[Section] = []
    for section in sections:
        out.append(section)
        if section.canonical == "references":
            break
    return out


def is_plausible_section_title(text: str, *, paper_title: str | None = None) -> bool:
    """Reject common Docling false headers; accept real outline titles."""
    text = text.strip()
    if not text or len(text) > 100:
        return False
    if paper_title and _is_title_line(text, paper_title):
        return False
    lower = text.lower()
    if _ARXIV_RE.search(lower) or _URL_RE.match(lower):
        return False
    if _PIPE_ONLY_RE.match(text) or _METRIC_ONLY_RE.match(text):
        return False
    if text in {"IEEE", "P5"}:
        return False
    if _canonicalize(text):
        return True
    if _NUMBERED_HEADING_RE.match(text) or _APPENDIX_HEADING_RE.match(text):
        return True
    if re.match(r"^\d+\s+[A-Z]", text):
        return True
    if text.isupper() and 2 <= len(text.split()) <= 12:
        return True
    if text[0].islower():
        return False
    if text.endswith(",") and len(text.split()) > 4:
        return False
    if len(text.split()) > 14:
        return False
    digit_ratio = sum(ch.isdigit() for ch in text) / len(text)
    if digit_ratio > 0.35:
        return False
    if len(text) <= 72 and text[0].isupper():
        return True
    return False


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


def _is_section_boundary(
    block: TextBlock,
    median_size: float,
    *,
    title: str | None = None,
    docling_mode: bool = False,
) -> bool:
    text = block.text.strip()
    if not text:
        return False
    if docling_mode:
        if not _is_docling_section_header(block):
            return False
        return is_main_section_title(text, paper_title=title)
    return _is_heading(block, median_size, title=title)


def _docling_subsection_as_body(block: TextBlock, *, paper_title: str | None) -> bool:
    return _is_docling_section_header(block) and not is_main_section_title(
        block.text.strip(), paper_title=paper_title
    )


def map_sections(blocks: list[TextBlock], *, title: str | None = None) -> list[Section]:
    if not blocks:
        return []

    sizes = [b.font_size for b in blocks if b.font_size > 0]
    median_size = sorted(sizes)[len(sizes) // 2] if sizes else 12.0
    docling_mode = uses_docling_blocks(blocks)
    paper_title = title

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
        if docling_mode and current and current.canonical == "references":
            if _is_docling_section_header(block):
                flush()
                break

        if docling_mode and _docling_subsection_as_body(block, paper_title=paper_title):
            if current is None:
                current = Section(title="Preamble", canonical="preamble", page_start=block.page)
            buffer.append(block.text)
            current.page_end = block.page
            continue

        if _is_section_boundary(block, median_size, title=paper_title, docling_mode=docling_mode):
            flush()
            section_title = block.text.strip()
            level = block.heading_level if block.heading_level is not None else 1
            current = Section(
                title=section_title,
                canonical=_canonicalize(section_title),
                level=level,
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
    if docling_mode:
        sections = _truncate_after_references(sections)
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
    docling_mode = uses_docling_blocks(blocks)
    current_canonical: str | None = None
    heading_title = title
    out: list[str | None] = []

    for block in blocks:
        if docling_mode and current_canonical == "references" and _is_docling_section_header(block):
            out.extend(["references"] * (len(blocks) - len(out)))
            break

        if docling_mode and _docling_subsection_as_body(block, paper_title=heading_title):
            if current_canonical is None:
                current_canonical = "preamble"
            out.append(current_canonical)
            continue

        if _is_section_boundary(block, median_size, title=heading_title, docling_mode=docling_mode):
            heading_title = block.text.strip()
            current_canonical = _canonicalize(heading_title)
            out.append(current_canonical)
        else:
            if current_canonical is None:
                current_canonical = "preamble"
            out.append(current_canonical)
    if len(out) < len(blocks):
        out.extend(["references"] * (len(blocks) - len(out)))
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
