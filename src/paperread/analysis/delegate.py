from __future__ import annotations

import logging

import httpx

from paperread.config import settings

logger = logging.getLogger(__name__)


class AnalysisDelegateError(Exception):
    pass


async def start_report_on_api(
    paper_id: str,
    requested_sections: list[str] | None = None,
) -> dict:
    base = settings.paperread_api_url.rstrip("/")
    url = f"{base}/papers/{paper_id}/analyze"
    params: dict[str, str] = {}
    if requested_sections:
        params["sections"] = ",".join(requested_sections)

    timeout = httpx.Timeout(60.0, connect=15.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, params=params or None)
    except httpx.HTTPError as exc:
        raise AnalysisDelegateError(f"PaperRead analyze request failed: {exc}") from exc

    if response.status_code != 200:
        detail = (response.text or "")[:500]
        raise AnalysisDelegateError(f"PaperRead analyze HTTP {response.status_code}: {detail}")

    return response.json()
