from __future__ import annotations

from pathlib import Path

import httpx

from paperread.config import settings


class GrobidError(Exception):
    """GROBID request or response failure."""


def process_fulltext_document(pdf_path: Path) -> str:
    base = settings.grobid_url.rstrip("/")
    url = f"{base}/api/processFulltextDocument"
    timeout = httpx.Timeout(settings.grobid_timeout, connect=30.0)

    with pdf_path.open("rb") as handle:
        files = {"input": (pdf_path.name, handle, "application/pdf")}
        data = {
            "consolidateHeader": "1",
            "consolidateCitations": "1",
            "includeRawCitations": "1",
            "teiCoordinates": ["p", "head", "figure", "table"],
        }
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(url, files=files, data=data)
        except httpx.HTTPError as exc:
            raise GrobidError(f"GROBID request failed: {exc}") from exc

    if response.status_code != 200:
        snippet = (response.text or "")[:500]
        raise GrobidError(f"GROBID HTTP {response.status_code}: {snippet}")

    tei = response.text.strip()
    if not tei or "<TEI" not in tei:
        raise GrobidError("GROBID returned empty or non-TEI response")
    return tei
