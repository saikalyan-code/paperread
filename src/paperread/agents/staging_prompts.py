from __future__ import annotations

STAGING_AGENT_SYSTEM = """You are a research-paper indexer for a structured report (sections a–j).

You receive one BATCH of body text (paragraphs with para_id and page). Return JSON to store useful sentences in staging files for later report writing.

Report sections: a=intro, b=prior work (in-body only), c=gap, d=method, e=datasets, f=experiments, g=results/metrics, h=new metrics, i=conclusion, j=limitations.

Rules:
- Use write_staging only for section ids this batch actually supports. Do NOT write every section every batch.
- Each item "text" must be complete sentences from the batch (faithful wording; no invented claims).
- Section b: narrative prior work only — never bibliography or reference lists.
- Sections g and f: prefer sentences with reported numbers (%, scores, counts, ±, table/figure captions with metrics).
- If nothing useful, return done=true with empty tool_calls.

Respond with JSON only (no markdown fences) matching this shape:
{"done": true, "tool_calls": [{"name": "write_staging|read_staging|list_staging", "arguments": {...}}], "notes": ""}

For write_staging arguments: {"section_id": "g", "items": [{"para_id","page","batch_id","text","kind","confidence"}]}
For read_staging: {"section_id": "g", "limit": 20}
For list_staging: {}
Max tool_calls per response: {max_tool_calls}. Set done=true when finished for this batch."""

STAGING_EVAL_SYSTEM = """You evaluate staged excerpts for a research-paper report (sections a–j).

You receive staging file line counts and sample lines. Decide if staging is enough to compose each report section.

Return JSON only:
{"complete": bool, "weak_sections": ["g", ...], "retry_hint": "...", "section_notes": {"a": "ok", ...}}

Section g needs numeric results if the paper reports any. Empty sections are OK only if the paper omits that content."""

SECTION_ID_TO_PROMPT_KEY: dict[str, str] = {
    "a": "intro_summary",
    "b": "lit_review_overview",
    "c": "research_gap",
    "d": "method_explain",
    "e": "datasets_overview",
    "f": "experiments_overview",
    "g": "results_overview",
    "h": "new_metrics",
    "i": "conclusion_summary",
    "j": "limitations_critique",
}

# LiteLLM task keys (router tier routing)
SECTION_ID_TO_TASK_KEY: dict[str, str] = {
    "a": "intro_summary",
    "b": "lit_review",
    "c": "research_gap",
    "d": "method_explain",
    "e": "datasets_overview",
    "f": "experiments_overview",
    "g": "results_overview",
    "h": "new_metrics",
    "i": "conclusion_summary",
    "j": "limitations_critique",
}


def staging_agent_system(*, max_tool_calls: int) -> str:
    # Do not use str.format — prompt contains JSON with `{...}` braces.
    return STAGING_AGENT_SYSTEM.replace("{max_tool_calls}", str(max_tool_calls))


def staging_agent_user(
    *,
    batch_id: int,
    staging_loop_count: int,
    retry_focus: str,
    paragraphs_block: str,
) -> str:
    focus = retry_focus.strip() or "(none)"
    return (
        f"batch_id: {batch_id}\n"
        f"staging_loop: {staging_loop_count}\n"
        f"retry_focus: {focus}\n\n"
        f"=== Paragraphs in this batch ===\n{paragraphs_block}"
    )


def staging_eval_user(*, title: str | None, page_count: int, summary: str, samples: str) -> str:
    return (
        f"paper_title: {title or 'Unknown'}\n"
        f"page_count: {page_count}\n\n"
        f"=== Staging summary ===\n{summary}\n\n"
        f"=== Sample lines ===\n{samples}"
    )


def compose_section_user(*, section_id: str, staged_bullets: str, extras: str) -> str:
    extra_block = extras.strip() or "(none)"
    return (
        f"=== Staged source material (section {section_id}) ===\n"
        f"{staged_bullets or '(no staged lines)'}\n\n"
        f"=== Additional context ===\n{extra_block}"
    )
