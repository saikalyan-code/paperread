from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from typing import Any

from paperread.agents.section_schemas import (
    PdfSectionUnit,
    SectionExtractResponse,
    SectionVerifyResponse,
)
from paperread.config import settings
from paperread.ingestion.section_mapper import BACK_MATTER_CANONICAL
from paperread.llm.router import complete
from paperread.models.schemas import PaperDocument, Section

logger = logging.getLogger(__name__)

_EXTRACT_SYSTEM = """You summarize one section of a research paper for a structured report (sections a–j).

Report ids: a=intro, b=prior work in narrative (not bibliography), c=research gap ONLY, d=method,
e=datasets, f=experiments, g=results/metrics (include numbers verbatim), h=new metrics/benchmarks,
i=conclusion, j=limitations/future work ONLY.

Rules:
- Use only facts from the provided section text. Set grounded=false if you had to guess.
- Put research-gap discussion in gap_text and set contains_research_gap=true; do NOT put gap content in summary.
- Put limitations/future-work discussion in limitations_text and set contains_limitations=true; do NOT put that in summary.
- summary: faithful overview for the report_sections you assign (complete sentences).
- key_numbers: list explicit metrics/values from the text (empty if none).
- report_sections: list all report ids this section supports (excluding c/j unless also other themes).

Return JSON only:
{"summary":"","report_sections":["a"],"contains_research_gap":false,"contains_limitations":false,
"gap_text":"","limitations_text":"","key_numbers":[],"grounded":true,"issues":""}"""

_VERIFY_SYSTEM = """You verify a section summary against source text. Fix hallucinations; keep numbers exact.

Return JSON only:
{"summary":"","gap_text":"","limitations_text":"","grounded":true,"issues":""}

Keep gap_text and limitations_text separate from summary (same rules as extraction)."""


def _parse_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return {}


def _truncate(text: str, max_chars: int = 14_000) -> str:
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 40]}\n\n[... section truncated ...]"


def _canonical_to_report_hints(canonical: str | None) -> list[str]:
    if not canonical:
        return []
    mapping = {
        "abstract": ["a"],
        "introduction": ["a", "b"],
        "preamble": ["a"],
        "related_work": ["b"],
        "methods": ["d"],
        "datasets": ["e"],
        "experiments": ["f"],
        "results": ["g"],
        "discussion": ["g", "i"],
        "conclusion": ["i"],
        "limitations": ["j"],
    }
    return mapping.get(canonical, [])


def collect_pdf_section_units(sections: list[Section]) -> list[PdfSectionUnit]:
    """Merge adjacent sections with the same canonical label into one LLM unit."""
    units: list[PdfSectionUnit] = []
    buffer_title = ""
    buffer_canonical: str | None = None
    buffer_pages: list[int] = []
    buffer_parts: list[str] = []
    unit_idx = 0

    def flush() -> None:
        nonlocal unit_idx, buffer_title, buffer_canonical, buffer_pages, buffer_parts
        text = "\n\n".join(buffer_parts).strip()
        if len(text) < 80:
            buffer_title = ""
            buffer_canonical = None
            buffer_pages = []
            buffer_parts = []
            return
        units.append(
            PdfSectionUnit(
                unit_id=f"unit_{unit_idx}",
                title=buffer_title or "Section",
                canonical=buffer_canonical,
                page_start=min(buffer_pages) if buffer_pages else 0,
                text=text,
            )
        )
        unit_idx += 1
        buffer_title = ""
        buffer_canonical = None
        buffer_pages = []
        buffer_parts = []

    for sec in sections:
        if sec.canonical in BACK_MATTER_CANONICAL:
            flush()
            continue
        content = sec.content.strip()
        if not content:
            continue
        if sec.canonical == buffer_canonical or (
            buffer_canonical is None and sec.canonical is None and buffer_parts
        ):
            buffer_parts.append(content)
            buffer_pages.append(sec.page_start)
            if not buffer_title:
                buffer_title = sec.title
        else:
            flush()
            buffer_title = sec.title
            buffer_canonical = sec.canonical
            buffer_pages = [sec.page_start]
            buffer_parts = [content]

    flush()
    return units


