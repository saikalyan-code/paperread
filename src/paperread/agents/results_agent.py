from __future__ import annotations

import json
import logging
import re
from typing import Any

from paperread.config import settings
from paperread.ingestion.results_evidence import (
    ResultSectionUnit,
    collect_result_section_units,
    limit_result_agent_units,
)
from paperread.llm.prompts import SECTION_PROMPTS
from paperread.llm.router import complete
from paperread.models.schemas import PaperDocument

logger = logging.getLogger(__name__)

_EXTRACT_SYSTEM = """You extract empirical results from one section of a research paper.
Return a JSON object only (no markdown fences) with keys:
- "facts": list of objects, each with optional keys metric, value, unit, dataset_or_task, baseline_or_comparison, context
- "notes": string, brief caveats if numbers are unclear
Use only numbers and claims explicitly present in the section. Use empty list if none."""

_SYNTH_USER_PREFIX = """Using ONLY the aggregated fact lists below, write the final report section.

Include:
1. A "Key numbers" bullet list (metric, value, task/dataset, comparison when known)
2. A short narrative synthesis (200-400 words) tying findings together

Do not invent numbers not present in the facts.

=== Aggregated facts by source section ===

"""


def _parse_json_blob(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return {}


def _facts_nonempty(facts_blob: str) -> bool:
    data = _parse_json_blob(facts_blob)
    facts = data.get("facts")
    if isinstance(facts, list) and len(facts) > 0:
        return True
    return bool(facts_blob.strip()) and facts_blob.strip() not in ("[]", '{"facts": []}')


def _extract_section(unit: ResultSectionUnit, loop: int) -> str:
    user = (
        f"Section title: {unit.title}\n"
        f"Page: {unit.page_start}\n\n"
        f"{unit.full_text_for_loop(loop)}"
    )
    raw = complete("results_section_extract", _EXTRACT_SYSTEM, user, temperature=0.1)
    data = _parse_json_blob(raw)
    facts = data.get("facts") or []
    notes = data.get("notes") or ""
    if isinstance(facts, list):
        lines = [json.dumps(facts, ensure_ascii=False)]
        if notes:
            lines.append(f"Notes: {notes}")
        return "\n".join(lines)
    return raw.strip()


def _aggregate_facts(units: list[ResultSectionUnit]) -> str:
    parts: list[str] = []
    for unit in units:
        if not unit.extracted_facts.strip():
            continue
        parts.append(f"## {unit.title} (p.{unit.page_start})\n{unit.extracted_facts}")
    return "\n\n".join(parts) if parts else "No numeric facts extracted from any section."


def run_results_agent(document: PaperDocument) -> str:
    all_units = collect_result_section_units(document)
    max_units = max(1, settings.max_result_agent_units)
    max_loops = max(1, settings.max_result_agent_loops)
    units = limit_result_agent_units(all_units, max_units=max_units)

    if len(all_units) > len(units):
        logger.info(
            "Results agent: using %s of %s section units (cap=%s)",
            len(units),
            len(all_units),
            max_units,
        )

    if not units:
        return complete(
            "results_overview",
            SECTION_PROMPTS["results_overview"],
            document.full_text[:6000] or document.markdown[:6000],
        )

    for loop in range(max_loops):
        for unit in units:
            if loop > 0 and not unit.needs_retry:
                continue
            unit.extracted_facts = _extract_section(unit, loop)
            if (
                loop < max_loops - 1
                and not _facts_nonempty(unit.extracted_facts)
                and unit.numeric_score >= 2
            ):
                unit.needs_retry = True
                unit.retry_focus = "Extract every reported metric, percentage, and benchmark score in this section."
            else:
                unit.needs_retry = False

        if not any(u.needs_retry for u in units):
            break

    aggregated = _aggregate_facts(units)
    return complete(
        "results_overview",
        SECTION_PROMPTS["results_overview"],
        _SYNTH_USER_PREFIX + aggregated,
    )
