from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import fitz

from paperread.config import settings
from paperread.ingestion.docling_errors import DoclingError
from paperread.models.schemas import PaperDocument, TextBlock

_HEADING_FONT = 16.0
_BODY_FONT = 11.0


def _require_docling() -> None:
    try:
        import docling  # noqa: F401
    except ImportError as exc:
        raise DoclingError(
            "docling is not installed (pip install 'paperread[docling]' or use paperread-mcp for ingest)"
        ) from exc


@lru_cache(maxsize=1)
def _document_converter():
    _require_docling()
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = settings.docling_do_ocr
    pipeline_options.do_table_structure = True
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
        },
    )


def docling_runtime_info() -> dict:
    try:
        import docling  # noqa: F401
        from importlib.metadata import version

        ver = version("docling")
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "version": ver,
        "do_ocr": settings.docling_do_ocr,
        "backend": settings.pdf_parser_backend,
    }


def convert_pdf_to_markdown(pdf_path: Path) -> str:
    return _convert(pdf_path).export_to_markdown()


def parse_pdf_docling(pdf_path: Path, paper_id: str, filename: str) -> tuple[PaperDocument, list[TextBlock]]:
    dl_doc = _convert(pdf_path)
    blocks = _texts_to_blocks(dl_doc)
    if not blocks:
        raise DoclingError("Docling produced no text blocks")

    markdown = dl_doc.export_to_markdown()
    title = _extract_title(dl_doc, blocks)
    page_count = _page_count(pdf_path, dl_doc, blocks)

    document = PaperDocument(
        paper_id=paper_id,
        filename=filename,
        title=title,
        page_count=page_count,
        full_text="\n".join(b.text for b in blocks),
        markdown=markdown,
        metadata={"parser": "docling"},
    )
    return document, blocks


def _convert(pdf_path: Path):
    try:
        result = _document_converter().convert(str(pdf_path))
    except DoclingError:
        raise
    except Exception as exc:
        raise DoclingError(f"Docling convert failed: {exc}") from exc
    if result.document is None:
        raise DoclingError("Docling returned no document")
    return result.document


def _texts_to_blocks(dl_doc) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    for item in dl_doc.texts:
        text = (getattr(item, "text", None) or "").strip()
        if not text:
            continue
        page = 1
        bbox: list[float] = []
        prov = getattr(item, "prov", None) or []
        if prov:
            page = int(prov[0].page_no)
            box = prov[0].bbox
            bbox = [float(box.l), float(box.t), float(box.r), float(box.b)]

        label = str(getattr(item, "label", ""))
        level = getattr(item, "level", None)
        is_heading = "section_header" in label or "title" in label or level is not None
        font_size = _HEADING_FONT if is_heading else _BODY_FONT

        blocks.append(
            TextBlock(
                text=text,
                page=page,
                font_size=font_size,
                bbox=bbox,
                docling_label=label or None,
                heading_level=int(level) if level is not None else None,
            )
        )
    return blocks


def _extract_title(dl_doc, blocks: list[TextBlock]) -> str | None:
    for item in dl_doc.texts:
        label = str(getattr(item, "label", ""))
        if "title" in label:
            text = (getattr(item, "text", None) or "").strip()
            if len(text) >= 5:
                return text
    for block in blocks:
        if block.font_size >= _HEADING_FONT and len(block.text) >= 10:
            return block.text
    return blocks[0].text if blocks else None


def _page_count(pdf_path: Path, dl_doc, blocks: list[TextBlock]) -> int:
    from_pages = max((b.page for b in blocks), default=1)
    try:
        doc_pages = int(dl_doc.num_pages())
    except Exception:
        doc_pages = from_pages
    try:
        with fitz.open(pdf_path) as doc:
            pdf_pages = len(doc)
    except Exception:
        pdf_pages = doc_pages
    return min(max(from_pages, doc_pages, pdf_pages), settings.max_pdf_pages)
