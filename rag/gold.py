"""Retrieval smoke check against the gold set: hit@k per question.

A hit means some top-k chunk comes from the question's `source_file` and spans
its `page`. This is the M2 tuning signal (chunk size / top-k / prompt); the M3
evaluation, RAGAS and the retrieval metrics, is `rag/eval.py`, which scores a
hit through the same `first_hit_rank`. An out-of-scope question has no page to
hit and is left out of the rate.

`--routing` is a second, independent report over the same file: it scores the
router's collection choice against the gold `target` and runs no retrieval at
all — no encoders, no reranker, no index.

    uv run python -m rag.gold gold/smoke.jsonl
    uv run python -m rag.gold gold/smoke.jsonl --no-rerank --top-k 10
    uv run python -m rag.gold gold/campus.jsonl --routing
    uv run python -m rag.gold gold/campus.jsonl --routing --run-id gold-baseline
    uv run python -m rag.gold gold/campus-autogrow.jsonl --live on
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

from rag.agent import FALLBACK_REASON, collections_for, route
from rag.chunk import EditionKey
from rag.llm import trace
from rag.probe import configure_cli_logging
from rag.search import DEFAULT_RERANK_MODEL, TOP_K, build_reranker, payload_filter, search

if TYPE_CHECKING:
    from collections.abc import Sequence

    from rag.llm import Completer
    from rag.search import Hit

logger = logging.getLogger(__name__)

# The evaluation scope is every edition that holds course material within a
# student's default scope, searched together as that scope searches every
# course of a programme (docs/decisions.md, 2026-11-19). It is pinned, never
# the current edition: a switch must not move an M3 number (`#96`).
EVAL_SCOPE = (EditionKey("B028451", "2025-2026"), EditionKey("B024251", "2025-2026"))

Source = Literal["real", "faq", "written"]
QuestionType = Literal["fact", "procedure", "depends-on-student", "out-of-scope", "year-sensitive"]

PARALLEL_LOCALES = ("en", "it", "zh")
# What the three rows of one base question hold in common.
SHARED_FIELDS = ("source", "type", "target", "urls", "source_file", "page", "answer_ref")


class GoldQuestion(BaseModel):
    """One line of a gold question set (schema owned by gold/README.md)."""

    model_config = ConfigDict(frozen=True)

    id: str
    locale: str
    question: str
    # Campus questions score by URL and leave these at their defaults; the
    # defaults exist only for that row shape — a slides question without a real
    # source_file/page is a broken line and human review is the gate.
    source_file: str = ""
    page: int = 0
    answer_ref: str
    # Routing label for the agent's router: which collection should answer this.
    # Default keeps every existing slides line valid without rewriting the file.
    target: str = "slides"
    # Ground-truth pages for campus questions: a hit is any retrieved web chunk
    # whose url matches one of these (trailing-slash insensitive).
    urls: list[str] = Field(default_factory=list)
    # A row of a parallel set declares all three; a row of the earlier sets none.
    base: str | None = None
    source: Source | None = None
    type: QuestionType | None = None

    @property
    def answerable(self) -> bool:
        """No page of the corpus answers an out-of-scope question, so it has no
        hit to score: retrieval is measured on the others."""
        return self.type != "out-of-scope"


def parallel_errors(questions: Sequence[GoldQuestion]) -> list[str]:
    """What breaks the parallel form: a base question is three rows, one per
    locale, alike in everything but the wording, and an answerable one names
    where its answer is."""
    errors: list[str] = []
    groups: dict[str, list[GoldQuestion]] = {}
    for question in questions:
        declared = (question.base, question.source, question.type)
        if question.base is None or None in declared:
            if any(value is not None for value in declared):
                errors.append(f"{question.id}: base, source and type come together")
            continue
        if question.id != f"{question.base}-{question.locale}":
            errors.append(f"{question.id}: the id of a parallel row is <base>-<locale>")
        if question.answerable != bool(question.urls or question.source_file):
            errors.append(
                f"{question.id}: an answerable question names its page, an out-of-scope one none"
            )
        groups.setdefault(question.base, []).append(question)
    for base, rows in groups.items():
        locales = sorted(row.locale for row in rows)
        if locales != list(PARALLEL_LOCALES):
            errors.append(f"{base}: rows in {locales}, not one in each of {list(PARALLEL_LOCALES)}")
        errors.extend(
            f"{base}: its rows disagree on {name}"
            for name in SHARED_FIELDS
            if any(getattr(row, name) != getattr(rows[0], name) for row in rows[1:])
        )
    return errors


def load_gold(path: Path) -> list[GoldQuestion]:
    questions = [
        GoldQuestion.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    errors = parallel_errors(questions)
    if errors:
        raise ValueError(f"{path}: " + "; ".join(errors))
    return questions


def missing_answer_refs(questions: Sequence[GoldQuestion], root: Path) -> list[str]:
    """Reference answers live outside git (gold/README.md), so a dangling
    `answer_ref` passes every retrieval check silently — surface it instead."""
    return [q.id for q in questions if not (root / q.answer_ref).is_file()]


def first_hit_rank(question: GoldQuestion, hits: Sequence[Hit]) -> int | None:
    """The 1-based rank of the first hit that answers the question, None when
    none does. Slides questions score by (source_file, page); campus questions
    carry `urls` and score by URL match on web chunks. hit@k and MRR are both
    read from this rank, so the two share one success criterion."""
    if question.urls:
        wanted = {url.rstrip("/") for url in question.urls}
        matches = (
            hit.chunk.url is not None and hit.chunk.url.rstrip("/") in wanted for hit in hits
        )
    else:
        matches = (
            hit.chunk.source_file == question.source_file and question.page in hit.chunk.pages
            for hit in hits
        )
    return next((rank for rank, match in enumerate(matches, start=1) if match), None)


def is_hit(question: GoldQuestion, hits: Sequence[Hit]) -> bool:
    return first_hit_rank(question, hits) is not None


class RoutingRow(BaseModel):
    """One question's routing outcome under `--routing`."""

    model_config = ConfigDict(frozen=True)

    id: str
    gold_target: str
    routed_target: str
    exact: bool
    wide: bool
    fallback: bool


