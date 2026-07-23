from __future__ import annotations

import json
import re
from typing import Any

from paperread.agents.staging_prompts import (
    SECTION_ID_TO_PROMPT_KEY,
    SECTION_ID_TO_TASK_KEY,
    compose_section_user,
    staging_agent_system,
    staging_agent_user,
    staging_eval_user,
    STAGING_EVAL_SYSTEM,
)
from paperread.agents.staging_schemas import (
    StagingAgentFallbackResponse,
    StagingEvalResponse,
    ToolCall,
)
from paperread.agents import staging_store
from paperread.agents.staging_tools import StagingToolRunner
from paperread.config import settings
from paperread.ingestion.body_range import body_paragraphs
from paperread.ingestion.paragraphs import Paragraph, batch_paragraphs
from paperread.ingestion.reference_extractor import format_cited_references, references_cited_in_sections
from paperread.llm.prompts import SECTION_PROMPTS
from paperread.llm.router import complete
from paperread.models.schemas import PaperDocument, ReportSectionId, TextBlock
from paperread.storage.files import file_storage


def _parse_json(text: str) -> dict[str, Any]:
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
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return {}


def load_blocks(paper_id: str) -> list[TextBlock]:
    path = file_storage.artifact_dir(paper_id) / "blocks.json"
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [TextBlock.model_validate(item) for item in raw]


def _format_batch(paragraphs: list[Paragraph]) -> str:
    parts: list[str] = []
    for p in paragraphs:
        parts.append(f"[para_id={p.para_id} page={p.page}]\n{p.text}")
    return "\n\n".join(parts)


def _run_batch_agent(
    runner: StagingToolRunner,
    *,
    batch_id: int,
    paragraphs: list[Paragraph],
    staging_loop_count: int,
    retry_focus: str,
) -> None:
    max_turns = settings.staging_max_tool_turns
    system = staging_agent_system(max_tool_calls=max_turns)
    user = staging_agent_user(
        batch_id=batch_id,
        staging_loop_count=staging_loop_count,
        retry_focus=retry_focus,
        paragraphs_block=_format_batch(paragraphs),
    )
    for _ in range(max_turns):
        raw = complete("staging_agent", system, user, temperature=0.1)
        data = _parse_json(raw)
        try:
            resp = StagingAgentFallbackResponse.model_validate(data)
        except ValueError:
            break
        if resp.tool_calls:
            for call in resp.tool_calls:
                for item in call.arguments.get("items") or []:
                    if isinstance(item, dict) and "batch_id" not in item:
                        item["batch_id"] = batch_id
                runner.execute(call)
        if resp.done:
            break
        user = f"Continue indexing this batch. notes: {resp.notes}\n\n{_format_batch(paragraphs)}"


def _fallback_extract_batch(
    runner: StagingToolRunner,
    *,
    batch_id: int,
    paragraphs: list[Paragraph],
) -> None:
    """One-shot extract when agent returns no writes."""
    block = _format_batch(paragraphs)
    system = (
        "Extract sentences from the batch into staging. Return JSON: "
        '{"done":true,"tool_calls":[{"name":"write_staging","arguments":{"section_id":"g","items":[...]}}]}'
        " Only sections supported by this text. items need para_id, page, batch_id, text, kind."
    )
    raw = complete("staging_agent", system, block[:4000], temperature=0.1)
    data = _parse_json(raw)
    try:
        resp = StagingAgentFallbackResponse.model_validate(data)
        for call in resp.tool_calls:
            runner.execute(call)
    except ValueError:
        pass


