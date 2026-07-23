from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from paperread.models.schemas import PaperDocument, ReportSection, ReportSectionId


class PaperAnalysisState(TypedDict, total=False):
    paper_id: str
    job_id: str
    document: PaperDocument
    report_sections: Annotated[dict[str, ReportSection], operator.or_]
    section_materials: dict[str, str]
    errors: Annotated[list[str], operator.add]
    requested_sections: list[str]


SECTION_TITLES: dict[ReportSectionId, str] = {
    ReportSectionId.INTRO: "Brief Introduction",
    ReportSectionId.LIT_REVIEW: "Prior Work Overview",
    ReportSectionId.RESEARCH_GAP: "Research Gap Addressed",
    ReportSectionId.METHOD: "Proposed Method / Solution",
    ReportSectionId.DATASETS: "Datasets Overview",
    ReportSectionId.EXPERIMENTS: "Experiments Overview",
    ReportSectionId.RESULTS: "Results and Evaluation Metrics",
    ReportSectionId.NEW_METRICS: "New Metrics and Benchmarks",
    ReportSectionId.CONCLUSION: "Conclusion Overview",
    ReportSectionId.LIMITATIONS: "Limitations and Open Issues",
}
