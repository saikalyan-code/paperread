from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import fitz

from paperread.config import settings
from paperread.ingestion.grobid_client import GrobidError, process_fulltext_document
from paperread.models.schemas import PaperDocument, TextBlock

TEI_NS = "http://www.tei-c.org/ns/1.0"
_HEADING_FONT = 16.0
_BODY_FONT = 11.0


def parse_pdf_grobid(pdf_path: Path, paper_id: str, filename: str) -> tuple[PaperDocument, list[TextBlock]]:
    tei_xml = process_fulltext_document(pdf_path)
    root = ET.fromstring(tei_xml)
    blocks = _tei_to_blocks(root)
    if not blocks:
        raise GrobidError("GROBID TEI contained no text blocks")

    full_text = "\n".join(b.text for b in blocks)
    title = _extract_title(root) or _title_from_blocks(blocks)
    markdown = _tei_to_markdown(root, title)
    page_count = _page_count(pdf_path, blocks)

    document = PaperDocument(
        paper_id=paper_id,
        filename=filename,
        title=title,
        page_count=page_count,
        full_text=full_text,
        markdown=markdown,
        metadata={"parser": "grobid"},
    )
    return document, blocks


def _tag(elem: ET.Element) -> str:
    tag = elem.tag
    return tag.split("}", 1)[1] if tag.startswith("{") else tag


def _page_from_coords(coords: str | None) -> int:
    if not coords:
        return 1
    first = coords.split(";")[0].strip()
    parts = first.split(",")
    if not parts:
        return 1
    try:
        page = int(parts[0])
        return max(1, page + 1) if page == 0 else max(1, page)
    except ValueError:
        return 1


def _element_text(elem: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(elem.itertext())).strip()


def _tei_to_blocks(root: ET.Element) -> list[TextBlock]:
    blocks: list[TextBlock] = []

    def walk(elem: ET.Element, *, in_back: bool = False) -> None:
        name = _tag(elem)
        if name == "back":
            in_back = True
        if name == "head":
            text = _element_text(elem)
            if text:
                blocks.append(
                    TextBlock(
                        text=text,
                        page=_page_from_coords(elem.attrib.get("coords")),
                        font_size=_HEADING_FONT,
                    )
                )
        elif name == "p" and not in_back:
            text = _element_text(elem)
            if text:
                blocks.append(
                    TextBlock(
                        text=text,
                        page=_page_from_coords(elem.attrib.get("coords")),
                        font_size=_BODY_FONT,
                    )
                )
        elif name == "div" and in_back and elem.attrib.get("type") == "references":
            for child in elem.iter():
                if _tag(child) != "p":
                    continue
                text = _element_text(child)
                if text:
                    blocks.append(
                        TextBlock(
                            text=text,
                            page=_page_from_coords(child.attrib.get("coords")),
                            font_size=_BODY_FONT,
                        )
                    )
            return
        for child in elem:
            walk(child, in_back=in_back)

    body = root.find(f".//{{{TEI_NS}}}body")
    if body is not None:
        walk(body)
    back = root.find(f".//{{{TEI_NS}}}back")
    if back is not None:
        walk(back, in_back=True)

    if not blocks:
        for elem in root.iter():
            if _tag(elem) == "p":
                text = _element_text(elem)
                if text:
                    blocks.append(TextBlock(text=text, page=1, font_size=_BODY_FONT))
    return blocks


def _extract_title(root: ET.Element) -> str | None:
    for path in (
        f".//{{{TEI_NS}}}titleStmt/{{{TEI_NS}}}title",
        f".//{{{TEI_NS}}}fileDesc/{{{TEI_NS}}}titleStmt/{{{TEI_NS}}}title",
        f".//{{{TEI_NS}}}sourceDesc/{{{TEI_NS}}}biblStruct/{{{TEI_NS}}}analytic/{{{TEI_NS}}}title",
    ):
        node = root.find(path)
        if node is not None:
            title = _element_text(node)
            if len(title) >= 5:
                return title
    return None


def _title_from_blocks(blocks: list[TextBlock]) -> str | None:
    for block in blocks:
        if block.font_size >= _HEADING_FONT and len(block.text) >= 10:
            return block.text
    return blocks[0].text if blocks else None


def _tei_to_markdown(root: ET.Element, title: str | None) -> str:
    lines: list[str] = []
    if title:
        lines.append(f"# {title}\n")

    def walk(elem: ET.Element, depth: int = 2) -> None:
        name = _tag(elem)
        if name == "head":
            text = _element_text(elem)
            if text:
                prefix = "#" * min(depth, 6)
                lines.append(f"{prefix} {text}\n")
        elif name == "p":
            text = _element_text(elem)
            if text:
                lines.append(f"{text}\n")
        elif name == "div":
            for child in elem:
                walk(child, depth=depth + (1 if _tag(child) == "head" else 0))
            return
        for child in elem:
            walk(child, depth=depth)

    body = root.find(f".//{{{TEI_NS}}}body")
    if body is not None:
        walk(body)
    return "\n".join(lines).strip()


def _page_count(pdf_path: Path, blocks: list[TextBlock]) -> int:
    from_pages = max((b.page for b in blocks), default=1)
    try:
        with fitz.open(pdf_path) as doc:
            capped = min(len(doc), settings.max_pdf_pages)
            return max(from_pages, capped)
    except Exception:
        return min(from_pages, settings.max_pdf_pages)
