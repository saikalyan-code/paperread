from __future__ import annotations

from collections.abc import Callable

from langgraph.graph import END, START, StateGraph

from paperread.agents.nodes import NODE_MAP, node_compile
from paperread.agents.state import PaperAnalysisState
from paperread.models.schemas import ReportSection, ReportSectionId
from paperread.errors import JobCancelledError
from paperread.report.compiler import attach_assets_to_sections, compile_report, persist_report_snapshot
from paperread.storage.db import is_job_cancelled_sync, merge_job_progress_sync


def _should_run(section_id: str, requested: list[str] | None) -> bool:
    if not requested:
        return True
    return section_id in requested


def _with_progress(
    step_id: str,
    fn: Callable[[PaperAnalysisState], dict],
    *,
    next_step: str | None = None,
) -> Callable[[PaperAnalysisState], dict]:
    def wrapped(state: PaperAnalysisState) -> dict:
        job_id = state.get("job_id")
        if job_id and is_job_cancelled_sync(job_id):
            raise JobCancelledError(job_id)
        if job_id:
            merge_job_progress_sync(job_id, **{step_id: "running"})
        result = fn(state)
        if job_id:
            updates: dict[str, str] = {step_id: "completed"}
            if next_step:
                updates[next_step] = "running"
            merge_job_progress_sync(job_id, **updates)
        if step_id in NODE_MAP and state.get("document"):
            sections_dict = dict(state.get("report_sections") or {})
            sections_dict.update(result.get("report_sections") or {})
            if sections_dict:
                persist_report_snapshot(state["document"], sections_dict)
        return result

    return wrapped


def build_graph(requested_sections: list[str] | None = None):
    graph = StateGraph(PaperAnalysisState)

    active = [sid for sid in NODE_MAP if _should_run(sid, requested_sections)]

    for i, sid in enumerate(active):
        next_step = active[i + 1] if i + 1 < len(active) else "compile"
        graph.add_node(sid, _with_progress(sid, NODE_MAP[sid], next_step=next_step))

    graph.add_node("compile", _with_progress("compile", node_compile))

    if active:
        graph.add_edge(START, active[0])
        for prev, nxt in zip(active, active[1:]):
            graph.add_edge(prev, nxt)
        graph.add_edge(active[-1], "compile")
    else:
        graph.add_edge(START, "compile")

    graph.add_edge("compile", END)
    return graph.compile()


def run_analysis(state: PaperAnalysisState) -> tuple[str, list[ReportSection]]:
    requested = state.get("requested_sections")
    app = build_graph(requested)
    result = app.invoke(state)

    sections_dict = result.get("report_sections", {})
    ordered_ids = [sid for sid in ReportSectionId if sid.value in sections_dict and sid != ReportSectionId.ASSETS]
    sections = [sections_dict[sid.value] for sid in ordered_ids]

    document = result["document"]
    sections = attach_assets_to_sections(document, sections)

    markdown = compile_report(document, sections)
    return markdown, sections