def _needs_verification(extract: SectionExtractResponse, source_text: str) -> bool:
    if not extract.grounded:
        return True
    if extract.issues.strip():
        return True
    if not extract.summary.strip() and len(source_text) > 200:
        return True
    has_nums = bool(re.search(r"\d+\.?\d*\s*%|\b\d+\.\d+\b", source_text))
    if has_nums and not extract.key_numbers and "g" in extract.report_sections:
        return True
    return False


def _extract_unit(unit: PdfSectionUnit) -> SectionExtractResponse:
    hints = _canonical_to_report_hints(unit.canonical)
    hint_line = f"Suggested report ids from PDF heading: {hints}\n\n" if hints else ""
    user = (
        f"PDF section title: {unit.title}\n"
        f"canonical: {unit.canonical or 'unknown'}\n"
        f"page: {unit.page_start}\n\n"
        f"{hint_line}"
        f"=== Section text ===\n{_truncate(unit.text)}"
    )
    raw = complete("section_extract", _EXTRACT_SYSTEM, user, temperature=0.1)
    data = _parse_json(raw)
    try:
        resp = SectionExtractResponse.model_validate(data)
    except ValueError:
        resp = SectionExtractResponse(summary=raw.strip()[:4000], grounded=False, issues="parse_failed")
    if hints and not resp.report_sections:
        resp.report_sections = list(hints)
    return resp


def _verify_unit(unit: PdfSectionUnit, extract: SectionExtractResponse) -> SectionExtractResponse:
    user = (
        f"=== Source section ===\n{_truncate(unit.text, 10_000)}\n\n"
        f"=== Draft summary ===\n{extract.summary}\n\n"
        f"=== Draft gap_text ===\n{extract.gap_text}\n\n"
        f"=== Draft limitations_text ===\n{extract.limitations_text}\n\n"
        f"=== Draft key_numbers ===\n{json.dumps(extract.key_numbers)}"
    )
    raw = complete("section_verify", _VERIFY_SYSTEM, user, temperature=0.1)
    data = _parse_json(raw)
    try:
        verified = SectionVerifyResponse.model_validate(data)
    except ValueError:
        return extract
    extract.summary = verified.summary or extract.summary
    extract.gap_text = verified.gap_text or extract.gap_text
    extract.limitations_text = verified.limitations_text or extract.limitations_text
    extract.grounded = verified.grounded
    if verified.issues:
        extract.issues = verified.issues
    return extract


def _merge_digests(
    units: list[PdfSectionUnit],
    extracts: list[SectionExtractResponse],
) -> dict[str, str]:
    parts: dict[str, list[str]] = defaultdict(list)

    for unit, ext in zip(units, extracts):
        header = f"#### {unit.title} (p.{unit.page_start})"
        if ext.key_numbers:
            nums = "\n".join(f"- {n}" for n in ext.key_numbers[:30])
            parts.setdefault("g", []).append(f"{header}\n**Key numbers:**\n{nums}")

        if ext.contains_research_gap and ext.gap_text.strip():
            parts["c"].append(f"{header}\n{ext.gap_text.strip()}")
        if ext.contains_limitations and ext.limitations_text.strip():
            parts["j"].append(f"{header}\n{ext.limitations_text.strip()}")

        summary = ext.summary.strip()
        if not summary:
            continue
        for rid in ext.report_sections:
            rid = rid.lower().strip()
            if rid in ("c", "j"):
                continue
            parts[rid].append(f"{header}\n{summary}")

    return {rid: "\n\n".join(blocks).strip() for rid, blocks in parts.items() if blocks}


def run_section_index(document: PaperDocument) -> dict[str, str]:
    units = collect_pdf_section_units(document.sections)
    if not units:
        return {}

    extracts: list[SectionExtractResponse] = []
    for unit in units:
        ext = _extract_unit(unit)
        if _needs_verification(ext, unit.text):
            ext = _verify_unit(unit, ext)
        extracts.append(ext)

    materials = _merge_digests(units, extracts)
    logger.info(
        "Section index: %s PDF units -> report keys %s",
        len(units),
        sorted(materials.keys()),
    )
    return materials


def material_for_report_section(materials: dict[str, str], report_id: str) -> str:
    return materials.get(report_id, "").strip()
