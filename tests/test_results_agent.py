from __future__ import annotations

from unittest.mock import patch

from paperread.agents.results_agent import MAX_RESULT_AGENT_LOOPS, run_results_agent
from paperread.models.schemas import PaperDocument, Section


def test_agent_two_loops_retries_incomplete_section():
    doc = PaperDocument(
        paper_id="p1",
        filename="x.pdf",
        sections=[
            Section(
                title="Main Results",
                canonical="results",
                content="Accuracy 95.2% on CIFAR-10 versus 90.0% for the baseline ResNet-50 model.",
                page_start=3,
            ),
        ],
    )
    calls: list[str] = []

    def fake_complete(task: str, system: str, user: str, *, temperature: float = 0.2) -> str:
        calls.append(task)
        if task == "results_section_extract":
            if "Focus on gaps" in user:
                return '{"facts": [{"metric": "accuracy", "value": "95.2%", "dataset_or_task": "CIFAR-10"}], "notes": ""}'
            return '{"facts": [], "notes": "missed"}'
        if task == "results_section_eval":
            if '"facts": []' in user or "missed" in user:
                return '{"complete": false, "missing": "95.2% accuracy", "retry_focus": "CIFAR-10 accuracy"}'
            return '{"complete": true, "missing": "", "retry_focus": ""}'
        if task == "results_overview":
            return "Key numbers\n- 95.2% on CIFAR-10\n\nNarrative here."
        return ""

    with patch("paperread.agents.results_agent.complete", side_effect=fake_complete):
        out = run_results_agent(doc)

    assert "95.2%" in out
    extract_calls = [c for c in calls if c == "results_section_extract"]
    assert len(extract_calls) == MAX_RESULT_AGENT_LOOPS
    assert calls[-1] == "results_overview"
