from __future__ import annotations

import json
from typing import Any

from paperread.agents.staging_schemas import (
    ListStagingResult,
    ReadStagingArgs,
    ReadStagingResult,
    SectionCount,
    StagingItem,
    ToolCall,
    WriteStagingArgs,
    WriteStagingResult,
)
from paperread.agents import staging_store


class StagingToolRunner:
    def __init__(self, paper_id: str) -> None:
        self.paper_id = paper_id

    def list_staging(self) -> ListStagingResult:
        counts = staging_store.list_counts(self.paper_id)
        sections = [SectionCount(id=sid, count=counts[sid]) for sid in sorted(counts)]
        return ListStagingResult(sections=sections)

    def read_staging(self, args: ReadStagingArgs) -> ReadStagingResult:
        items = staging_store.read_items(self.paper_id, args.section_id, limit=args.limit)
        return ReadStagingResult(section_id=args.section_id, items=items)

    def write_staging(self, args: WriteStagingArgs) -> WriteStagingResult:
        appended, skipped = staging_store.append_items(self.paper_id, args.section_id, args.items)
        return WriteStagingResult(
            section_id=args.section_id,
            appended=appended,
            skipped_duplicate=skipped,
        )

    def execute(self, call: ToolCall) -> dict[str, Any]:
        name = call.name
        raw = call.arguments
        if name == "list_staging":
            return self.list_staging().model_dump()
        if name == "read_staging":
            return self.read_staging(ReadStagingArgs.model_validate(raw)).model_dump()
        if name == "write_staging":
            return self.write_staging(WriteStagingArgs.model_validate(raw)).model_dump()
        raise ValueError(f"unknown tool: {name}")

    def execute_all(self, calls: list[ToolCall]) -> list[dict[str, Any]]:
        return [self.execute(c) for c in calls]