def _evaluate_staging(document: PaperDocument, runner: StagingToolRunner) -> StagingEvalResponse:
    listing = runner.list_staging()
    summary = json.dumps(listing.model_dump(), indent=2)
    sample_parts: list[str] = []
    for sec in listing.sections:
        if sec.count == 0:
            continue
        items = staging_store.read_items(document.paper_id, sec.id, limit=5)
        sample_parts.append(f"--- {sec.id} ({sec.count} lines) ---")
        for it in items:
            sample_parts.append(it.text[:300])
    user = staging_eval_user(
        title=document.title,
        page_count=document.page_count,
        summary=summary,
        samples="\n".join(sample_parts) or "(empty)",
    )
    raw = complete("staging_eval", STAGING_EVAL_SYSTEM, user, temperature=0.1)
    data = _parse_json(raw)
    try:
        return StagingEvalResponse.model_validate(data)
    except ValueError:
        return StagingEvalResponse(complete=True, weak_sections=[], retry_hint="")


def _batch_targets_weak(
    batches: list[list[Paragraph]],
    weak: set[str],
) -> list[int]:
    """Heuristic: retry batches whose text mentions results/experiments when g/f weak."""
    if not weak:
        return list(range(len(batches)))
    keywords = {
        "g": ("result", "accuracy", "metric", "table", "figure", "performance", "%"),
        "f": ("experiment", "baseline", "ablation", "evaluation", "setup"),
        "b": ("prior", "related", "previous", "work"),
    }
    keys: set[str] = set()
    for sid in weak:
        keys.update(keywords.get(sid, (sid,)))
    indices: list[int] = []
    for i, batch in enumerate(batches):
        blob = " ".join(p.text.lower() for p in batch)
        if any(k in blob for k in keys):
            indices.append(i)
    return indices or list(range(min(3, len(batches))))


def run_staging_pipeline(document: PaperDocument) -> StagingEvalResponse:
    blocks = load_blocks(document.paper_id)
    if not blocks:
        return StagingEvalResponse(complete=True, weak_sections=[], retry_hint="")

    paragraphs = body_paragraphs(blocks, document.sections, title=document.title)
    batches = batch_paragraphs(paragraphs, settings.staging_batch_max_tokens)
    runner = StagingToolRunner(document.paper_id)
    staging_store.clear_staging(document.paper_id)

    retry_focus = ""
    eval_result = StagingEvalResponse(complete=True, weak_sections=[], retry_hint="")

    for loop in range(2):
        if loop == 1 and eval_result.complete:
            break
        indices = (
            list(range(len(batches)))
            if loop == 0
            else _batch_targets_weak(batches, set(eval_result.weak_sections))
        )
        for batch_id in indices:
            batch = batches[batch_id]
            _run_batch_agent(
                runner,
                batch_id=batch_id,
                paragraphs=batch,
                staging_loop_count=loop,
                retry_focus=retry_focus if loop == 1 else "",
            )
            counts = staging_store.list_counts(document.paper_id)
            if sum(counts.values()) == 0 and loop == 0:
                _fallback_extract_batch(runner, batch_id=batch_id, paragraphs=batch)

        eval_result = _evaluate_staging(document, runner)
        if eval_result.complete or loop == 1:
            break
        retry_focus = eval_result.retry_hint

    return eval_result


def compose_section(document: PaperDocument, section_id: str) -> str:
    sid = section_id.lower()
    prompt_key = SECTION_ID_TO_PROMPT_KEY.get(sid)
    if not prompt_key:
        return ""
    bullets = staging_store.format_staged_bullets(document.paper_id, sid)
    extras = ""
    if sid == "b":
        cited = references_cited_in_sections(
            document.sections, document.references, "introduction", "related_work", "methods"
        )[:40]
        extras = format_cited_references(cited)
    elif sid == "d" and document.equations:
        extras = "\n".join(
            f"Equation ({e.number or e.id}): {e.latex_or_text}" for e in document.equations[:15]
        )
    user = compose_section_user(section_id=sid, staged_bullets=bullets, extras=extras)
    if not bullets.strip():
        user += "\n\nStaged material is empty; say clearly if the paper omitted this content."
    task_key = SECTION_ID_TO_TASK_KEY.get(sid, prompt_key)
    return complete(task_key, SECTION_PROMPTS[prompt_key], user)


def compose_report_section(document: PaperDocument, section_enum: ReportSectionId) -> str:
    return compose_section(document, section_enum.value)
