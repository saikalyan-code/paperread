from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from paperread.agents.nodes import NODE_MAP, node_compile
from paperread.agents.state import PaperAnalysisState
from paperread.models.schemas import ReportSection, ReportSectionId
from paperread.report.compiler import attach_assets_to_sections, compile_report


def _should_run(section_id: str, requested: list[str] | None) -> bool:
    if not requested:
        return True
    return section_id in requested


def build_graph(requested_sections: list[str] | None = None):
    graph = StateGraph(PaperAnalysisState)

    active = [sid for sid in NODE_MAP if _should_run(sid, requested_sections)]

    for sid in active:
        graph.add_node(sid, NODE_MAP[sid])

    graph.add_node("compile", node_compile)

    for sid in active:
        graph.add_edge(START, sid)

    if active:
        graph.add_edge(active, "compile")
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
