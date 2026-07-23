from __future__ import annotations

import json
from pathlib import Path

from paperread.ingestion.asset_extractor import extract_assets
from paperread.ingestion.equation_extractor import extract_equations
from paperread.ingestion.pdf_parser import parse_pdf
from paperread.ingestion.reference_extractor import extract_references
from paperread.ingestion.section_mapper import map_sections
from paperread.models.schemas import PaperDocument
from paperread.storage.files import FileStorage, file_storage


def ingest_pdf(pdf_path: Path, paper_id: str, filename: str, storage: FileStorage | None = None) -> PaperDocument:
    storage = storage or file_storage
    document, blocks = parse_pdf(pdf_path, paper_id, filename)
    document.sections = map_sections(blocks, title=document.title)
    document.references = extract_references(document.sections, document.full_text)
    assets_dir = storage.assets_dir(paper_id)
    document.assets = extract_assets(
        pdf_path, paper_id, assets_dir, document.sections, blocks, title=document.title
    )
    document.equations = extract_equations(blocks)
    blocks_path = storage.artifact_dir(paper_id) / "blocks.json"
    blocks_path.write_text(
        json.dumps([b.model_dump() for b in blocks]),
        encoding="utf-8",
    )
    storage.save_document(document)
    return document
