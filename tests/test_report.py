from paperread.models.schemas import Asset, PaperDocument, ReportSection, ReportSectionId
from paperread.report.compiler import attach_assets_to_sections, compile_report


def test_compile_report_with_inline_assets():
    doc = PaperDocument(
        paper_id="p1",
        filename="t.pdf",
        title="Test Paper",
        assets=[
            Asset(id="fig_1", asset_type="figure", filename="fig_1.png", page=3, section_hint="results"),
        ],
    )
    sections = [
        ReportSection(section_id=ReportSectionId.INTRO, title="Intro", content="Hello"),
        ReportSection(section_id=ReportSectionId.RESULTS, title="Results", content="Score 95%"),
    ]
    sections = attach_assets_to_sections(doc, sections)
    md = compile_report(doc, sections)
    assert "Test Paper" in md
    assert "Hello" in md
    assert "fig_1.png" in md
    assert "## K)" not in md
    assert sections[1].assets == ["fig_1.png"]
