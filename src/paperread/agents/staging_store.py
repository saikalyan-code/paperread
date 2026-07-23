from __future__ import annotations

import hashlib
import json
from pathlib import Path

from paperread.agents.staging_schemas import (
    REPORT_SECTION_IDS,
    StagingItem,
    normalize_text_for_hash,
)
from paperread.storage.files import file_storage


def staging_dir(paper_id: str) -> Path:
    path = file_storage.artifact_dir(paper_id) / "staging"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(paper_id: str, section_id: str) -> Path:
    return staging_dir(paper_id) / f"{section_id}.jsonl"


def _existing_hashes(paper_id: str, section_id: str) -> set[str]:
    path = _path(paper_id, section_id)
    if not path.is_file():
        return set()
    hashes: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            t = data.get("text", "")
            if t:
                hashes.add(hashlib.sha256(normalize_text_for_hash(t).encode()).hexdigest())
        except json.JSONDecodeError:
            continue
    return hashes


def clear_staging(paper_id: str) -> None:
    d = staging_dir(paper_id)
    if not d.is_dir():
        return
    for f in d.glob("*.jsonl"):
        f.unlink()
    try:
        d.rmdir()
    except OSError:
        pass


def append_items(paper_id: str, section_id: str, items: list[StagingItem]) -> tuple[int, int]:
    path = _path(paper_id, section_id)
    seen = _existing_hashes(paper_id, section_id)
    appended = 0
    skipped = 0
    with path.open("a", encoding="utf-8") as fh:
        for item in items:
            h = hashlib.sha256(normalize_text_for_hash(item.text).encode()).hexdigest()
            if h in seen:
                skipped += 1
                continue
            seen.add(h)
            fh.write(item.model_dump_json() + "\n")
            appended += 1
    return appended, skipped


def read_items(paper_id: str, section_id: str, *, limit: int = 30) -> list[StagingItem]:
    path = _path(paper_id, section_id)
    if not path.is_file():
        return []
    out: list[StagingItem] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(StagingItem.model_validate_json(line))
        except ValueError:
            continue
        if len(out) >= limit:
            break
    return out


def list_counts(paper_id: str) -> dict[str, int]:
    counts: dict[str, int] = {sid: 0 for sid in sorted(REPORT_SECTION_IDS)}
    d = staging_dir(paper_id)
    if not d.is_dir():
        return counts
    for sid in REPORT_SECTION_IDS:
        path = d / f"{sid}.jsonl"
        if path.is_file():
            counts[sid] = sum(1 for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())
    return counts


def format_staged_bullets(paper_id: str, section_id: str) -> str:
    items = read_items(paper_id, section_id, limit=200)
    lines: list[str] = []
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. [{item.kind}] (p.{item.page}) {item.text}")
    return "\n".join(lines)
