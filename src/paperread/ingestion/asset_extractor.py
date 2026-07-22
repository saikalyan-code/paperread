from __future__ import annotations

import logging
import re
from pathlib import Path

import fitz
import pdfplumber

from paperread.config import settings
from paperread.models.schemas import Asset, Section, TextBlock

logger = logging.getLogger(__name__)

_SKIP_SECTIONS = frozenset({"appendix", "supplementary", "references"})

# Figures without a "Figure N" caption are skipped.
_FIGURE_CAPTION_RE = re.compile(
    r"^(Figure|Fig\.?)\s+(\d+)\b[:.|–—-]?\s*(.*)",
    re.I,
)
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
_MAX_TEXT_CLIP_AREA_RATIO = 0.42
# Max pages after Figure 1 when section detection is unavailable.
_OVERVIEW_FIG2_PAGE_SPAN = 10
_FRONT_MATTER_SECTIONS = frozenset({"preamble", "abstract", "introduction", "related_work", "methods"})
_STOP_BEFORE_SECTIONS = frozenset({"experiments", "results", "datasets", "evaluation"})


def _front_matter_last_page(sections: list[Section], *, default: int = 15) -> int:
    """Last page likely to contain teaser/overview figures (before experiments/results)."""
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


def _select_overview_figure_nums(
    candidates: dict[int, tuple[int, str, list[float], int]],
    excluded_pages: set[int],
    sections: list[Section],
) -> list[int]:
    """Pick up to two early overview figures (1 only, or 1+2 when both are in front matter)."""
    front_last = _front_matter_last_page(sections)

    eligible = {
        fig_num: entry
        for fig_num, entry in candidates.items()
        if fig_num <= 2
        and entry[0] not in excluded_pages
        and _is_extractable_figure_caption(entry[1])
        and entry[0] <= front_last
    }
    if not eligible:
        return []

    cap = _overview_figure_limit()
    if cap == 0:
        return []

    selected: list[int] = []
    if 1 in eligible:
        selected.append(1)
        if cap >= 2 and 2 in eligible:
            p1, p2 = eligible[1][0], eligible[2][0]
            if p2 <= p1 + _OVERVIEW_FIG2_PAGE_SPAN:
                selected.append(2)
        return selected

    return sorted(eligible)[:cap]


def _caption_quality(text: str) -> int:
    stripped = text.strip()
    if re.match(r"^(Figure|Fig\.?)\s+\d+\s*[:|–—-]", stripped, re.I):
        return 2
    if re.match(r"^(Figure|Fig\.?)\s+\d+\s*\.", stripped, re.I):
        return 1
    return 0


def _is_extractable_figure_caption(text: str) -> bool:
    return _caption_quality(text) >= 1


def _clip_text_area_ratio(clip: fitz.Rect, text_bboxes: list[fitz.Rect]) -> float:
    area = clip.width * clip.height
    if area <= 0:
        return 1.0
    covered = 0.0
    for tb in text_bboxes:
        inter = clip & tb
        if not inter.is_empty:
            covered += inter.width * inter.height
    return min(1.0, covered / area)


def _clip_has_drawing_cluster(page: fitz.Page, clip: fitz.Rect) -> bool:
    try:
        clusters = page.cluster_drawings()
    except Exception:
        return False
    for raw in clusters:
        r = raw if isinstance(raw, fitz.Rect) else fitz.Rect(raw)
        inter = r & clip
        if inter.is_empty or inter.width * inter.height < _MIN_VISUAL_AREA_PT2 * 0.35:
            continue
        return True
    return False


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
    assets.extend(_extract_figures_from_captions(pdf_path, assets_dir, blocks, excluded_pages, sections))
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


_MAX_CAPTION_CHARS = 1200
_CAPTION_LINE_GAP_PT = 22.0


