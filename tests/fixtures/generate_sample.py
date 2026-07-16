"""Generate a minimal sample PDF for tests."""
from __future__ import annotations

import fitz
from pathlib import Path


def create_sample_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()

    blocks = [
        ("Attention Is All You Need", 18),
        ("Abstract", 14),
        ("We propose the Transformer, a model based solely on attention mechanisms.", 11),
        ("Introduction", 14),
        ("Sequence transduction models have been dominated by recurrent neural networks [1].", 11),
        ("Methods", 14),
        ("We use multi-head attention. The loss L = -log P(y|x).", 11),
        ("Experiments", 14),
        ("We train on WMT 2014 English-German dataset containing 4.5M sentence pairs.", 11),
        ("Results", 14),
        ("Our model achieves 28.4 BLEU on WMT En-De.", 11),
        ("Conclusion", 14),
        ("The Transformer is the first transduction model relying entirely on self-attention.", 11),
        ("References", 14),
        ("[1] Bahdanau et al. Neural Machine Translation by Jointly Learning to Align and Translate. 2015.", 10),
    ]

    y = 50
    for text, size in blocks:
        page.insert_text((50, y), text, fontsize=size)
        y += size + 10

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()


if __name__ == "__main__":
    create_sample_pdf(Path(__file__).parent / "sample.pdf")
