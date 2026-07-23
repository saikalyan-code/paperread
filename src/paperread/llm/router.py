from __future__ import annotations

import os
from typing import Literal

import litellm

from paperread.config import settings

TaskTier = Literal["light", "heavy"]

HEAVY_TASKS = {
    "lit_review",
    "research_gap",
    "method_explain",
    "limitations_critique",
    "new_metrics",
    "results_section_extract",
    "results_section_eval",
}


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 3)


def _truncate_to_token_budget(text: str, token_budget: int) -> str:
    if token_budget <= 0:
        return ""
    max_chars = token_budget * 3
    if len(text) <= max_chars:
        return text
    head = int(max_chars * 0.85)
    tail = max_chars - head - 30
    if tail <= 0:
        return text[:max_chars]
    return f"{text[:head]}\n\n[... truncated ...]\n\n{text[-tail:]}"


def _fit_user_context(system: str, user: str) -> str:
    reserved = (
        settings.llm_max_output_tokens
        + _estimate_tokens(system)
        + 64  # message framing / tool overhead
    )
    input_budget = settings.llm_max_context_tokens - reserved
    return _truncate_to_token_budget(user, max(256, input_budget))


def _configure_env() -> None:
    if settings.llama_cpp_api_base:
        base = settings.llama_cpp_api_base.rstrip("/")
        os.environ.setdefault("OPENAI_API_BASE", base)
        key = settings.llama_cpp_api_key or settings.openai_api_key or "EMPTY"
        os.environ.setdefault("OPENAI_API_KEY", key)
    elif settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)

    if settings.openrouter_api_key:
        os.environ.setdefault("OPENROUTER_API_KEY", settings.openrouter_api_key)


def get_model_for_task(task: str) -> str:
    tier: TaskTier = "heavy" if task in HEAVY_TASKS else "light"
    return settings.llm_heavy_model if tier == "heavy" else settings.llm_light_model


def complete(task: str, system: str, user: str, *, temperature: float = 0.2) -> str:
    _configure_env()
    model = get_model_for_task(task)
    user = _fit_user_context(system, user)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        response = litellm.completion(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=settings.llm_max_output_tokens,
        )
        return response.choices[0].message.content or ""
    except Exception as exc:
        if settings.llm_fallback_to_heavy and model != settings.llm_heavy_model:
            response = litellm.completion(
                model=settings.llm_heavy_model,
                messages=messages,
                temperature=temperature,
                max_tokens=settings.llm_max_output_tokens,
            )
            return response.choices[0].message.content or ""
        return f"[LLM unavailable for task {task}: {exc}]\n\nProvide analysis manually from source text."
