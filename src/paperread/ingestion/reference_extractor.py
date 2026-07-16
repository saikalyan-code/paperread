from __future__ import annotations

import re

from paperread.models.schemas import Reference, Section
from paperread.ingestion.section_mapper import get_section_text

REF_LINE = re.compile(
    r"^\[(\d+)\]\s*(.+)$|^(?:\[\d+\])?\s*([A-Z][^\n]{10,}?)\s*\((\d{4})\)",
    re.MULTILINE,
)
INLINE_BRACKET = re.compile(r"\[(\d+(?:,\s*\d+)*)\]")
INLINE_AUTHOR_YEAR = re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?(?:\s+&\s+[A-Z][A-Za-z\-]+)?,\s*\d{4})\)")


def _parse_ref_fields(raw: str) -> tuple[str | None, str | None, str | None]:
    year_match = re.search(r"\b(19|20)\d{2}\b", raw)
    year = year_match.group(0) if year_match else None
    title_match = re.search(r"[\"“]([^\"”]+)[\"”]|\.?\s+([A-Z][^.]{10,80})\.", raw)
    title = None
    if title_match:
        title = title_match.group(1) or title_match.group(2)
    authors = raw.split(".")[0][:120] if raw else None
    return authors, title, year


def extract_references(sections: list[Section], full_text: str) -> list[Reference]:
    ref_section = next((s for s in sections if s.canonical == "references"), None)
    ref_text = ref_section.content if ref_section else ""

    if not ref_text:
        ref_text = _extract_trailing_references(full_text)

    references: list[Reference] = []
    numbered = re.findall(r"(?:^|\n)\[(\d+)\]\s*([^\n]+(?:\n(?!\[\d+\])[^\n]+)*)", ref_text)

    if numbered:
        for num, body in numbered:
            raw = body.strip()
            authors, title, year = _parse_ref_fields(raw)
            references.append(
                Reference(id=num, raw=raw, authors=authors, title=title, year=year)
            )
    else:
        lines = [ln.strip() for ln in ref_text.splitlines() if len(ln.strip()) > 30]
        for idx, line in enumerate(lines, start=1):
            authors, title, year = _parse_ref_fields(line)
            references.append(
                Reference(id=str(idx), raw=line, authors=authors, title=title, year=year)
            )

    _attach_inline_mentions(references, full_text)
    return references


def _extract_trailing_references(full_text: str) -> str:
    match = re.search(r"\n(references|bibliography)\s*\n", full_text, re.I)
    if match:
        return full_text[match.end() :]
    return ""


def references_cited_in_sections(
    sections: list[Section],
    references: list[Reference],
    *canonical_names: str,
) -> list[Reference]:
    """Return bibliography entries cited in the given sections (e.g. intro, related work, methods)."""
    section_text = get_section_text(sections, *canonical_names)
    if not section_text:
        return []

    ref_by_id = {r.id: r for r in references}
    cited_ids: list[str] = []
    seen: set[str] = set()

    for match in INLINE_BRACKET.finditer(section_text):
        for ref_id in re.findall(r"\d+", match.group(1)):
            if ref_id in ref_by_id and ref_id not in seen:
                cited_ids.append(ref_id)
                seen.add(ref_id)

    for match in INLINE_AUTHOR_YEAR.finditer(section_text):
        cite = match.group(1)
        for ref in references:
            if ref.id in seen:
                continue
            if ref.year and ref.year in cite:
                cited_ids.append(ref.id)
                seen.add(ref.id)

    return [ref_by_id[rid] for rid in cited_ids if rid in ref_by_id]


def format_cited_references(references: list[Reference]) -> str:
    if not references:
        return "No matched bibliography entries for in-text citations."
    lines = []
    for ref in references:
        lines.append(f"[{ref.id}] {ref.raw}")
    return "\n".join(lines)


def _attach_inline_mentions(references: list[Reference], full_text: str) -> None:
    ref_ids = {r.id for r in references}
    for match in INLINE_BRACKET.finditer(full_text):
        ids = re.findall(r"\d+", match.group(1))
        for ref_id in ids:
            if ref_id in ref_ids:
                ref = next(r for r in references if r.id == ref_id)
                snippet_start = max(0, match.start() - 80)
                snippet_end = min(len(full_text), match.end() + 80)
                ref.inline_mentions.append(full_text[snippet_start:snippet_end].strip())

    for match in INLINE_AUTHOR_YEAR.finditer(full_text):
        cite = match.group(1)
        for ref in references:
            if ref.year and ref.year in cite:
                snippet_start = max(0, match.start() - 80)
                snippet_end = min(len(full_text), match.end() + 80)
                ref.inline_mentions.append(full_text[snippet_start:snippet_end].strip())
