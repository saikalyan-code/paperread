"""Caption-guided figure PNGs via pymupdf4llm layout picture detection."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pymupdf4llm
from PIL import Image

from paperread.models.schemas import Asset

_IMAGE_NAME_RE = re.compile(r"-(\d{4})-(\d{2})\.(png|jpg|jpeg)$", re.I)
_MIN_IMAGE_BYTES = 8_000
_MIN_IMAGE_SIDE = 120


def _image_layout_index(path: Path) -> int:
    m = _IMAGE_NAME_RE.search(path.name)
    return int(m.group(2)) if m else 0


def _substantial_images(paths: list[Path]) -> list[tuple[int, Path]]:
    """Keep non-tiny layout pictures; sort by pixel area descending."""
    scored: list[tuple[int, Path]] = []
    for path in paths:
        try:
            if path.stat().st_size < _MIN_IMAGE_BYTES:
                continue
            with Image.open(path) as im:
                w, h = im.size
            if w < _MIN_IMAGE_SIDE or h < _MIN_IMAGE_SIDE:
                continue
            scored.append((w * h, path))
        except OSError:
            continue
    scored.sort(key=lambda x: (-x[0], _image_layout_index(x[1])))
    return scored


def _pick_images_for_captions(
    page_captions: list[tuple[int, str, list[float]]],
    raw_images: list[Path],
) -> list[Path | None]:
    """Map each caption to one image (largest when a single caption on page)."""
    substantial = _substantial_images(raw_images)
    if not substantial:
        return [None] * len(page_captions)

    if len(page_captions) == 1:
        return [substantial[0][1]]

    # Multiple figures on one page: largest N by area, then layout index for tie-break.
    pool = [p for _, p in substantial]
    if len(pool) >= len(page_captions):
        pool = pool[: len(page_captions)]
        pool.sort(key=_image_layout_index)
        return pool

    out: list[Path | None] = []
    for i in range(len(page_captions)):
        out.append(pool[i] if i < len(pool) else None)
    return out


def extract_figures_pymupdf4llm(
    pdf_path: Path,
    assets_dir: Path,
    captions_by_page: dict[int, list[tuple[int, str, list[float]]]],
    excluded_pages: set[int],
    *,
    max_figures: int,
) -> list[Asset]:
    """Write layout pictures with pymupdf4llm, map to Figure N by page + caption order."""
    page_nums = [p for p in sorted(captions_by_page) if p not in excluded_pages]
    if not page_nums:
        return []

    staging = assets_dir / "_p4llm_staging"
    staging.mkdir(parents=True, exist_ok=True)
    for old in staging.iterdir():
        if old.is_file():
            old.unlink()

    pymupdf4llm.to_markdown(
        str(pdf_path),
        pages=[p - 1 for p in page_nums],
        write_images=True,
        image_path=str(staging),
        filename=pdf_path.stem,
        image_format="png",
    )

    by_page: dict[int, list[Path]] = {}
    for path in staging.iterdir():
        if not path.is_file():
            continue
        m = _IMAGE_NAME_RE.search(path.name)
        if not m:
            continue
        page_num = int(m.group(1))
        by_page.setdefault(page_num, []).append(path)

    for paths in by_page.values():
        paths.sort(
            key=lambda p: int(m.group(2))
            if (m := _IMAGE_NAME_RE.search(p.name))
            else 0
        )

    assets: list[Asset] = []
    for page_num in page_nums:
        if len(assets) >= max_figures:
            break
        page_captions = sorted(captions_by_page[page_num], key=lambda c: c[2][1])
        images = by_page.get(page_num, [])
        picked = _pick_images_for_captions(page_captions, images)
        for (fig_num, caption, _bbox), src in zip(page_captions, picked, strict=False):
            if len(assets) >= max_figures:
                break
            if src is None:
                continue
            filename = f"fig_{fig_num}.png"
            dest = assets_dir / filename
            shutil.copy2(src, dest)
            assets.append(
                Asset(
                    id=f"fig_{fig_num}",
                    asset_type="figure",
                    filename=filename,
                    page=page_num,
                    caption=caption,
                )
            )

    for path in staging.iterdir():
        if path.is_file():
            path.unlink()
    try:
        staging.rmdir()
    except OSError:
        pass

    return assets
