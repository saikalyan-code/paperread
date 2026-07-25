from __future__ import annotations

from pathlib import Path

from paperread.ingestion.docling_parser import docling_runtime_info, parse_pdf_docling


def test_docling_runtime_info():
    info = docling_runtime_info()
    assert info["ok"] is True
    assert info["version"]


def test_docling_parse_blocks(monkeypatch, tmp_path: Path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4 minimal")

    class FakeProv:
        page_no = 1

        class bbox:
            l, t, r, b = 0.0, 0.0, 10.0, 10.0

    class FakeHeader:
        text = "Introduction"
        label = "section_header"
        level = 1
        prov = [FakeProv()]

    class FakeText:
        text = "Sequence transduction models use recurrent networks [1]."
        label = "text"
        level = None
        prov = [FakeProv()]

    class FakeDoc:
        texts = [FakeHeader(), FakeText()]

        def export_to_markdown(self) -> str:
            return "## Introduction\n\nSequence transduction models use recurrent networks [1]."

        def num_pages(self) -> int:
            return 1

    def fake_convert(_path: Path):
        return FakeDoc()

    monkeypatch.setattr("paperread.ingestion.docling_parser._convert", fake_convert)

    doc, blocks = parse_pdf_docling(pdf, "doc01", "paper.pdf")
    assert doc.metadata.get("parser") == "docling"
    assert any(b.text == "Introduction" for b in blocks)
    assert "recurrent networks" in doc.full_text
