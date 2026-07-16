from __future__ import annotations

import re

from paperread.models.schemas import Equation, TextBlock

EQUATION_PATTERNS = [
    re.compile(r"\((\d+)\)\s*$"),
    re.compile(r"^Equation\s+(\d+)", re.I),
    re.compile(r"^\s*\\begin\{equation\}"),
]


def extract_equations(blocks: list[TextBlock]) -> list[Equation]:
    equations: list[Equation] = []
    eq_idx = 1

    for i, block in enumerate(blocks):
        text = block.text.strip()
        if not text:
            continue

        number = _detect_equation_number(text)
        has_math = _looks_like_math(text)

        if number or has_math:
            context_parts = []
            for j in range(max(0, i - 2), min(len(blocks), i + 3)):
                if j != i:
                    context_parts.append(blocks[j].text)
            equations.append(
                Equation(
                    id=f"eq_{eq_idx}",
                    number=number,
                    latex_or_text=text,
                    context="\n".join(context_parts),
                    page=block.page,
                    is_image=False,
                )
            )
            eq_idx += 1

    return equations


def _detect_equation_number(text: str) -> str | None:
    for pattern in EQUATION_PATTERNS:
        match = pattern.search(text)
        if match and match.lastindex:
            return match.group(1)
    return None


def _looks_like_math(text: str) -> bool:
    if len(text) > 500:
        return False
    indicators = ["=", "∑", "∫", "√", "α", "β", "γ", "θ", "λ", "μ", "σ", "π"]
    if any(sym in text for sym in indicators):
        return True
    if re.search(r"\\[a-zA-Z]+", text):
        return True
    if re.search(r"\b[Ll]oss\b|\barg\s*min\b|\bmax\b.*\b", text):
        return True
    return False
