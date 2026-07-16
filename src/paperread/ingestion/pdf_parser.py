from __future__ import annotations

import re
from pathlib import Path

import fitz
import pymupdf4llm

from paperread.config import settings
from paperread.models.schemas import PaperDocument, TextBlock


def parse_pdf(pdf_path: Path, paper_id: str, filename: str) -> tuple[PaperDocument, list[TextBlock]]:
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
                bbox = block.get("bbox", [])
                blocks.append(
                    TextBlock(
                        text=text,
                        page=page_idx + 1,
                        font_size=max_size,
                        bbox=list(bbox) if bbox else [],
                    )
                )
                full_parts.append(text)

    markdown = pymupdf4llm.to_markdown(str(pdf_path), pages=list(range(page_count)))
    title = _extract_title(blocks)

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


def _extract_title(blocks: list[TextBlock]) -> str | None:
    first_page = [b for b in blocks if b.page == 1]
    if not first_page:
        return None
    candidates = sorted(first_page, key=lambda b: b.font_size, reverse=True)
    for block in candidates[:5]:
        text = block.text.strip()
        if 10 < len(text) < 300 and not re.match(r"^(abstract|keywords|arxiv)", text, re.I):
            return text
    return first_page[0].text.strip() if first_page else None
