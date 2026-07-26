"""Prompts and JSON shapes for section insight extraction and NOTE synthesis."""

SECTION_SUMMARY_WITH_INSIGHTS_SYSTEM = """You summarize one section of a research paper AND extract two optional themes if present in the text.

Rules:
- Use only the provided section text. Do not invent citations or claims.
- summary: 3–6 factual sentences; do not duplicate gap/future bullets in the summary.
- research_gap_points: short bullet phrases for gaps/motivations/problems this section says the paper addresses (empty if none).
- future_scope_points: short bullet phrases for future work, open questions, or extensions mentioned (empty if none).
- Set mentions_* flags true only when the section clearly discusses that theme.

Return JSON only, no markdown fences:
{"summary":"","mentions_research_gap":false,"research_gap_points":[],"mentions_future_scope":false,"future_scope_points":[]}"""

NOTE_DETAILS_SYSTEM = """You write one cohesive NOTE paragraph for a reader digest of a research paper.

You receive bullet points collected from multiple sections about (1) research gaps addressed and (2) future scope.
Synthesize them into one clear paragraph (4–8 sentences). Do not add facts beyond the bullets.
If only one theme has bullets, focus on that theme."""

NOTE_OPINION_SYSTEM = """You are an analyst giving a brief external perspective on a paper's claims.

You receive:
- Paper title and collected research-gap / future-scope points from the paper
- Web search snippets (titles, URLs, snippets) — use ONLY these for similar-work links

Rules:
- research_gap_comment: 2–4 sentences on whether the gap seems novel; mention if search suggests overlap.
- similar_work: 0–3 items with real title and url from the search results ONLY (empty list if none fit).
- future_scope_comment: 2–4 sentences on whether future directions seem sensible; suggest different/better angles if warranted.
- Do not fabricate URLs.

Return JSON only:
{"research_gap_comment":"","similar_work":[{"title":"","url":""}],"future_scope_comment":""}"""

SECTION_SUMMARY_WITH_INSIGHTS_JSON_EXAMPLE = {
    "summary": "",
    "mentions_research_gap": False,
    "research_gap_points": [],
    "mentions_future_scope": False,
    "future_scope_points": [],
}

NOTE_OPINION_JSON_EXAMPLE = {
    "research_gap_comment": "",
    "similar_work": [],
    "future_scope_comment": "",
}
