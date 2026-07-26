from __future__ import annotations

import re
from pathlib import Path

import fitz
import pymupdf4llm

from paperread.config import settings
from paperread.ingestion.docling_errors import DoclingError
from paperread.models.schemas import PaperDocument, TextBlock


def parse_pdf(pdf_path: Path, paper_id: str, filename: str) -> tuple[PaperDocument, list[TextBlock]]:
    backend = settings.pdf_parser_backend.lower()
    if backend == "docling":
        from paperread.ingestion.docling_parser import parse_pdf_docling

        try:
            return parse_pdf_docling(pdf_path, paper_id, filename)
        except DoclingError:
            if not settings.docling_fallback_pymupdf:
                raise
    return _parse_pdf_pymupdf(pdf_path, paper_id, filename)


def _parse_pdf_pymupdf(pdf_path: Path, paper_id: str, filename: str) -> tuple[PaperDocument, list[TextBlock]]:
    doc = fitz.open(pdf_path)
    page_count = min(len(doc), settings.max_pdf_pages)

    blocks: list[TextBlock] = []
    full_parts: list[str] = []

    for page_idx in range(page_count):
        page = doc[page_idx]
        page_dict = page.get_text("dict")
        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                text = "".join(s.get("text", "") for s in spans).strip()
                if not text:
                    continue
                max_size = max(s.get("size", 0) for s in spans)
                line_bbox = line.get("bbox") or block.get("bbox", [])
                bbox = list(line_bbox) if line_bbox else []
                blocks.append(
                    TextBlock(
                        text=text,
                        page=page_idx + 1,
                        font_size=max_size,
                        bbox=bbox,
                    )
                )
                full_parts.append(text)

    markdown = pymupdf4llm.to_markdown(str(pdf_path), pages=list(range(page_count)))
    meta_title = _clean_metadata_title(doc.metadata.get("title") if doc.metadata else None)
    extracted_title = _extract_title(blocks)
    title = _pick_best_title(extracted_title, meta_title)

    document = PaperDocument(
        paper_id=paper_id,
        filename=filename,
        title=title,
        page_count=page_count,
        full_text="\n".join(full_parts),
        markdown=markdown,
    )
    doc.close()
    return document, blocks


def _clean_metadata_title(raw: str | None) -> str | None:
    if not raw:
        return None
    title = re.sub(r"\s+", " ", raw.strip())
    if len(title) < 10:
        return None
    lowered = title.lower()
    if lowered.startswith(("microsoft word", "untitled", "http://", "https://")):
        return None
    return title


def _pick_best_title(extracted: str | None, meta: str | None) -> str | None:
    """Prefer the fullest trustworthy title (metadata often has full multi-line titles)."""
    if extracted and meta:
        ex, me = extracted.strip(), meta.strip()
        if me.lower().startswith(ex.lower()) and len(me) > len(ex):
            return me
        if len(me) > len(ex) and ex.lower() in me.lower():
            return me
        if len(ex) > len(me):
            return ex
    return extracted or meta


def _title_region_max_font(first_page: list[TextBlock]) -> float:
    """Max font among top-of-page lines only — avoids headers/footers on page 1."""
    ordered = sorted(first_page, key=lambda b: (b.bbox[1] if len(b.bbox) >= 2 else 0.0, b.bbox[0] if b.bbox else 0.0))
    top = ordered[: min(24, len(ordered))]
    return max(b.font_size for b in top)


def _extract_title(blocks: list[TextBlock]) -> str | None:
    first_page = [b for b in blocks if b.page == 1 and b.text.strip()]
    if not first_page:
        return None

    skip_re = re.compile(
        r"^(abstract|keywords|arxiv|introduction|references|doi\b|http|www\.|©|copyright)",
        re.I,
    )

    def reading_order(b: TextBlock) -> tuple[float, float]:
        y = b.bbox[1] if len(b.bbox) >= 2 else 0.0
        x = b.bbox[0] if b.bbox else 0.0
        return (y, x)

    ordered = sorted(first_page, key=reading_order)
    max_font = _title_region_max_font(first_page)

    title_parts: list[str] = []
    started = False
    prev_bottom: float | None = None

    for block in ordered:
        text = block.text.strip()
        if not text:
            continue
        if skip_re.match(text):
            if started:
                break
            continue

        if not started:
            if block.font_size >= max_font * 0.85 and len(text) >= 3:
                started = True
                title_parts.append(text)
                prev_bottom = block.bbox[3] if len(block.bbox) >= 4 else None
            continue

        if block.font_size < max_font * 0.75:
            break
        if prev_bottom is not None and len(block.bbox) >= 4:
            gap = block.bbox[1] - prev_bottom
            line_height = max(block.bbox[3] - block.bbox[1], 8.0)
            if gap > line_height * 2.5:
                break
        title_parts.append(text)
        prev_bottom = block.bbox[3] if len(block.bbox) >= 4 else prev_bottom
        if sum(len(part) for part in title_parts) > 600:
            break

    title = re.sub(r"\s+", " ", " ".join(title_parts)).strip()
    if len(title) >= 10:
        return title

    # Fallback: largest single line on page 1
    for block in sorted(first_page, key=lambda b: b.font_size, reverse=True):
        text = block.text.strip()
        if 10 <= len(text) <= 600 and not skip_re.match(text):
            return text
    return first_page[0].text.strip() if first_page else None
