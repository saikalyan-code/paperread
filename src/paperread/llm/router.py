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
}


def _configure_env() -> None:
    # vLLM uses OpenAI-compatible API
    if settings.vllm_api_base:
        os.environ.setdefault("OPENAI_API_BASE", settings.vllm_api_base.rstrip("/"))
        key = settings.vllm_api_key or settings.openai_api_key or "EMPTY"
        os.environ.setdefault("OPENAI_API_KEY", key)
    elif settings.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", settings.openai_api_key)

    if settings.ollama_base_url:
        os.environ.setdefault("OLLAMA_API_BASE", settings.ollama_base_url)
    if settings.openrouter_api_key:
        os.environ.setdefault("OPENROUTER_API_KEY", settings.openrouter_api_key)


def get_model_for_task(task: str) -> str:
    tier: TaskTier = "heavy" if task in HEAVY_TASKS else "light"
    return settings.llm_heavy_model if tier == "heavy" else settings.llm_light_model


def complete(task: str, system: str, user: str, *, temperature: float = 0.2) -> str:
    _configure_env()
    model = get_model_for_task(task)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        response = litellm.completion(model=model, messages=messages, temperature=temperature)
        return response.choices[0].message.content or ""
    except Exception as exc:
        if settings.llm_fallback_to_heavy and model != settings.llm_heavy_model:
            response = litellm.completion(
                model=settings.llm_heavy_model,
                messages=messages,
                temperature=temperature,
            )
            return response.choices[0].message.content or ""
        return f"[LLM unavailable for task {task}: {exc}]\n\nProvide analysis manually from source text."
