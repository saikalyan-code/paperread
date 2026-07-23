from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

REPORT_SECTION_IDS = frozenset("abcdefghij")
STAGING_KINDS = frozenset(
    {
        "fact",
        "claim",
        "method_step",
        "dataset",
        "protocol",
        "baseline",
        "prior_work",
        "gap",
        "metric_def",
        "limitation",
        "finding",
        "motivation",
    }
)
MAX_STAGING_TEXT_LEN = 800


def validate_section_id(section_id: str) -> str:
    sid = section_id.strip().lower()
    if sid not in REPORT_SECTION_IDS:
        raise ValueError(f"invalid section_id: {section_id}")
    return sid


def normalize_text_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


class StagingItem(BaseModel):
    para_id: str
    page: int = Field(ge=1)
    batch_id: int = Field(ge=0)
    text: str
    kind: str = "claim"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    @field_validator("kind")
    @classmethod
    def _kind_ok(cls, v: str) -> str:
        if v not in STAGING_KINDS:
            return "claim"
        return v

    @field_validator("text")
    @classmethod
    def _text_ok(cls, v: str) -> str:
        t = v.strip()
        if not t:
            raise ValueError("empty text")
        if len(t) > MAX_STAGING_TEXT_LEN:
            return t[:MAX_STAGING_TEXT_LEN]
        return t


class WriteStagingArgs(BaseModel):
    section_id: str
    items: list[StagingItem]

    @field_validator("section_id")
    @classmethod
    def _sid(cls, v: str) -> str:
        return validate_section_id(v)


class ReadStagingArgs(BaseModel):
    section_id: str
    limit: int = Field(default=30, ge=1, le=50)

    @field_validator("section_id")
    @classmethod
    def _sid(cls, v: str) -> str:
        return validate_section_id(v)


class SectionCount(BaseModel):
    id: str
    count: int


class ListStagingResult(BaseModel):
    sections: list[SectionCount]


class ReadStagingResult(BaseModel):
    section_id: str
    items: list[StagingItem]


class WriteStagingResult(BaseModel):
    section_id: str
    appended: int
    skipped_duplicate: int


class ToolCall(BaseModel):
    name: Literal["list_staging", "read_staging", "write_staging"]
    arguments: dict[str, Any]


class StagingAgentFallbackResponse(BaseModel):
    done: bool = True
    tool_calls: list[ToolCall] = Field(default_factory=list)
    notes: str = ""


class StagingEvalResponse(BaseModel):
    complete: bool
    weak_sections: list[str] = Field(default_factory=list)
    retry_hint: str = ""
    section_notes: dict[str, str] = Field(default_factory=dict)

    @field_validator("weak_sections")
    @classmethod
    def _weak(cls, v: list[str]) -> list[str]:
        return [validate_section_id(s) for s in v if s.strip().lower() in REPORT_SECTION_IDS]
