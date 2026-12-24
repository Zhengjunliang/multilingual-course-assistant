"""The cross-lingual gap: what the answers lose when a student asks in English
or Chinese what another asks in Italian.

The rows of a base question share one reference answer, so each question is
its own control: the gap is the mean, over the base questions, of the CRAG
score in the other language less the score in Italian. Its 95% interval is
the percentile bootstrap's, base questions drawn with replacement. A type
holds few questions, and its interval describes them more than it proves.

Italian pages answer most questions. English is also split by whether a page
in English answers the question, since only without one is the search
cross-lingual; no page is in Chinese.

    uv run python -m rag.eval report --run-id <run_id>
"""

from __future__ import annotations

import random
import re
from pathlib import Path
from statistics import fmean
from typing import TYPE_CHECKING, Any

from rag.eval import CRAG_SCORES, load_artefact
from rag.gold import load_gold

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

SEED = 20261207
RESAMPLES = 10_000

# The answer pages whose text is in English on the crawl of 2026-12-15. The
# address alone does not say it: under /en/, the node/ pages and the forms page
# hold Italian text, and the engineering site's English pages look like its others.
ENGLISH_PAGE = re.compile(
    r"www\.unifi\.it/en/(?!node/|.*/forms-and-certificates$)"
    r"|www\.ingegneria\.unifi\.it/(?:p|vp-|.*pageid=)(?:536|537|538|600)\b"
)


def interval(differences: Sequence[float]) -> tuple[float, float]:
    rng = random.Random(SEED)  # noqa: S311 — reproducible resampling, not cryptography
    means = sorted(fmean(rng.choices(differences, k=len(differences))) for _ in range(RESAMPLES))
    tail = RESAMPLES // 40
    return means[tail], means[-tail - 1]


def gap_line(name: str, pairs: Sequence[tuple[float, float]]) -> str:
    """One group of base questions, each a pair of scores, Italian first."""
    if not pairs:
        return f"{name:<20}{0:>4}"
    differences = [other - italian for italian, other in pairs]
    low, high = interval(differences)
    return (
        f"{name:<20}{len(pairs):>4}"
        f"{fmean(italian for italian, _ in pairs):>8.2f}{fmean(other for _, other in pairs):>8.2f}"
        f"{fmean(differences):>+8.2f}{f'[{low:+.2f}, {high:+.2f}]':>18}"
        f"{sum(d > 0 for d in differences):>8}{differences.count(0):>6}"
        f"{sum(d < 0 for d in differences):>7}"
    )


def report(run_id: str) -> None:
    path, artefact = load_artefact(run_id)
    questions: dict[str, dict[str, Any]] = artefact["questions"]
    if any(row["base"] is None or "verdict" not in row for row in questions.values()):
        raise SystemExit(f"{path} is not a judged run of a parallel set")
    scores = {
        (row["base"], row["locale"]): CRAG_SCORES.get(row["verdict"]) for row in questions.values()
    }
    types: dict[str, str] = {row["base"]: row["type"] for row in questions.values()}
    answerable = [base for base, name in types.items() if name != "out-of-scope"]
    in_english = {
        row.base
        for row in load_gold(Path(artefact["gold"]["path"]))
        if any(ENGLISH_PAGE.search(url) for url in row.urls)
    }

    def pairs(bases: Iterable[str], locale: str) -> list[tuple[float, float]]:
        """A question the judge failed to grade in either language has no pair."""
        both = ((scores[base, "it"], scores[base, locale]) for base in bases)
        return [(it, other) for it, other in both if it is not None and other is not None]

    for locale in ("en", "zh"):
        groups = {"all": list(types)} | {
            name: [base for base in types if types[base] == name]
            for name in sorted(set(types.values()))
        }
        if locale == "en":
            groups["a page in English"] = [base for base in answerable if base in in_english]
            groups["no page in English"] = [base for base in answerable if base not in in_english]
        print(
            f"{f'it -> {locale}':<20}{'n':>4}{'it':>8}{locale:>8}{'gap':>8}"
            f"{'95% interval':>18}{'better':>8}{'same':>6}{'worse':>7}"
        )
        for name, bases in groups.items():
            print(gap_line(name, pairs(bases, locale)))
