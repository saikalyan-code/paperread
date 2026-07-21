from __future__ import annotations

import re
from pathlib import Path

import fitz
import pdfplumber

from paperread.models.schemas import Asset, Section, TextBlock

_SKIP_SECTIONS = frozenset({"appendix", "supplementary", "references"})

# Figures without a "Figure N" caption are skipped.
_FIGURE_CAPTION_RE = re.compile(
    r"^(Figure|Fig\.?)\s+(\d+)\b[:.]?\s*(.*)",
    re.I,
)
_MAX_FIGURES = 12
_PAGE_MARGIN_PT = 36.0
_CAPTION_GAP_PT = 8.0
_FIGURE_PAD_PT = 6.0
_MIN_CLIP_HEIGHT_PT = 80.0
_MAX_CLIP_HEIGHT_RATIO = 0.6
_MIN_CLIP_AREA_RATIO = 0.08
_MIN_VISUAL_AREA_PT2 = 900.0
_MIN_RENDER_PX = 120
_RENDER_MATRIX = fitz.Matrix(2, 2)
_TEXT_OVERLAP_RATIO = 0.45


def extract_assets(
    pdf_path: Path,
    paper_id: str,
    assets_dir: Path,
    sections: list[Section],
    blocks: list[TextBlock],
) -> list[Asset]:
    """Extract caption-guided figure PNGs and pseudocode blocks."""
    excluded_pages = _excluded_pages(sections)
    assets: list[Asset] = []
    assets.extend(_extract_figures_from_captions(pdf_path, assets_dir, blocks, excluded_pages))
    assets.extend(_extract_pseudocode(blocks, assets_dir, excluded_pages))
    _assign_section_hints(assets, sections)
    return assets


def _excluded_pages(sections: list[Section]) -> set[int]:
    pages: set[int] = set()
    for section in sections:
        if section.canonical in _SKIP_SECTIONS:
            for page in range(section.page_start, section.page_end + 1):
                pages.add(page)
    return pages


def _parse_figure_caption(text: str) -> tuple[int, str] | None:
    stripped = text.strip()
    match = _FIGURE_CAPTION_RE.match(stripped)
    if not match:
        return None
    if re.search(r"\bet\s+al\b", stripped, re.I):
        return None
    if len(stripped) > 280 and not stripped.lower().startswith(("figure ", "fig.")):
        return None
    fig_num = int(match.group(2))
    caption = stripped[:280]
    return fig_num, caption


def _caption_figure_band(
    page_rect: fitz.Rect,
    caption_bbox: list[float],
    prev_caption_bottom: float | None,
) -> fitz.Rect | None:
    """Vertical search band above a figure caption (full column width)."""
    if len(caption_bbox) < 4:
        return None
    x0 = max(page_rect.x0 + _PAGE_MARGIN_PT, caption_bbox[0] - 20)
    x1 = min(page_rect.x1 - _PAGE_MARGIN_PT, caption_bbox[2] + 20)
    y_bottom = caption_bbox[1] - _CAPTION_GAP_PT
    y_top = prev_caption_bottom + _CAPTION_GAP_PT if prev_caption_bottom is not None else page_rect.y0 + _PAGE_MARGIN_PT
    if y_bottom - y_top < _MIN_CLIP_HEIGHT_PT:
        y_top = y_bottom - _MIN_CLIP_HEIGHT_PT
    max_height = page_rect.height * _MAX_CLIP_HEIGHT_RATIO
    if y_bottom - y_top > max_height:
        y_top = y_bottom - max_height
    if y_top < page_rect.y0:
        y_top = page_rect.y0
    band = fitz.Rect(x0, y_top, x1, y_bottom)
    if band.is_empty or band.height < _MIN_CLIP_HEIGHT_PT * 0.5:
        return None
    return band


def _figure_clip_rect(
    page_rect: fitz.Rect,
    caption_bbox: list[float],
    prev_caption_bottom: float | None,
) -> fitz.Rect | None:
    """Fallback clip: entire band above the caption (may include body text)."""
    band = _caption_figure_band(page_rect, caption_bbox, prev_caption_bottom)
    if band is None:
        return None
    page_area = page_rect.width * page_rect.height
    if page_area > 0 and (band.width * band.height) / page_area < _MIN_CLIP_AREA_RATIO:
        return None
    return band


