from __future__ import annotations

from paperread.ingestion.results_evidence import collect_result_section_units
from paperread.models.schemas import Asset, PaperDocument, Section


def test_collect_units_includes_discussion_with_numbers():
    doc = PaperDocument(
        paper_id="p1",
        filename="x.pdf",
        sections=[
            Section(title="Introduction", canonical="introduction", content="We study transformers.", page_start=1),
            Section(
                title="Empirical Study",
                canonical=None,
                content="Our model reaches 92.3% accuracy on ImageNet, beating ResNet at 90.1%.",
                page_start=4,
            ),
            Section(title="References", canonical="references", content="[1] Someone", page_start=8),
        ],
    )
    units = collect_result_section_units(doc)
    titles = [u.title for u in units]
    assert "Empirical Study" in titles
    assert not any(u.title == "References" for u in units)
    empirical = next(u for u in units if u.title == "Empirical Study")
    assert empirical.numeric_score >= 2
    assert empirical.priority is True


def test_collect_units_includes_table_caption():
    doc = PaperDocument(
        paper_id="p2",
        filename="y.pdf",
        sections=[Section(title="Methods", canonical="methods", content="Training details only.", page_start=2)],
        assets=[
            Asset(
                id="t1",
                asset_type="table",
                filename="t1.png",
                caption="Table 2: F1 scores — Ours 0.87 vs baseline 0.81 on SQuAD.",
                page=5,
            )
        ],
    )
    units = collect_result_section_units(doc)
    assert any(u.unit_id == "asset_t1" for u in units)
