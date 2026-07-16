from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import fitz
import pdfplumber

from paperread.models.schemas import Asset, Section, TextBlock


def extract_assets(
    pdf_path: Path,
    paper_id: str,
    assets_dir: Path,
    sections: list[Section],
    blocks: list[TextBlock],
) -> list[Asset]:
    assets: list[Asset] = []
    assets.extend(_extract_figures(pdf_path, assets_dir))
    assets.extend(_extract_tables(pdf_path, assets_dir))
    assets.extend(_extract_pseudocode(blocks, assets_dir))
    _assign_section_hints(assets, sections)
    return assets


def _extract_figures(pdf_path: Path, assets_dir: Path) -> list[Asset]:
    assets: list[Asset] = []
    doc = fitz.open(pdf_path)
    fig_idx = 1
    for page_idx in range(len(doc)):
        page = doc[page_idx]
        for img_index, img in enumerate(page.get_images(full=True)):
            xref = img[0]
            try:
                pix = fitz.Pixmap(doc, xref)
                if pix.n >= 5:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                if pix.width < 80 or pix.height < 80:
                    continue
                filename = f"fig_{fig_idx}.png"
                pix.save(str(assets_dir / filename))
                assets.append(
                    Asset(
                        id=f"fig_{fig_idx}",
                        asset_type="figure",
                        filename=filename,
                        page=page_idx + 1,
                    )
                )
                fig_idx += 1
            except Exception:
                continue
    doc.close()
    return assets


def _extract_tables(pdf_path: Path, assets_dir: Path) -> list[Asset]:
    assets: list[Asset] = []
    with pdfplumber.open(pdf_path) as pdf:
        table_idx = 1
        for page_idx, page in enumerate(pdf.pages):
            tables = page.extract_tables() or []
            for table in tables:
                if not table or len(table) < 2:
                    continue
                filename = f"table_{table_idx}.csv"
                csv_path = assets_dir / filename
                with csv_path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerows(table)
                assets.append(
                    Asset(
                        id=f"table_{table_idx}",
                        asset_type="table",
                        filename=filename,
                        page=page_idx + 1,
                        metadata={"rows": len(table), "cols": len(table[0]) if table else 0},
                    )
                )
                table_idx += 1
    return assets


def _extract_pseudocode(blocks: list[TextBlock], assets_dir: Path) -> list[Asset]:
    assets: list[Asset] = []
    algo_pattern = re.compile(r"algorithm\s+\d+", re.I)
    buffer: list[str] = []
    start_page = 0
    algo_idx = 1

    def flush() -> None:
        nonlocal algo_idx, buffer, start_page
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
            if section.page_start <= asset.page <= section.page_end:
                asset.section_hint = section.canonical or section.title
                break


def read_table_preview(assets_dir: Path, filename: str, max_rows: int = 5) -> str:
    path = assets_dir / filename
    if not path.exists():
        return ""
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()[:max_rows]
    return "\n".join(lines)
