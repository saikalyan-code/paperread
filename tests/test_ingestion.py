from __future__ import annotations

from pathlib import Path

import pytest

from paperread.ingestion.equation_extractor import extract_equations
from paperread.ingestion.pdf_parser import parse_pdf
from paperread.ingestion.pipeline import ingest_pdf
from paperread.ingestion.reference_extractor import extract_references, references_cited_in_sections
from paperread.ingestion.section_mapper import get_section_text, map_sections
from paperread.storage.files import FileStorage

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_PDF = FIXTURES / "sample.pdf"


@pytest.fixture(scope="module", autouse=True)
def ensure_sample_pdf():
    if not SAMPLE_PDF.exists():
        from tests.fixtures.generate_sample import create_sample_pdf

        create_sample_pdf(SAMPLE_PDF)


def test_parse_pdf(ensure_sample_pdf):
    doc, blocks = parse_pdf(SAMPLE_PDF, "test001", "sample.pdf")
    assert doc.page_count >= 1
    assert len(blocks) > 5
    assert doc.full_text


def test_section_mapping(ensure_sample_pdf):
    _, blocks = parse_pdf(SAMPLE_PDF, "test001", "sample.pdf")
    sections = map_sections(blocks)
    assert any(s.canonical == "introduction" for s in sections)
    intro = get_section_text(sections, "introduction")
    assert "attention" in intro.lower() or "sequence" in intro.lower()


def test_reference_extraction(ensure_sample_pdf):
    doc, blocks = parse_pdf(SAMPLE_PDF, "test001", "sample.pdf")
    sections = map_sections(blocks)
    refs = extract_references(sections, doc.full_text)
    assert len(refs) >= 1
    assert refs[0].raw


def test_equation_extraction(ensure_sample_pdf):
    _, blocks = parse_pdf(SAMPLE_PDF, "test001", "sample.pdf")
    equations = extract_equations(blocks)
    assert len(equations) >= 1


def test_references_cited_in_sections(ensure_sample_pdf):
    doc, blocks = parse_pdf(SAMPLE_PDF, "test001", "sample.pdf")
    sections = map_sections(blocks)
    refs = extract_references(sections, doc.full_text)
    cited = references_cited_in_sections(sections, refs, "introduction", "related_work", "methods")
    assert len(cited) >= 1
    assert cited[0].id == "1"


def test_full_ingestion(ensure_sample_pdf, tmp_path):
    storage = FileStorage(base_upload=tmp_path / "uploads", base_data=tmp_path / "data")
    doc = ingest_pdf(SAMPLE_PDF, "ingest01", "sample.pdf", storage=storage)
    assert doc.sections
    assert doc.references
    saved = storage.load_document("ingest01")
    assert saved is not None
    assert saved.paper_id == "ingest01"
