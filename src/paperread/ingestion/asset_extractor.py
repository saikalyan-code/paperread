from __future__ import annotations

import re
from pathlib import Path

from paperread.models.schemas import Asset, Section, TextBlock

_SKIP_SECTIONS = frozenset({"appendix", "supplementary", "references"})


def extract_assets(
    pdf_path: Path,
    paper_id: str,
    assets_dir: Path,
    sections: list[Section],
    blocks: list[TextBlock],
) -> list[Asset]:
    """Extract pseudocode blocks only.

    Embedded PDF images (page.get_images) are often icons/sprites or figure tiles,
    not full figures — they produce misleading report graphics, so we skip them.
    """
    excluded_pages = _excluded_pages(sections)
    assets: list[Asset] = []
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
