from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote_plus

import httpx

from paperread.config import settings

logger = logging.getLogger(__name__)


def search_web(query: str, *, max_results: int = 5) -> list[dict[str, Any]]:
    """Lightweight web search for reading-note opinions (DuckDuckGo lite HTML)."""
    if not settings.reading_note_web_search or not query.strip():
        return []
    max_results = max(1, min(max_results, 8))
    url = f"https://lite.duckduckgo.com/lite/?q={quote_plus(query.strip())}"
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "PaperRead/0.1 (research digest)"})
            resp.raise_for_status()
            html = resp.text
    except Exception as exc:
        logger.warning("Web search failed for %r: %s", query[:80], exc)
        return []

    hits: list[dict[str, Any]] = []
    for match in re.finditer(
        r'class="result-link"[^>]*href="([^"]+)"[^>]*>([^<]+)</a>',
        html,
        re.I,
    ):
        link, title = match.group(1), re.sub(r"\s+", " ", match.group(2)).strip()
        if not link.startswith("http"):
            continue
        if any(h.get("url") == link for h in hits):
            continue
        hits.append({"title": title, "url": link, "snippet": ""})
        if len(hits) >= max_results:
            break
    return hits


def format_search_hits_for_llm(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "(no web results)"
    lines = []
    for i, h in enumerate(hits, 1):
        lines.append(
            f"{i}. {h.get('title', '')}\n   URL: {h.get('url', '')}\n   {h.get('snippet', '')}"
        )
    return "\n".join(lines)