class RoutingReport(BaseModel):
    """Four counts side by side, because one rate cannot tell the failure modes
    apart: `exact` scores `both` against a specific gold target as a miss (the
    primary number), `wide` accepts any routed set that contains the gold
    target, and the `both`/`fallback` counts say how much of the gap is the 4B
    model hedging versus failing schema validation outright."""

    model_config = ConfigDict(frozen=True)

    rows: list[RoutingRow]
    exact: int
    wide: int
    both: int
    fallback: int


def routing_report(
    questions: Sequence[GoldQuestion], completer: Completer, *, run_id: str
) -> RoutingReport:
    """Route every question and score the choice. Pure report: the collections
    are scored as names, never opened. Each question is a trace of its own,
    under `run_id`, so one run's traces are found together."""
    rows: list[RoutingRow] = []
    for question in questions:
        with trace(
            "routing",
            metadata={"run_id": run_id, "question_id": question.id},
            input=question.question,
        ) as routing:
            decision = route(question.question, completer)
            routing.update(output=decision.model_dump())
        rows.append(
            RoutingRow(
                id=question.id,
                gold_target=question.target,
                routed_target=decision.target,
                exact=decision.target == question.target,
                wide=question.target in collections_for(decision),
                # Identity against the router's own constant, not a prefix: a
                # validated reply is free to explain itself with the word
                # "fallback" without being counted as a schema failure.
                fallback=decision.reason == FALLBACK_REASON,
            )
        )
    return RoutingReport(
        rows=rows,
        exact=sum(row.exact for row in rows),
        wide=sum(row.wide for row in rows),
        both=sum(row.routed_target == "both" for row in rows),
        fallback=sum(row.fallback for row in rows),
    )


