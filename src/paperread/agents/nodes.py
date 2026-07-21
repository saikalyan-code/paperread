from __future__ import annotations

from paperread.agents.state import PaperAnalysisState, SECTION_TITLES
from paperread.ingestion.reference_extractor import format_cited_references, references_cited_in_sections
from paperread.ingestion.section_mapper import get_section_text
from paperread.llm.prompts import SECTION_PROMPTS
from paperread.llm.router import complete
from paperread.models.schemas import ReportSection, ReportSectionId


def _section_text(document, *names: str) -> str:
    return get_section_text(document.sections, *names)


def _make_section(section_id: ReportSectionId, content: str, assets: list[str] | None = None) -> ReportSection:
    return ReportSection(
        section_id=section_id,
        title=SECTION_TITLES[section_id],
        content=content.strip(),
        assets=assets or [],
    )


def node_intro(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "abstract", "introduction") or doc.markdown[:4000]
    content = complete("intro_summary", SECTION_PROMPTS["intro_summary"], context)
    return {"report_sections": {ReportSectionId.INTRO.value: _make_section(ReportSectionId.INTRO, content)}}


def node_lit_review(state: PaperAnalysisState) -> dict:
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
    doc = state["document"]
    context = _section_text(doc, "introduction", "related_work", "discussion") or doc.markdown[:6000]
    content = complete("research_gap", SECTION_PROMPTS["research_gap"], context)
    return {"report_sections": {ReportSectionId.RESEARCH_GAP.value: _make_section(ReportSectionId.RESEARCH_GAP, content)}}


def node_method(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    methods = _section_text(doc, "methods") or doc.markdown[:8000]
    eq_text = "\n\n".join(
        f"Equation ({e.number or e.id}): {e.latex_or_text}\nContext: {e.context}" for e in doc.equations[:20]
    )
    context = methods + "\n\n--- Equations ---\n" + eq_text
    content = complete("method_explain", SECTION_PROMPTS["method_explain"], context)
    return {
        "report_sections": {
            ReportSectionId.METHOD.value: _make_section(ReportSectionId.METHOD, content)
        }
    }


def node_datasets(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "methods", "experiments", "datasets") or doc.full_text[:6000]
    content = complete("datasets_overview", SECTION_PROMPTS["datasets_overview"], context)
    return {
        "report_sections": {
            ReportSectionId.DATASETS.value: _make_section(ReportSectionId.DATASETS, content)
        }
    }


def node_experiments(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "experiments", "methods") or doc.full_text[:6000]
    content = complete("experiments_overview", SECTION_PROMPTS["experiments_overview"], context)
    return {"report_sections": {ReportSectionId.EXPERIMENTS.value: _make_section(ReportSectionId.EXPERIMENTS, content)}}


def node_results(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "results", "experiments") or doc.full_text[:6000]
    content = complete("results_overview", SECTION_PROMPTS["results_overview"], context)
    return {
        "report_sections": {
            ReportSectionId.RESULTS.value: _make_section(ReportSectionId.RESULTS, content)
        }
    }


def node_new_metrics(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "results", "methods", "experiments") or doc.full_text[:6000]
    content = complete("new_metrics", SECTION_PROMPTS["new_metrics"], context)
    return {"report_sections": {ReportSectionId.NEW_METRICS.value: _make_section(ReportSectionId.NEW_METRICS, content)}}


def node_conclusion(state: PaperAnalysisState) -> dict:
    doc = state["document"]
    context = _section_text(doc, "conclusion", "discussion") or doc.full_text[:4000]
    content = complete("conclusion_summary", SECTION_PROMPTS["conclusion_summary"], context)
    return {"report_sections": {ReportSectionId.CONCLUSION.value: _make_section(ReportSectionId.CONCLUSION, content)}}


def node_limitations(state: PaperAnalysisState) -> dict:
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
