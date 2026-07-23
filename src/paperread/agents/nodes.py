from __future__ import annotations

from paperread.agents.section_pipeline import material_for_report_section, run_section_index
from paperread.agents.state import PaperAnalysisState, SECTION_TITLES
from paperread.agents.staging_graph import compose_report_section, run_staging_pipeline
from paperread.config import settings
from paperread.ingestion.reference_extractor import format_cited_references, references_cited_in_sections
from paperread.ingestion.section_mapper import get_section_text
from paperread.agents.results_agent import run_results_agent
from paperread.llm.prompts import SECTION_PROMPTS
from paperread.llm.router import complete
from paperread.models.schemas import ReportSection, ReportSectionId


def _pipeline() -> str:
    return settings.report_pipeline.lower().strip()


def _uses_staging() -> bool:
    return _pipeline() == "staging"


def _uses_section() -> bool:
    return _pipeline() == "section"


def _section_text(document, *names: str) -> str:
    return get_section_text(document.sections, *names)


def _make_section(section_id: ReportSectionId, content: str, assets: list[str] | None = None) -> ReportSection:
    return ReportSection(
        section_id=section_id,
        title=SECTION_TITLES[section_id],
        content=content.strip(),
        assets=assets or [],
    )


def node_section_index(state: PaperAnalysisState) -> dict:
    materials = run_section_index(state["document"])
    return {"section_materials": materials}


def node_staging(state: PaperAnalysisState) -> dict:
    run_staging_pipeline(state["document"])
    return {}


def _compose(section_id: ReportSectionId, state: PaperAnalysisState) -> dict:
    doc = state["document"]
    content = compose_report_section(doc, section_id)
    return {"report_sections": {section_id.value: _make_section(section_id, content)}}


def _from_section_material(
    state: PaperAnalysisState,
    section_id: ReportSectionId,
    *,
    empty_message: str,
) -> dict:
    materials = state.get("section_materials") or {}
    content = material_for_report_section(materials, section_id.value)
    if not content:
        content = empty_message
    return {"report_sections": {section_id.value: _make_section(section_id, content)}}


