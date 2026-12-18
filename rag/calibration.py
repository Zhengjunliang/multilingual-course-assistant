"""The judge's calibration (#21): which answers of a baseline run are
labelled, and the sheet they are labelled on.

The rule is gold/README.md's, section "judge-answers.jsonl", committed before
any verdict: the run's base questions in the gold file's order, shuffled
under one seed, the first 10 giving their Italian row, the next 10 their
English row, the next 10 their Chinese row. The sheet holds each answer
beside its question and its reference answer, as the judge reads them, and
nothing the judge does not read: no question type, no excerpt, no verdict.

    uv run python -m rag.eval label-sheet --run-id <run_id>
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rag.formatcheck import uncited

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from rag.eval import FrozenAnswer

SEED = 20261207
LOCALES = ("it", "en", "zh")
PER_LOCALE = 10
LEVELS = ("perfect", "acceptable", "missing", "incorrect")


def judge_sample(questions: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The ids of the answers to label, from a run's `questions` block, whose
    order is the gold file's."""
    bases = list(dict.fromkeys(row["base"] for row in questions.values()))
    if len(bases) < PER_LOCALE * len(LOCALES):
        raise ValueError(f"{len(bases)} base questions, {PER_LOCALE * len(LOCALES)} needed")
    random.Random(SEED).shuffle(bases)  # noqa: S311 — reproducible sampling, not cryptography
    ids = [
        f"{base}-{locale}"
        for stratum, locale in enumerate(LOCALES)
        for base in bases[stratum * PER_LOCALE : (stratum + 1) * PER_LOCALE]
    ]
    missing = [answer_id for answer_id in ids if answer_id not in questions]
    if missing:
        raise ValueError(f"the run holds no answer for {', '.join(missing)}")
    return ids


def label_sheet(run_id: str, sample: Sequence[str], frozen: Sequence[FrozenAnswer]) -> str:
    by_id = {answer.id: answer for answer in frozen}
    parts = [
        f"# Label sheet: {run_id}\n",
        f"Give each answer one level, {', '.join(f'`{level}`' for level in LEVELS)}, "
        "as the judge gives it in rag/judge.py, and a note on why. When the reference "
        "answers the question, an answer that only declines is `missing`, by the rule of "
        "`DECLINE_SYSTEM_PROMPT`; every other answer takes its level by the definitions "
        "and rules of `CRAG_SYSTEM_PROMPT`. The answer reads as the judge reads it, "
        "without its `[n]` marks.\n",
    ]
    for number, answer_id in enumerate(sample, start=1):
        answer = by_id[answer_id]
        # A reference answer has headings of its own: a rule and a count mark
        # where each answer starts.
        parts.append(
            f"---\n\n## {number} / {len(sample)} · {answer_id}\n\n"
            f"**Question**\n\n{answer.question}\n\n"
            f"**Reference answer**\n\n{answer.reference.strip()}\n\n"
            f"**Answer**\n\n{uncited(answer.answer).strip()}\n\n"
            "label:\n\nnote:\n"
        )
    return "\n".join(parts)


def write_label_sheet(run_id: str) -> Path:
    """data/eval/<run_id>/label-sheet.md, outside git like the reference
    answers it quotes; a sheet already there may hold labels, and stays."""
    from rag.eval import load_run

    _, artefact, frozen = load_run(run_id)
    target = Path(artefact["answers"]["path"]).with_name("label-sheet.md")
    if target.exists():
        raise SystemExit(f"{target} exists and may hold labels: move it away to write it again")
    target.write_text(
        label_sheet(run_id, judge_sample(artefact["questions"]), frozen), encoding="utf-8"
    )
    return target
