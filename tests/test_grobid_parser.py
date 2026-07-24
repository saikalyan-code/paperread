from __future__ import annotations

from pathlib import Path

from paperread.ingestion.grobid_parser import parse_pdf_grobid

SAMPLE_TEI = """<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader>
    <fileDesc>
      <titleStmt><title>Attention Is All You Need</title></titleStmt>
    </fileDesc>
  </teiHeader>
  <text>
    <body>
      <div>
        <head coords="1,10,10,100,20">Introduction</head>
        <p coords="1,10,30,400,50">Sequence transduction models use recurrent networks [1].</p>
      </div>
    </body>
    <back>
      <div type="references">
        <p>[1] Bahdanau et al. Neural Machine Translation. 2015.</p>
      </div>
    </back>
  </text>
</TEI>
"""


def test_grobid_tei_to_blocks(monkeypatch, tmp_path: Path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4 minimal")

    def fake_process(_path: Path) -> str:
        return SAMPLE_TEI

    monkeypatch.setattr(
        "paperread.ingestion.grobid_parser.process_fulltext_document",
        fake_process,
    )

    doc, blocks = parse_pdf_grobid(pdf, "grobid01", "paper.pdf")
    assert doc.title == "Attention Is All You Need"
    assert any(b.text == "Introduction" and b.font_size >= 15 for b in blocks)
    assert "recurrent networks" in doc.full_text
    assert doc.metadata.get("parser") == "grobid"
