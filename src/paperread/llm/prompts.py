_NO_CITATIONS = """\
Output plain prose only — do not include any citation or reference markers. Forbidden examples: bracket numbers ([1], [12]), parenthetical author–year ((Smith et al., 2019), (Delvin et al. 2019)), superscript cite marks, and trailing "Author et al. YEAR" used as a citation tag. Name prior work by topic, approach, or finding instead of bibliographic form."""


def _section_prompt(body: str) -> str:
    return body.strip() + "\n\n" + _NO_CITATIONS


SECTION_PROMPTS: dict[str, str] = {
    "intro_summary": _section_prompt("""You are a research paper analyst. Write a brief, clear introduction summary (150-300 words).
Cover: problem domain, motivation, and what the paper proposes at a high level.
Use only information from the provided text. Do not invent claims."""),

    "lit_review_overview": _section_prompt("""You are a research paper analyst. Write an overview of prior relevant work (250-450 words).

The paper discusses earlier studies in its introduction, background, literature review, and/or methods sections.
Summarize ONLY the prior work that the authors actually refer to in those sections — do not review every entry
in the bibliography.

For each prior study mentioned, briefly explain: what problem it addressed, its key approach or finding, and
how the authors use it to motivate or position their work. Group related studies thematically where it helps.

Use only information from the provided section excerpts and matched references. If the authors describe a study
without enough detail, say so rather than inventing specifics."""),

    "research_gap": _section_prompt("""Identify the research gap this paper addresses (150-300 words).
Explain: what prior work lacked, why the gap matters, and how the paper positions itself against existing approaches.
Ground every claim in the provided sections."""),

    "method_explain": _section_prompt("""Explain the proposed method/solution step by step (300-600 words).
For each equation provided, explain: what it computes, meaning of key symbols, and how it fits in the pipeline.
Use numbered steps. Include mathematical detail when equations are present."""),

    "datasets_overview": _section_prompt("""Summarize all datasets used in the study (150-300 words).
For each dataset: name, brief description, size/scope if mentioned, and role in experiments."""),

    "experiments_overview": _section_prompt("""Summarize all experiments conducted (150-300 words).
Include: baselines compared, ablations, hyperparameter settings, and evaluation protocol if mentioned."""),

    "results_overview": _section_prompt("""You synthesize empirical results from structured fact lists gathered across the paper.
Always include a "Key numbers" subsection with bullets: metric, reported value (with units), dataset/task, and baseline/comparison when known.
Follow with a narrative (200-400 words) explaining main findings. Every number in the narrative must appear in the fact lists.
If fact lists are sparse, state what was and was not reported — do not invent metrics."""),

    "new_metrics": _section_prompt("""Analyze whether the paper introduces new metrics or benchmark data.
If yes: explain each metric/benchmark in detail — definition, motivation, how computed, and why introduced.
If none found, state that clearly and explain which standard metrics were used instead."""),

    "conclusion_summary": _section_prompt("""Write a brief conclusion summary (100-200 words) covering main findings and stated contributions."""),

    "limitations_critique": _section_prompt("""You are a critical peer reviewer. Analyze limitations beyond what authors state (300-500 words).
Cover: unstated assumptions, missing baselines, dataset leakage risks, evaluation gaps, reproducibility issues,
generalization concerns, and ethical/societal issues if relevant.
Also summarize the authors' own stated limitations. Be constructive but rigorous."""),
}
