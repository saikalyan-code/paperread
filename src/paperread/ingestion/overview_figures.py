from __future__ import annotations

import json
import re
from pathlib import Path

from paperread.config import settings
from paperread.models.schemas import Asset, PaperDocument, Section
from paperread.storage.files import FileStorage, file_storage

_OVERVIEW_CAPTION_SYSTEM = """You classify figure captions from research papers.
Answer with a single word: yes or no.

Say yes only if the caption describes a high-level overview figure (system architecture, overall pipeline, framework diagram, model overview, teaser for the whole paper).
Say no for results plots, ablations, qualitative examples, tables, performance charts, or narrow technical subfigures."""

_CAPTION_BODY_RE = re.compile(
    r"^(Figure|Fig\.?)\s+\d+\s*[:.|–—-]?\s*(.*)",
    re.I,
)
_CAPTION_LABEL_RE = re.compile(r"^(Figure|Fig\.?)\s+\d+\s*[:.|–—-]", re.I)
_CAPTION_LABEL_DOT_RE = re.compile(r"^(Figure|Fig\.?)\s+\d+\s*\.", re.I)

_OVERVIEW_FIG2_PAGE_SPAN = 10
_FRONT_MATTER_SECTIONS = frozenset({"preamble", "abstract", "introduction", "related_work", "methods"})
_STOP_BEFORE_SECTIONS = frozenset({"experiments", "results", "datasets", "evaluation"})


def _front_matter_last_page(sections: list[Section], *, default: int = 15) -> int:
    stop_pages = [
        s.page_start for s in sections if s.canonical in _STOP_BEFORE_SECTIONS and s.page_start > 2
    ]
    if stop_pages:
        return max(1, min(stop_pages) - 1)
    fm_pages = [s.page_end for s in sections if s.canonical in _FRONT_MATTER_SECTIONS]
    if fm_pages:
        return max(fm_pages)
    return default


def _overview_figure_limit() -> int:
    n = settings.max_overview_figures
    if n <= 0:
        return 0
    return min(n, 2)


def _is_extractable_figure_caption(text: str) -> bool:
    stripped = text.strip()
    if _CAPTION_LABEL_RE.match(stripped):
        return True
    return bool(_CAPTION_LABEL_DOT_RE.match(stripped))


def caption_has_description(caption: str) -> bool:
    match = _CAPTION_BODY_RE.match(caption.strip())
    body = (match.group(2) if match else caption).strip()
    return len(body) >= 12


def llm_is_overview_caption(caption: str) -> bool:
    if not settings.overview_figure_use_llm:
        return True
    from paperread.llm.router import complete

    user = f"Caption:\n{caption.strip()}"
    try:
        answer = complete("overview_figure", _OVERVIEW_CAPTION_SYSTEM, user, temperature=0.0).strip().lower()
    except Exception:
        return False
    return answer.startswith("y")


def select_overview_figure_numbers(
    candidates: dict[int, tuple[int, str, list[float], int, int]],
    back_matter: list[bool],
    sections: list[Section],
) -> list[int]:
    front_last = _front_matter_last_page(sections)
    cap = _overview_figure_limit()
    if cap == 0:
        return []

    eligible = {
        fig_num: entry
        for fig_num, entry in candidates.items()
        if fig_num <= 2
        and not back_matter[entry[4]]
        and _is_extractable_figure_caption(entry[1])
        and entry[0] <= front_last
    }
    if not eligible:
        return []

    selected: list[int] = []

    if 1 in eligible:
        caption = eligible[1][1]
        if caption_has_description(caption) and llm_is_overview_caption(caption):
            selected.append(1)

    if cap >= 2 and 2 in eligible:
        caption = eligible[2][1]
        if not caption_has_description(caption):
            return selected[:cap]
        if llm_is_overview_caption(caption):
            p1 = eligible[1][0] if 1 in eligible else eligible[2][0]
            if eligible[2][0] <= p1 + _OVERVIEW_FIG2_PAGE_SPAN:
                selected.append(2)

    return selected[:cap]


def overview_figure_assets(document: PaperDocument) -> list[Asset]:
    return [
        a
        for a in document.assets
        if a.asset_type == "figure" and a.metadata.get("overview") is True
    ]


def overview_figures_markdown(document: PaperDocument) -> str:
    figures = overview_figure_assets(document)
    if not figures:
        return ""
    lines = ["## Overview figures", ""]
    for asset in figures:
        caption = (asset.caption or asset.filename).strip()
        url = f"/papers/{document.paper_id}/assets/{asset.filename}"
        lines.append(f"![{caption}]({url})")
        lines.append("")
        lines.append(f"*{caption}*")
        lines.append("")
    return "\n".join(lines).strip()


def ingest_report_markdown(document: PaperDocument) -> str:
    title = document.title or document.filename
    parts = [f"# {title}", ""]
    overview = overview_figures_markdown(document)
    if overview:
        parts.append(overview)
        parts.append("")
    from paperread.ingestion.section_summaries import section_summaries_markdown
    from paperread.ingestion.section_reading_notes import reading_note_markdown

    body = section_summaries_markdown(document)
    body_lines = body.splitlines()
    if body_lines and body_lines[0].startswith("# "):
        body = "\n".join(body_lines[2:]).lstrip()
    parts.append(body)
    note_md = reading_note_markdown(document.reading_note)
    if note_md:
        parts.append("")
        parts.append(note_md)
    return "\n".join(parts).strip() + "\n"


def refresh_overview_figures_for_paper(
    paper_id: str,
    storage: FileStorage | None = None,
) -> list[Asset]:
    from paperread.ingestion.asset_extractor import _extract_figures_from_captions
    from paperread.ingestion.body_range import back_matter_mask
    from paperread.models.schemas import TextBlock

    storage = storage or file_storage
    doc = storage.load_document(paper_id)
    if not doc:
        raise ValueError(f"No document for paper_id {paper_id}")

    blocks_path = storage.artifact_dir(paper_id) / "blocks.json"
    if not blocks_path.is_file():
        raise ValueError("blocks.json missing; run ingest first")

    raw = json.loads(blocks_path.read_text(encoding="utf-8"))
    blocks = [TextBlock.model_validate(b) for b in raw]
    pdf_path = storage.pdf_path(paper_id, doc.filename)
    assets_dir = storage.assets_dir(paper_id)
    back_matter = back_matter_mask(blocks, title=doc.title)

    new_figures = _extract_figures_from_captions(
        pdf_path, assets_dir, blocks, back_matter, doc.sections
    )
    for asset in new_figures:
        asset.metadata["overview"] = True

    kept = [a for a in doc.assets if a.asset_type != "figure"]
    doc.assets = kept + new_figures
    storage.save_document(doc)
    storage.save_report(paper_id, ingest_report_markdown(doc), [])
    return new_figures
