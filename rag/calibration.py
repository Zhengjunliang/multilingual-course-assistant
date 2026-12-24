"""The judge's calibration (#21): which answers of a baseline run are
labelled, the sheet they are labelled on, and the judge's agreement with the
labels.

The rule is gold/README.md's, section "judge-answers.jsonl", committed before
any verdict: the run's base questions in the gold file's order, shuffled
under one seed, the first 10 giving their Italian row, the next 10 their
English row, the next 10 their Chinese row. The sheet holds each answer
beside its question and its reference answer, as the judge reads them, and
nothing the judge does not read: no question type, no excerpt, no verdict.

The agreement is read from the run's artefact and the labels alone, both in
git: the count; Krippendorff's alpha, which corrects it for chance and weighs a
disagreement by how far apart the two levels are; and which of the two is the
more generous, how many times.

    uv run python -m rag.eval label-sheet --run-id <run_id>
    uv run python -m rag.eval measure-judge gold/judge-answers.jsonl
"""

from __future__ import annotations

import random
from collections import Counter
from itertools import permutations
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict

from rag.eval import CRAG_SCORES, Verdict, git, load_artefact, load_run
from rag.formatcheck import uncited

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from rag.eval import FrozenAnswer

SEED = 20261207
LOCALES = ("it", "en", "zh")
PER_LOCALE = 10
# From the best to the worst: a level's place is its rank.
LEVELS: tuple[Verdict, ...] = tuple(CRAG_SCORES)


class LabelledAnswer(BaseModel):
    """One line of gold/judge-answers.jsonl (schema owned by gold/README.md)."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    id: str
    label: Verdict
    note: str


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
    _, artefact, frozen = load_run(run_id)
    target = Path(artefact["answers"]["path"]).with_name("label-sheet.md")
    if target.exists():
        raise SystemExit(f"{target} exists and may hold labels: move it away to write it again")
    target.write_text(
        label_sheet(run_id, judge_sample(artefact["questions"]), frozen), encoding="utf-8"
    )
    return target


def ordinal(margins: Sequence[float], one: int, other: int) -> float:
    """Krippendorff's ordinal difference: the ratings that lie between two
    ranks, those at either end counted by half, squared."""
    low, high = sorted((one, other))
    return (sum(margins[low : high + 1]) - (margins[low] + margins[high]) / 2) ** 2


def alpha(
    units: Iterable[Sequence[int]],
    ranks: int,
    difference: Callable[[Sequence[float], int, int], float] = ordinal,
) -> float | None:
    """Krippendorff's alpha from the coincidences of the ratings each unit was
    given, from 0 to `ranks` - 1 (Krippendorff, *Computing Krippendorff's
    Alpha-Reliability*, 2011). A unit rated once is compared with nothing;
    None when every rating is the same, since no disagreement is expected."""
    coincidences = [[0.0] * ranks for _ in range(ranks)]
    for ratings in units:
        for one, other in permutations(ratings, 2):
            coincidences[one][other] += 1 / (len(ratings) - 1)
    margins = [sum(row) for row in coincidences]
    observed = expected = 0.0
    for one in range(ranks):
        for other in range(ranks):
            weight = difference(margins, one, other)
            observed += coincidences[one][other] * weight
            expected += margins[one] * margins[other] * weight
    return 1 - (sum(margins) - 1) * observed / expected if expected else None


def measure_judge(labels_path: Path) -> None:
    """Print each label against the judge's verdict, then their agreement. An
    answer the judge failed to grade is listed, and counts on neither side."""
    labelled = [
        LabelledAnswer.model_validate_json(line)
        for line in labels_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    run_ids = {row.run_id for row in labelled}
    if len(run_ids) != 1:
        raise SystemExit(f"{labels_path} labels the answers of {len(run_ids)} runs, not of one")
    commit = git("log", "-1", "--format=%h", "--", labels_path.as_posix())
    if not commit or git("status", "--porcelain", "--", labels_path.as_posix()):
        raise SystemExit(f"{labels_path} is not committed as it stands: labels are frozen first")
    path, artefact = load_artefact(run_ids.pop())
    questions = artefact["questions"]
    if sorted(row.id for row in labelled) != sorted(judge_sample(questions)):
        raise SystemExit(f"{labels_path} does not label the answers drawn from {path}")
    if any("verdict" not in questions[row.id] for row in labelled):
        raise SystemExit(f"{path} holds no verdicts: judge the run first")

    pairs: list[tuple[int, int]] = []
    failed: list[str] = []
    for row in labelled:
        verdict = questions[row.id]["verdict"]
        if verdict == "failed":
            failed.append(row.id)
        else:
            pairs.append((LEVELS.index(row.label), LEVELS.index(verdict)))
        note = "" if verdict == row.label else f" [{row.note}]"
        print(f"{row.id} {row.label} -> {verdict}{note}")

    counts = Counter(pairs)
    ranks = range(len(LEVELS))
    table = [[counts[label, verdict] for verdict in ranks] for label in ranks]
    table.append([sum(column) for column in zip(*table, strict=True)])
    print("".join(f"{name:>12}" for name in ("label", *LEVELS, "all")))
    for name, cells in zip((*LEVELS, "all"), table, strict=True):
        print("".join(f"{cell:>12}" for cell in (name, *cells, sum(cells))))

    generous = sum(verdict < label for label, verdict in pairs)
    severe = sum(verdict > label for label, verdict in pairs)
    print(f"the judge is more generous: {generous}, more severe: {severe}")
    # CRAG's automatic score has three levels, perfect and acceptable as one.
    merged = [(max(label - 1, 0), max(verdict - 1, 0)) for label, verdict in pairs]
    same = sum(label == verdict for label, verdict in merged)
    for name, value in (
        ("four levels", alpha(pairs, len(LEVELS))),
        ("three levels", alpha(merged, len(LEVELS) - 1)),
    ):
        print(f"alpha, ordinal, {name}: {'undefined' if value is None else f'{value:.3f}'}")
    print(f"failed: {', '.join(failed) or 'none'}")
    print(f"labels: {labels_path.as_posix()}, commit {commit}")
    print(f"agreement, perfect and acceptable as one: {same}/{len(pairs)}")
    print(f"agreement: {len(pairs) - generous - severe}/{len(pairs)}")
