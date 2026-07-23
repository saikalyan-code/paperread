from __future__ import annotations

import re
from dataclasses import dataclass

from paperread.models.schemas import Asset, PaperDocument, Section

_EXCLUDE_CANONICAL = frozenset({"references", "appendix"})
_TITLE_RESULT_HINT = re.compile(
    r"\b(result|finding|evaluation|empirical|performance|benchmark|comparison|ablation|analysis|accuracy|metric)\b",
    re.I,
)
_NUMERIC_LINE = re.compile(
    r"(\d+\.?\d*\s*%|\b\d+\.\d+\b|±|p\s*[<=>]\s*0\.\d+|"
    r"\b(F1|AUC|AUROC|BLEU|ROUGE|mAP|IoU|RMSE|MAE|MSE|PSNR|SSIM|perplexity|accuracy)\b)",
    re.I,
)


@dataclass
class ResultSectionUnit:
    """One PDF section (or caption block) fed to the results agent."""

    unit_id: str
    title: str
    page_start: int
    canonical: str | None
    text: str
    numeric_score: int = 0
    priority: bool = False
    needs_retry: bool = False
    retry_focus: str = ""
    extracted_facts: str = ""

    def full_text_for_loop(self, loop: int, *, max_chars: int = 12_000) -> str:
        body = self.text
        if loop > 0 and self.retry_focus:
            body = f"Focus on gaps from prior pass:\n{self.retry_focus}\n\n---\n\n{body}"
        if len(body) <= max_chars:
            return body
        return f"{body[: max_chars - 40]}\n\n[... section truncated ...]"


def _score_numeric(text: str) -> int:
    return len(_NUMERIC_LINE.findall(text))


def _is_priority_section(section: Section) -> bool:
    if section.canonical in {"results", "experiments", "discussion", "conclusion", "abstract"}:
        return True
    return bool(_TITLE_RESULT_HINT.search(section.title))


def _section_units_from_doc(sections: list[Section]) -> list[ResultSectionUnit]:
    units: list[ResultSectionUnit] = []
    for idx, section in enumerate(sections):
        if section.canonical in _EXCLUDE_CANONICAL:
            continue
        content = section.content.strip()
        if len(content) < 20:
            continue
        unit_id = f"sec_{idx}_{section.page_start}"
        units.append(
            ResultSectionUnit(
                unit_id=unit_id,
                title=section.title,
                page_start=section.page_start,
                canonical=section.canonical,
                text=content,
                numeric_score=_score_numeric(content),
                priority=_is_priority_section(section),
            )
        )
    return units


def _caption_units(assets: list[Asset]) -> list[ResultSectionUnit]:
    units: list[ResultSectionUnit] = []
    for asset in assets:
        if not asset.caption:
            continue
        cap = asset.caption.strip()
        if len(cap) < 20:
            continue
        score = _score_numeric(cap)
        if score == 0 and asset.asset_type not in {"table", "figure"}:
            continue
        units.append(
            ResultSectionUnit(
                unit_id=f"asset_{asset.id}",
                title=f"{asset.asset_type.title()} caption (p.{asset.page})",
                page_start=asset.page,
                canonical=asset.section_hint,
                text=cap,
                numeric_score=score,
                priority=True,
            )
        )
    return units


def limit_result_agent_units(
    units: list[ResultSectionUnit],
    *,
    max_units: int,
) -> list[ResultSectionUnit]:
    """Keep the most result-dense sections; avoids 100+ LLM calls on long papers."""
    if max_units <= 0 or len(units) <= max_units:
        return units

    picked: list[ResultSectionUnit] = []
    seen: set[str] = set()

    def add(u: ResultSectionUnit) -> None:
        if u.unit_id in seen or len(picked) >= max_units:
            return
        seen.add(u.unit_id)
        picked.append(u)

    for canonical in ("results", "experiments"):
        for u in units:
            if u.canonical == canonical:
                add(u)
    for u in units:
        if u.unit_id.startswith("asset_"):
            add(u)
    for u in units:
        if u.priority and u.numeric_score >= 2:
            add(u)
    for u in units:
        add(u)
    return picked[:max_units]


def collect_result_section_units(document: PaperDocument) -> list[ResultSectionUnit]:
    """All ingestable sections/captions that may contain empirical results."""
    units = _section_units_from_doc(document.sections)
    units.extend(_caption_units(document.assets))
    if not units and document.full_text:
        units.append(
            ResultSectionUnit(
                unit_id="full_text",
                title="Full document",
                page_start=1,
                canonical=None,
                text=document.full_text[:20_000],
                numeric_score=_score_numeric(document.full_text[:20_000]),
                priority=True,
            )
        )
    units.sort(key=lambda u: (-int(u.priority), -u.numeric_score, u.page_start))
    return units