def _plumber_obj_rect(obj: dict) -> fitz.Rect | None:
    try:
        x0, top, x1, bottom = float(obj["x0"]), float(obj["top"]), float(obj["x1"]), float(obj["bottom"])
    except (KeyError, TypeError, ValueError):
        return None
    if x1 <= x0:
        x1 = x0 + 1.0
    if bottom <= top:
        bottom = top + 1.0
    return fitz.Rect(x0, top, x1, bottom)


def _mostly_overlaps_text(rect: fitz.Rect, text_bboxes: list[fitz.Rect]) -> bool:
    area = rect.width * rect.height
    if area <= 0:
        return True
    for tb in text_bboxes:
        inter = rect & tb
        if inter.is_empty:
            continue
        if (inter.width * inter.height) / area >= _TEXT_OVERLAP_RATIO:
            return True
    return False


def _union_rects(rects: list[fitz.Rect]) -> fitz.Rect | None:
    if not rects:
        return None
    x0 = min(r.x0 for r in rects)
    y0 = min(r.y0 for r in rects)
    x1 = max(r.x1 for r in rects)
    y1 = max(r.y1 for r in rects)
    united = fitz.Rect(x0, y0, x1, y1)
    return None if united.is_empty else united


def _visual_rects_in_band(plumber_page, band: fitz.Rect, text_bboxes: list[fitz.Rect]) -> list[fitz.Rect]:
    """Non-text drawing/image bboxes from pdfplumber within *band*."""
    cropped = plumber_page.within_bbox((band.x0, band.y0, band.x1, band.y1))
    rects: list[fitz.Rect] = []
    for obj in cropped.images:
        r = _plumber_obj_rect(obj)
        if r is None or r.width * r.height < _MIN_VISUAL_AREA_PT2:
            continue
        if _mostly_overlaps_text(r, text_bboxes):
            continue
        rects.append(r)
    for attr in ("rects", "curves"):
        for obj in getattr(cropped, attr, None) or []:
            r = _plumber_obj_rect(obj)
            if r is None or r.width * r.height < 64.0:
                continue
            if _mostly_overlaps_text(r, text_bboxes):
                continue
            rects.append(r)
    for obj in cropped.lines or []:
        r = _plumber_obj_rect(obj)
        if r is None:
            continue
        if r.height < 2.0:
            r = fitz.Rect(r.x0, r.y0, r.x1, r.y0 + 2.0)
        if r.width * r.height < 36.0:
            continue
        if _mostly_overlaps_text(r, text_bboxes):
            continue
        rects.append(r)
    return rects


def _figure_clip_from_plumber(
    plumber_page,
    page_rect: fitz.Rect,
    caption_bbox: list[float],
    prev_caption_bottom: float | None,
    text_bboxes: list[fitz.Rect],
) -> fitz.Rect | None:
    band = _caption_figure_band(page_rect, caption_bbox, prev_caption_bottom)
    if band is None:
        return None
    visuals = _visual_rects_in_band(plumber_page, band, text_bboxes)
    union = _union_rects(visuals)
    if union is None or union.height < _MIN_CLIP_HEIGHT_PT * 0.5:
        return None
    clip = fitz.Rect(
        union.x0 - _FIGURE_PAD_PT,
        union.y0 - _FIGURE_PAD_PT,
        union.x1 + _FIGURE_PAD_PT,
        union.y1 + _FIGURE_PAD_PT,
    )
    clip &= band
    clip.y1 = min(clip.y1, caption_bbox[1] - _CAPTION_GAP_PT)
    if clip.is_empty or clip.height < _MIN_CLIP_HEIGHT_PT * 0.5:
        return None
    page_area = page_rect.width * page_rect.height
    if page_area > 0 and (clip.width * clip.height) / page_area < _MIN_CLIP_AREA_RATIO:
        return None
    return clip


def _pixmap_mostly_uniform(pix: fitz.Pixmap, *, sample_step: int = 8, threshold: float = 0.95) -> bool:
    if pix.width < 1 or pix.height < 1:
        return True
    n = pix.n
    if n < 3:
        return False
    samples: list[tuple[int, int, int]] = []
    for y in range(0, pix.height, sample_step):
        for x in range(0, pix.width, sample_step):
            pixel = pix.pixel(x, y)
            if isinstance(pixel, int):
                continue
            if len(pixel) >= 3:
                samples.append((pixel[0], pixel[1], pixel[2]))
    if len(samples) < 10:
        return False
    r0, g0, b0 = samples[0]
    tol = 18
    similar = sum(1 for r, g, b in samples if abs(r - r0) <= tol and abs(g - g0) <= tol and abs(b - b0) <= tol)
    return similar / len(samples) >= threshold