def node_intro(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.INTRO,
            empty_message="No introduction or abstract content was identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.INTRO, state)
    doc = state["document"]
    context = _section_text(doc, "abstract", "introduction") or doc.markdown[:4000]
    content = complete("intro_summary", SECTION_PROMPTS["intro_summary"], context)
    return {"report_sections": {ReportSectionId.INTRO.value: _make_section(ReportSectionId.INTRO, content)}}


def node_lit_review(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.LIT_REVIEW,
            empty_message="No prior-work narrative was identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.LIT_REVIEW, state)
    doc = state["document"]
    prior_work_sections = ("introduction", "related_work", "methods")
    section_context = _section_text(doc, *prior_work_sections)
    if not section_context:
        section_context = doc.full_text[:8000]
    cited_refs = references_cited_in_sections(doc.sections, doc.references, *prior_work_sections)[:50]
    ref_context = format_cited_references(cited_refs)
    context = (
        "=== Sections where prior work is discussed ===\n\n"
        f"{section_context}\n\n"
        "=== Bibliography entries for in-text citations in those sections ===\n\n"
        f"{ref_context}"
    )
    content = complete("lit_review", SECTION_PROMPTS["lit_review_overview"], context)
    return {"report_sections": {ReportSectionId.LIT_REVIEW.value: _make_section(ReportSectionId.LIT_REVIEW, content)}}


def node_research_gap(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.RESEARCH_GAP,
            empty_message="No research gap was called out in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.RESEARCH_GAP, state)
    doc = state["document"]
    context = _section_text(doc, "introduction", "related_work", "discussion") or doc.markdown[:6000]
    content = complete("research_gap", SECTION_PROMPTS["research_gap"], context)
    return {"report_sections": {ReportSectionId.RESEARCH_GAP.value: _make_section(ReportSectionId.RESEARCH_GAP, content)}}


def node_method(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.METHOD,
            empty_message="No methodology section was identified in the PDF.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.METHOD, state)
    doc = state["document"]
    methods = _section_text(doc, "methods") or doc.markdown[:8000]
    eq_text = "\n\n".join(
        f"Equation ({e.number or e.id}): {e.latex_or_text}\nContext: {e.context}" for e in doc.equations[:20]
    )
    context = methods + "\n\n--- Equations ---\n" + eq_text
    content = complete("method_explain", SECTION_PROMPTS["method_explain"], context)
    return {"report_sections": {ReportSectionId.METHOD.value: _make_section(ReportSectionId.METHOD, content)}}


def node_datasets(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.DATASETS,
            empty_message="No dataset discussion was identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.DATASETS, state)
    doc = state["document"]
    context = _section_text(doc, "methods", "experiments", "datasets") or doc.full_text[:6000]
    content = complete("datasets_overview", SECTION_PROMPTS["datasets_overview"], context)
    return {"report_sections": {ReportSectionId.DATASETS.value: _make_section(ReportSectionId.DATASETS, content)}}


def node_experiments(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.EXPERIMENTS,
            empty_message="No experiments section was identified in the PDF.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.EXPERIMENTS, state)
    doc = state["document"]
    context = _section_text(doc, "experiments", "methods") or doc.full_text[:6000]
    content = complete("experiments_overview", SECTION_PROMPTS["experiments_overview"], context)
    return {"report_sections": {ReportSectionId.EXPERIMENTS.value: _make_section(ReportSectionId.EXPERIMENTS, content)}}


def node_results(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.RESULTS,
            empty_message="No results or metrics were identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.RESULTS, state)
    doc = state["document"]
    content = run_results_agent(doc)
    return {"report_sections": {ReportSectionId.RESULTS.value: _make_section(ReportSectionId.RESULTS, content)}}


def node_new_metrics(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.NEW_METRICS,
            empty_message="No new metrics or benchmarks were called out in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.NEW_METRICS, state)
    doc = state["document"]
    context = _section_text(doc, "results", "methods", "experiments") or doc.full_text[:6000]
    content = complete("new_metrics", SECTION_PROMPTS["new_metrics"], context)
    return {"report_sections": {ReportSectionId.NEW_METRICS.value: _make_section(ReportSectionId.NEW_METRICS, content)}}


def node_conclusion(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.CONCLUSION,
            empty_message="No conclusion or discussion was identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.CONCLUSION, state)
    doc = state["document"]
    context = _section_text(doc, "conclusion", "discussion") or doc.full_text[:4000]
    content = complete("conclusion_summary", SECTION_PROMPTS["conclusion_summary"], context)
    return {"report_sections": {ReportSectionId.CONCLUSION.value: _make_section(ReportSectionId.CONCLUSION, content)}}


def node_limitations(state: PaperAnalysisState) -> dict:
    if _uses_section():
        return _from_section_material(
            state,
            ReportSectionId.LIMITATIONS,
            empty_message="No limitations or future work were identified in mapped PDF sections.",
        )
    if _uses_staging():
        return _compose(ReportSectionId.LIMITATIONS, state)
    doc = state["document"]
    context = _section_text(doc, "limitations", "conclusion", "discussion") or doc.full_text[:8000]
    content = complete("limitations_critique", SECTION_PROMPTS["limitations_critique"], context)
    return {"report_sections": {ReportSectionId.LIMITATIONS.value: _make_section(ReportSectionId.LIMITATIONS, content)}}


def node_compile(state: PaperAnalysisState) -> dict:
    return {}


NODE_MAP = {
    ReportSectionId.INTRO.value: node_intro,
    ReportSectionId.LIT_REVIEW.value: node_lit_review,
    ReportSectionId.RESEARCH_GAP.value: node_research_gap,
    ReportSectionId.METHOD.value: node_method,
    ReportSectionId.DATASETS.value: node_datasets,
    ReportSectionId.EXPERIMENTS.value: node_experiments,
    ReportSectionId.RESULTS.value: node_results,
    ReportSectionId.NEW_METRICS.value: node_new_metrics,
    ReportSectionId.CONCLUSION.value: node_conclusion,
    ReportSectionId.LIMITATIONS.value: node_limitations,
}