def main(argv: list[str] | None = None) -> None:
    from rag.index import (
        COLLECTION,
        DEFAULT_DENSE_MODEL,
        add_qdrant_argument,
        build_dense_encoder,
        build_sparse_encoder,
        open_client,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold_file", type=Path)
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="leave out reranked hits below this score, keeping the best one, as the "
        "product does at RELEVANCE_CUTOFF; off by default, so hit@k scores the first k",
    )
    parser.add_argument("--no-rerank", action="store_true")
    add_qdrant_argument(parser)
    parser.add_argument("--dense-model", default=DEFAULT_DENSE_MODEL)
    parser.add_argument("--rerank-model", default=DEFAULT_RERANK_MODEL)
    # Eval reads the frozen crawl snapshot by default: a live increment written
    # between two runs would otherwise move a gate number, and the gates are the
    # thesis' regression evidence (the eval-isolation rule, docs/architecture.md).
    parser.add_argument("--ingest-source", choices=["crawl", "live"], default="crawl")
    parser.add_argument(
        "--snapshot",
        metavar="run_id",
        default=None,
        help="narrow web retrieval to a single ingest run",
    )
    parser.add_argument(
        "--live",
        choices=["off", "on"],
        default="off",
        help="'on' drops the web-source condition so retrieval also sees what "
        "the autogrow run wrote; 'off' keeps eval on the crawl snapshot",
    )
    parser.add_argument(
        "--routing",
        action="store_true",
        help="report-only: score the router's collection choice per question, "
        "without retrieving anything",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="the id the routing report's traces are filtered by in Langfuse; "
        "default: gold-<UTC timestamp>",
    )
    args = parser.parse_args(argv)

    configure_cli_logging()
    questions = load_gold(args.gold_file)
    dangling = missing_answer_refs(questions, Path())
    if dangling:
        logger.warning("answer_ref not on disk for: %s", ", ".join(dangling))

    if args.routing:
        # Short-circuit before any model is built: the retrieval stack costs
        # ~2.4GB of VRAM that the routing report has no use for.
        from config.env import env
        from rag.llm import build_completer

        overridden = [
            name
            for name in (
                "top_k",
                "min_score",
                "no_rerank",
                "qdrant",
                "dense_model",
                "rerank_model",
                "live",
            )
            if getattr(args, name) != parser.get_default(name)
        ]
        if overridden:
            logger.warning(
                "routing report is LLM-only; retrieval flags ignored: %s", ", ".join(overridden)
            )
        run_id = args.run_id or "gold-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        print(f"run_id: {run_id}")
        # Fixed seed: the run-twice-identical gate must not rest on greedy
        # decoding alone; recorded in docs/experiment-log.md, entry of 2026-08-24.
        report = routing_report(
            questions,
            build_completer(
                env.llm_base_url, env.llm_api_key, env.llm_model, temperature=0.0, seed=0
            ),
            run_id=run_id,
        )
        for row in report.rows:
            print(
                f"{row.id} {row.gold_target} -> {row.routed_target}"
                f"{' FALLBACK' if row.fallback else ''}"
            )
        total = len(report.rows)
        for label, count in (
            ("exact-hit", report.exact),
            ("wide-hit", report.wide),
            ("both", report.both),
            ("fallback", report.fallback),
        ):
            print(f"{label}: {count}/{total} ({count / total if total else 0.0:.0%})")
        return

    if args.run_id is not None:
        logger.warning("--run-id names the routing report's traces; ignored without --routing")

    # The eval-isolation rule's explicit release (docs/architecture.md): the autogrow
    # acceptance has to see the pages the run just wrote, and the answer may sit in
    # either version of a page, so `--live on` drops the condition rather than
    # pointing it at "live".
    ingest_source = None if args.live == "on" else args.ingest_source
    if ingest_source is None and args.ingest_source != parser.get_default("ingest_source"):
        logger.warning("--live on opens the filter; --ingest-source %s ignored", args.ingest_source)

    client = open_client(args.qdrant)
    # An index without one of the pinned editions would score that course's
    # questions a MISS, a false 0/N, and the other course's on a smaller index
    # than the scope's; stop and say which, before the ~2.4GB of VRAM the
    # retrieval stack costs is spent.
    if any(question.target == COLLECTION for question in questions):
        indexed = client.collection_exists(COLLECTION)
        missing = [
            key
            for key in EVAL_SCOPE
            if not indexed
            or client.count(COLLECTION, count_filter=payload_filter(None, scope=(key,))).count == 0
        ]
        if missing:
            client.close()
            editions = ", ".join(f"{key.course}:{key.academic_year}" for key in missing)
            raise SystemExit(
                f"the index holds no slides point of {editions}: restore the snapshot the "
                "evaluation reads (docs/architecture.md, Data identity) with rag.snapshot --restore"
            )

    dense = build_dense_encoder(args.dense_model)
    sparse = build_sparse_encoder()
    reranker = None if args.no_rerank else build_reranker(args.rerank_model)

    answerable = [question for question in questions if question.answerable]
    scored = 0
    per_locale: dict[str, list[bool]] = {}
    sources: Counter[int] = Counter()
    for question in answerable:
        # `target` names the collection to score against (gold/README.md):
        # slides questions stay single-collection slides, campus questions
        # single-collection unifi_web — the non-regression gates keep constant
        # semantics; merged pools exist only behind the agent router.
        hits = search(
            client,
            question.question,
            dense,
            sparse,
            reranker,
            scope=EVAL_SCOPE,
            limit=args.top_k,
            min_score=args.min_score,
            collections=(question.target,),
            # Single passthrough, no per-collection branching: `search()` drops
            # both web-source conditions on every non-web branch.
            ingest_source=ingest_source,
            ingest_run_id=args.snapshot,
        )
        hit = is_hit(question, hits)
        scored += hit
        sources[len(hits)] += 1
        per_locale.setdefault(question.locale, []).append(hit)
        top = hits[0].chunk if hits else None
        want = ", ".join(question.urls) or f"{question.source_file} p.{question.page}"
        if top is None:
            shown = "-"
        elif top.kind == "web" and top.url:
            shown = top.url
        else:
            shown = f"{top.source_file} p.{top.page}"
        print(f"{question.id} {'HIT ' if hit else 'MISS'} want {want} | top: {shown}")
    client.close()

    total = len(answerable)
    rate = scored / total if total else 0.0
    print(f"hit@{args.top_k}: {scored}/{total} ({rate:.0%})")
    if total < len(questions):
        print(f"out of scope, not searched: {len(questions) - total}")
    if args.min_score is not None:
        spread = ", ".join(f"{count}: {asked}" for count, asked in sorted(sources.items()))
        print(f"questions by number of sources, min score {args.min_score}: {spread}")
    # Per-locale rates carry the campus gate (EN/IT thresholded, ZH reported
    # without one — gold/README.md); printed only when locales mix.
    if len(per_locale) > 1:
        for locale in sorted(per_locale):
            outcomes = per_locale[locale]
            print(
                f"hit@{args.top_k} [{locale}]: {sum(outcomes)}/{len(outcomes)} "
                f"({sum(outcomes) / len(outcomes):.0%})"
            )


if __name__ == "__main__":
    main()