def _normalize_caption(text: str) -> str:
    text = re.sub(r"-\s+(\w)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()[:_MAX_CAPTION_CHARS]


def _join_caption_lines(parts: list[str]) -> str:
    if not parts:
        return ""
    merged = parts[0]
    for piece in parts[1:]:
        if merged.endswith("-") and piece and piece[0].islower():
            merged = merged[:-1] + piece
        else:
            merged = f"{merged} {piece}"
    return _normalize_caption(merged)


def _figure_caption_from_blocks(
    blocks: list[TextBlock], anchor: TextBlock, fig_num: int
) -> tuple[str, list[float]]:
    """Merge wrapped caption lines on the same page; return text and union bbox."""
    page_blocks = sorted(
        [b for b in blocks if b.page == anchor.page and len(b.bbox) >= 4],
        key=lambda b: (b.bbox[1], b.bbox[0]),
    )
    start_i = 0
    for i, b in enumerate(page_blocks):
        if abs(b.bbox[0] - anchor.bbox[0]) < 3 and abs(b.bbox[1] - anchor.bbox[1]) < 3:
            start_i = i
            break
    else:
        return _normalize_caption(anchor.text), list(anchor.bbox)

    parts = [page_blocks[start_i].text.strip()]
    x0, x1 = anchor.bbox[0], anchor.bbox[2]
    y0, y_prev = page_blocks[start_i].bbox[1], page_blocks[start_i].bbox[3]
    y1 = y_prev
    for b in page_blocks[start_i + 1 :]:
        if b.bbox[1] - y_prev > _CAPTION_LINE_GAP_PT:
            break
        if b.bbox[2] < x0 - 36 or b.bbox[0] > x1 + 36:
            break
        other = _parse_figure_caption(b.text)
        if other is not None and other[0] != fig_num:
            break
        if re.match(r"^(Figure|Fig\.?)\s+\d+\b", b.text.strip(), re.I):
            break
        parts.append(b.text.strip())
        y_prev = b.bbox[3]
        y1 = max(y1, y_prev)
        if len(" ".join(parts)) >= _MAX_CAPTION_CHARS:
            break
    bbox = [x0, y0, x1, y1]
    return _join_caption_lines(parts), bbox


def _parse_figure_caption(text: str) -> tuple[int, str] | None:
    stripped = text.strip()
    match = _FIGURE_CAPTION_RE.match(stripped)
    if not match:
        return None
    if re.search(r"\bet\s+al\b", stripped, re.I) and _caption_quality(stripped) < 2:
        return None
    if len(stripped) > 800 and not stripped.lower().startswith(("figure ", "fig.")):
        return None
    fig_num = int(match.group(2))
    after_num = (match.group(3) or "").lstrip()
    if re.search(r"\b(?:Figure|Fig\.?)\s+\d+\b", after_num, re.I):
        return None
    if re.match(r"^[,]", after_num):
        return None
    if not re.match(r"^[:.|]", after_num):
        if re.match(
            r"^(presents|shows|illustrates|describes|depicts|summarizes|compares|"
            r"gives|lists|reports|demonstrates)\b",
            after_num,
            re.I,
        ):
            return None
    return fig_num, _normalize_caption(stripped)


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


def _band_exclude_header_text(
    band: fitz.Rect,
    caption_top: float,
    text_bboxes: list[fitz.Rect],
    *,
    min_text_width: float = 120.0,
    clear_gap: float = 36.0,
) -> fitz.Rect:
    """Raise band top below wide text lines (title, abstract) but keep in-figure labels."""
    floor = band.y0
    for tb in text_bboxes:
        if tb.y1 >= caption_top - clear_gap:
            continue
        if tb.width < min_text_width:
            continue
        if tb.x1 < band.x0 or tb.x0 > band.x1:
            continue
        floor = max(floor, tb.y1)
    y0 = floor + _CAPTION_GAP_PT
    if y0 >= band.y1 - _MIN_CLIP_HEIGHT_PT * 0.5:
        return band
    return fitz.Rect(band.x0, y0, band.x1, band.y1)


def _figure_clip_from_fitz_clusters(
    page: fitz.Page,
    band: fitz.Rect,
    caption_top: float,
    prev_caption_bottom: float | None,
) -> fitz.Rect | None:
    """Vector figure bounds from PyMuPDF drawing clusters (tight bbox)."""
    y_min = prev_caption_bottom + _CAPTION_GAP_PT if prev_caption_bottom is not None else band.y0
    y_max = caption_top - _CAPTION_GAP_PT
    rects: list[fitz.Rect] = []
    try:
        clusters = page.cluster_drawings()
    except Exception:
        return None
    for raw in clusters:
        r = raw if isinstance(raw, fitz.Rect) else fitz.Rect(raw)
        if r.y1 <= y_min or r.y0 >= y_max:
            continue
        inter = r & band
        if inter.is_empty or inter.width * inter.height < _MIN_VISUAL_AREA_PT2 * 0.35:
            continue
        if r.height < 6 and r.width > r.height * 10:
            continue
        rects.append(r)
    return _union_rects(rects)


def _figure_clip_column_strip(
    page_rect: fitz.Rect,
    caption_bbox: list[float],
    prev_caption_bottom: float | None,
) -> fitz.Rect | None:
    """Last resort: caption-column strip above caption, not full page width."""
    if len(caption_bbox) < 4:
        return None
    x0 = max(page_rect.x0 + _PAGE_MARGIN_PT, caption_bbox[0] - 12)
    x1 = min(page_rect.x1 - _PAGE_MARGIN_PT, caption_bbox[2] + 12)
    y1 = caption_bbox[1] - _CAPTION_GAP_PT
    y0 = y1 - page_rect.height * _MAX_CLIP_HEIGHT_RATIO * 0.55
    if prev_caption_bottom is not None:
        y0 = max(y0, prev_caption_bottom + _CAPTION_GAP_PT)
    if y1 - y0 < _MIN_CLIP_HEIGHT_PT * 0.5:
        y0 = y1 - _MIN_CLIP_HEIGHT_PT
    y0 = max(y0, page_rect.y0 + _PAGE_MARGIN_PT)
    clip = fitz.Rect(x0, y0, x1, y1)
    return None if clip.is_empty else clip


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


def _pad_clip_to_caption(
    clip: fitz.Rect,
    band: fitz.Rect,
    caption_top: float,
) -> fitz.Rect | None:
    clip = fitz.Rect(
        clip.x0 - _FIGURE_PAD_PT,
        clip.y0 - _FIGURE_PAD_PT,
        clip.x1 + _FIGURE_PAD_PT,
        clip.y1 + _FIGURE_PAD_PT,
    )
    clip &= band
    clip.y1 = min(clip.y1, caption_top - _CAPTION_GAP_PT)
    if clip.is_empty or clip.height < _MIN_CLIP_HEIGHT_PT * 0.5:
        return None
    return clip


def _figure_clip_from_plumber(
    plumber_page,
    band: fitz.Rect,
    text_bboxes: list[fitz.Rect],
) -> fitz.Rect | None:
    visuals = _visual_rects_in_band(plumber_page, band, text_bboxes)
    union = _union_rects(visuals)
    if union is None or union.height < _MIN_CLIP_HEIGHT_PT * 0.5:
        return None
    return union


def _resolve_figure_clip(
    page: fitz.Page,
    plumber_page,
    page_rect: fitz.Rect,
    caption_bbox: list[float],
    prev_caption_bottom: float | None,
    text_bboxes: list[fitz.Rect],
) -> fitz.Rect | None:
    band = _caption_figure_band(page_rect, caption_bbox, prev_caption_bottom)
    if band is None:
        return None
    caption_top = caption_bbox[1]
    band = _band_exclude_header_text(band, caption_top, text_bboxes)

    clip = _figure_clip_from_fitz_clusters(page, band, caption_top, prev_caption_bottom)
    if clip is None:
        clip = _figure_clip_from_plumber(plumber_page, band, text_bboxes)
    if clip is None:
        strip = _figure_clip_column_strip(page_rect, caption_bbox, prev_caption_bottom)
        if strip is not None and _clip_text_area_ratio(strip, text_bboxes) < 0.32:
            clip = strip
    if clip is None:
        return None

    clip = _pad_clip_to_caption(clip, band, caption_top)
    if clip is None:
        return None
    page_area = page_rect.width * page_rect.height
    if page_area > 0 and (clip.width * clip.height) / page_area < _MIN_CLIP_AREA_RATIO * 0.5:
        return None
    return clip


def _extract_figures_heuristic(
    pdf_path: Path,
    assets_dir: Path,
    blocks: list[TextBlock],
    captions_by_page: dict[int, list[tuple[int, str, list[float]]]],
) -> list[Asset]:
    assets: list[Asset] = []
    fig_limit = _overview_figure_limit()
    if fig_limit == 0:
        return assets
    doc = fitz.open(pdf_path)
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page_num in sorted(captions_by_page):
                if len(assets) >= fig_limit:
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
                    if len(assets) >= fig_limit:
                        break
                    clip = _resolve_figure_clip(
                        page, plumber_page, page_rect, bbox, prev_bottom, text_bboxes
                    )
                    prev_bottom = bbox[3]
                    if clip is None:
                        continue
                    if _clip_text_area_ratio(clip, text_bboxes) > _MAX_TEXT_CLIP_AREA_RATIO:
                        if not _clip_has_drawing_cluster(page, clip):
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


_PYMUPDF4LLM_MIN_FIGURE_BYTES = 12_000


def _pymupdf4llm_figure_assets_ok(assets_dir: Path, assets: list[Asset]) -> bool:
    """Reject pymupdf4llm output when early figures are icon-sized."""
    if not assets:
        return False
    for asset in assets[: min(3, len(assets))]:
        path = assets_dir / asset.filename
        if not path.is_file() or path.stat().st_size < _PYMUPDF4LLM_MIN_FIGURE_BYTES:
            return False
    return True


def _extract_figures_from_captions(
    pdf_path: Path,
    assets_dir: Path,
    blocks: list[TextBlock],
    excluded_pages: set[int],
    sections: list[Section],
) -> list[Asset]:
    candidates: dict[int, tuple[int, str, list[float], int]] = {}

    for block in blocks:
        if block.page in excluded_pages or len(block.bbox) < 4:
            continue
        parsed = _parse_figure_caption(block.text)
        if not parsed:
            continue
        fig_num, _ = parsed
        caption, caption_bbox = _figure_caption_from_blocks(blocks, block, fig_num)
        quality = _caption_quality(caption)
        prev = candidates.get(fig_num)
        if prev is None or quality > prev[3] or (quality == prev[3] and block.page < prev[0]):
            candidates[fig_num] = (block.page, caption, caption_bbox, quality)

    captions_by_page: dict[int, list[tuple[int, str, list[float]]]] = {}
    overview_nums = _select_overview_figure_nums(candidates, excluded_pages, sections)
    if not overview_nums:
        return []

    for fig_num in overview_nums:
        page_num, caption, bbox, _quality = candidates[fig_num]
        captions_by_page.setdefault(page_num, []).append((fig_num, caption, bbox))

    if not captions_by_page:
        return []

    fig_limit = len(overview_nums)
    backend = settings.figure_bbox_backend.lower()
    if backend == "pymupdf4llm":
        try:
            from paperread.ingestion.pymupdf4llm_figures import extract_figures_pymupdf4llm

            assets = extract_figures_pymupdf4llm(
                pdf_path,
                assets_dir,
                captions_by_page,
                excluded_pages,
                max_figures=fig_limit,
            )
            if assets and _pymupdf4llm_figure_assets_ok(assets_dir, assets):
                return assets
            if assets:
                logger.warning(
                    "pymupdf4llm figures look too small or sparse; using heuristic"
                )
        except Exception as exc:
            logger.warning("pymupdf4llm figure extraction failed (%s); using heuristic", exc)

    return _extract_figures_heuristic(pdf_path, assets_dir, blocks, captions_by_page)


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