def _extract_figures_from_captions(
    pdf_path: Path,
    assets_dir: Path,
    blocks: list[TextBlock],
    excluded_pages: set[int],
) -> list[Asset]:
    captions_by_page: dict[int, list[tuple[int, str, list[float]]]] = {}
    seen_numbers: set[int] = set()

    for block in blocks:
        if block.page in excluded_pages or len(block.bbox) < 4:
            continue
        parsed = _parse_figure_caption(block.text)
        if not parsed:
            continue
        fig_num, caption = parsed
        if fig_num in seen_numbers:
            continue
        seen_numbers.add(fig_num)
        captions_by_page.setdefault(block.page, []).append((fig_num, caption, block.bbox))

    if not captions_by_page:
        return []

    assets: list[Asset] = []
    doc = fitz.open(pdf_path)
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page_num in sorted(captions_by_page):
                if len(assets) >= _MAX_FIGURES:
                    break
                page = doc[page_num - 1]
                page_rect = page.rect
                plumber_page = pdf.pages[page_num - 1]
                text_bboxes = [
                    fitz.Rect(block.bbox)
                    for block in blocks
                    if block.page == page_num and len(block.bbox) >= 4
                ]
                page_captions = sorted(captions_by_page[page_num], key=lambda c: c[2][1])
                prev_bottom: float | None = None
                for fig_num, caption, bbox in page_captions:
                    if len(assets) >= _MAX_FIGURES:
                        break
                    clip = _figure_clip_from_plumber(
                        plumber_page, page_rect, bbox, prev_bottom, text_bboxes
                    )
                    if clip is None:
                        clip = _figure_clip_rect(page_rect, bbox, prev_bottom)
                    prev_bottom = bbox[3]
                    if clip is None:
                        continue
                    try:
                        pix = page.get_pixmap(matrix=_RENDER_MATRIX, clip=clip, alpha=False)
                    except Exception:
                        continue
                    if pix.width < _MIN_RENDER_PX or pix.height < _MIN_RENDER_PX:
                        continue
                    if _pixmap_mostly_uniform(pix):
                        continue
                    filename = f"fig_{fig_num}.png"
                    pix.save(str(assets_dir / filename))
                    assets.append(
                        Asset(
                            id=f"fig_{fig_num}",
                            asset_type="figure",
                            filename=filename,
                            page=page_num,
                            caption=caption,
                        )
                    )
    finally:
        doc.close()
    return assets


def _extract_pseudocode(
    blocks: list[TextBlock],
    assets_dir: Path,
    excluded_pages: set[int],
) -> list[Asset]:
    assets: list[Asset] = []
    algo_pattern = re.compile(r"algorithm\s+\d+", re.I)
    buffer: list[str] = []
    start_page = 0
    algo_idx = 1

    def flush() -> None:
        nonlocal algo_idx, buffer, start_page
        if start_page in excluded_pages:
            buffer = []
            return
        if len(buffer) >= 3:
            filename = f"pseudo_{algo_idx}.txt"
            (assets_dir / filename).write_text("\n".join(buffer), encoding="utf-8")
            assets.append(
                Asset(
                    id=f"pseudo_{algo_idx}",
                    asset_type="pseudocode",
                    filename=filename,
                    page=start_page,
                    caption=buffer[0][:120] if buffer else None,
                )
            )
            algo_idx += 1
        buffer = []

    for block in blocks:
        if block.page in excluded_pages:
            flush()
            buffer = []
            continue
        if algo_pattern.search(block.text):
            flush()
            start_page = block.page
            buffer = [block.text]
        elif buffer and (block.text.startswith(" ") or block.text.startswith("\t") or len(block.text) < 100):
            buffer.append(block.text)
        elif buffer:
            flush()
    flush()
    return assets


def _assign_section_hints(assets: list[Asset], sections: list[Section]) -> None:
    for asset in assets:
        for section in sections:
            if section.canonical in _SKIP_SECTIONS:
                continue
            if section.page_start <= asset.page <= section.page_end:
                asset.section_hint = section.canonical or section.title
                break
