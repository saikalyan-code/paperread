from __future__ import annotations

from dataclasses import dataclass

from paperread.models.schemas import TextBlock

_LINE_GAP_PT = 14.0
_MIN_PARA_LEN = 40


@dataclass
class Paragraph:
    para_id: str
    page: int
    text: str
    source_title: str | None = None


def _merge_line(prev: str, line: str) -> str:
    if prev.endswith("-") and line and line[0].islower():
        return prev[:-1] + line
    return f"{prev} {line}" if prev else line


def segment_paragraphs(blocks: list[TextBlock]) -> list[Paragraph]:
    """Merge line-level blocks into paragraphs."""
    by_page: dict[int, list[TextBlock]] = {}
    for b in blocks:
        if len(b.bbox) >= 4 and b.text.strip():
            by_page.setdefault(b.page, []).append(b)

    paragraphs: list[Paragraph] = []
    for page in sorted(by_page):
        lines = sorted(by_page[page], key=lambda x: (x.bbox[1], x.bbox[0]))
        buf = ""
        y_prev: float | None = None
        idx = 0
        for block in lines:
            text = block.text.strip()
            if not text:
                continue
            y0 = block.bbox[1]
            if buf and y_prev is not None and y0 - y_prev > _LINE_GAP_PT and len(buf) >= _MIN_PARA_LEN:
                paragraphs.append(Paragraph(para_id=f"p_{page}_{idx}", page=page, text=buf.strip()))
                idx += 1
                buf = text
            else:
                buf = _merge_line(buf, text) if buf else text
            y_prev = block.bbox[3] if len(block.bbox) >= 4 else y0
        if buf.strip() and len(buf.strip()) >= 20:
            paragraphs.append(Paragraph(para_id=f"p_{page}_{idx}", page=page, text=buf.strip()))
    return paragraphs


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 3)


def batch_paragraphs(paragraphs: list[Paragraph], max_tokens: int) -> list[list[Paragraph]]:
    batches: list[list[Paragraph]] = []
    current: list[Paragraph] = []
    size = 0
    for para in paragraphs:
        t = _estimate_tokens(para.text) + 20
        if current and size + t > max_tokens:
            batches.append(current)
            current = [para]
            size = t
        else:
            current.append(para)
            size += t
    if current:
        batches.append(current)
    return batches
