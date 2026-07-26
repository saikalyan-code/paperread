from __future__ import annotations

import json
import re
from typing import Any

from paperread.llm.reading_note_prompts import (
    NOTE_DETAILS_SYSTEM,
    NOTE_OPINION_SYSTEM,
    SECTION_SUMMARY_WITH_INSIGHTS_SYSTEM,
)
from paperread.llm.web_search import format_search_hits_for_llm, search_web
from paperread.models.reading_notes_schemas import (
    PaperReadingNote,
    ReadingNoteOpinion,
    SectionInsightExtract,
    SimilarWorkLink,
)
from paperread.models.schemas import PaperDocument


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
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return {}


def _merge_insight_dict(data: dict[str, Any], section_title: str) -> SectionInsightExtract:
    gap_pts = [str(p).strip() for p in data.get("research_gap_points") or [] if str(p).strip()]
    fut_pts = [str(p).strip() for p in data.get("future_scope_points") or [] if str(p).strip()]
    return SectionInsightExtract(
        section_title=section_title,
        mentions_research_gap=bool(data.get("mentions_research_gap")) and bool(gap_pts),
        research_gap_points=gap_pts,
        mentions_future_scope=bool(data.get("mentions_future_scope")) and bool(fut_pts),
        future_scope_points=fut_pts,
    )


def summarize_section_with_insights(section_title: str, content: str) -> tuple[str, SectionInsightExtract]:
    from paperread.ingestion.section_summaries import _snippet_char_budget, chunk_section_text
    from paperread.llm.router import _fit_user_context, complete

    content = content.strip()
    if not content:
        return "", SectionInsightExtract(section_title=section_title)

    budget = _snippet_char_budget(SECTION_SUMMARY_WITH_INSIGHTS_SYSTEM, section_title)
    chunks = chunk_section_text(content, budget)
    body = chunks[0] if len(chunks) == 1 else "\n\n".join(chunks[:3])
    user = f"Section: {section_title}\n\n{body}"
    user = _fit_user_context(SECTION_SUMMARY_WITH_INSIGHTS_SYSTEM, user)
    raw = complete("section_summary", SECTION_SUMMARY_WITH_INSIGHTS_SYSTEM, user, temperature=0.2)
    data = _parse_json(raw)
    summary = str(data.get("summary") or "").strip()
    if not summary and raw and not raw.strip().startswith("{"):
        summary = raw.strip()
    insight = _merge_insight_dict(data, section_title)
    return summary, insight


def collect_bullets(document: PaperDocument) -> tuple[list[str], list[str]]:
    gap: list[str] = []
    fut: list[str] = []
    for item in document.section_insights:
        for p in item.research_gap_points:
            if p not in gap:
                gap.append(p)
        for p in item.future_scope_points:
            if p not in fut:
                fut.append(p)
    return gap, fut


def build_reading_note(document: PaperDocument) -> PaperReadingNote | None:
    gap_bullets, fut_bullets = collect_bullets(document)
    if not gap_bullets and not fut_bullets:
        return None

    from paperread.llm.router import complete

    title = document.title or document.filename
    details_user = (
        f"Paper: {title}\n\nResearch gap points:\n"
        + "\n".join(f"- {p}" for p in gap_bullets)
        + "\n\nFuture scope points:\n"
        + "\n".join(f"- {p}" for p in fut_bullets)
    )
    details_paragraph = complete(
        "reading_note",
        NOTE_DETAILS_SYSTEM,
        details_user,
        temperature=0.2,
    ).strip()

    gap_query = f"{title} research similar work"
    fut_query = f"{title} future work research directions"
    gap_hits = search_web(gap_query, max_results=5)
    fut_hits = search_web(fut_query, max_results=5)
    combined = gap_hits + [h for h in fut_hits if h.get("url") not in {x.get("url") for x in gap_hits}]

    opinion_user = (
        f"Paper title: {title}\n\n"
        f"Research gap bullets from paper:\n"
        + "\n".join(f"- {p}" for p in gap_bullets)
        + "\n\nFuture scope bullets from paper:\n"
        + "\n".join(f"- {p}" for p in fut_bullets)
        + "\n\nWeb search results:\n"
        + format_search_hits_for_llm(combined[:8])
    )
    opinion_raw = complete("reading_note", NOTE_OPINION_SYSTEM, opinion_user, temperature=0.3)
    od = _parse_json(opinion_raw)
    similar: list[SimilarWorkLink] = []
    for item in od.get("similar_work") or []:
        if not isinstance(item, dict):
            continue
        t, u = str(item.get("title") or "").strip(), str(item.get("url") or "").strip()
        if t and u.startswith("http"):
            similar.append(SimilarWorkLink(title=t, url=u))
        if len(similar) >= 3:
            break

    opinion = ReadingNoteOpinion(
        research_gap_comment=str(od.get("research_gap_comment") or "").strip(),
        similar_work=similar,
        future_scope_comment=str(od.get("future_scope_comment") or "").strip(),
    )

    return PaperReadingNote(
        details_paragraph=details_paragraph,
        opinion=opinion,
        research_gap_bullets=gap_bullets,
        future_scope_bullets=fut_bullets,
    )


def reading_note_markdown(note: PaperReadingNote | None) -> str:
    if not note or not note.details_paragraph.strip():
        return ""
    lines = ["## NOTE", "", note.details_paragraph.strip(), "", "### Opinion", ""]
    if note.opinion.research_gap_comment:
        lines.append("**Research gap**")
        lines.append("")
        lines.append(note.opinion.research_gap_comment.strip())
        lines.append("")
    if note.opinion.similar_work:
        lines.append("**Similar work (web)**")
        lines.append("")
        for link in note.opinion.similar_work[:3]:
            lines.append(f"- [{link.title}]({link.url})")
        lines.append("")
    elif note.opinion.research_gap_comment:
        lines.append("**Similar work (web)**")
        lines.append("")
        lines.append("_None identified._")
        lines.append("")
    if note.opinion.future_scope_comment:
        lines.append("**Future scope**")
        lines.append("")
        lines.append(note.opinion.future_scope_comment.strip())
        lines.append("")
    return "\n".join(lines).strip()
