"""A student's graduation as fixed dialogues: replayed as the site answers them,
labelled fact by fact, and counted (gold/README.md, section
"graduation.jsonl", owns the set's format and the labelling rules).

`run` asks each dialogue's lines in order, by the site's own steps: the
language detected in the line, `carried()` over the turns before it, `route()`,
`retrieve()` with a visitor's scope, `answer()`. The history holds the answers
the system gave, so an early mistake can lead a later turn astray, as it does
on the site. Every turn is frozen in data/eval/<run_id>/dialogue.jsonl, outside
git, with the messages the model was sent; the run's identity goes to
eval/<run_id>.json, in git.

`sheet` writes what one split is labelled on, and the empty labels to copy:
two passes fill labels-<split>-a.jsonl and labels-<split>-b.jsonl, a third
reading writes labels-<split>.jsonl. `report` refuses labels that quote what
the answer does not say, and adds the split's counts to the artefact; the
held-out split gives totals alone, so that no change is made for one of its
answers.

    uv run python -m rag.dialogue run gold/graduation.jsonl --split dev --run-id <run_id>
    uv run python -m rag.dialogue sheet --run-id <run_id> --split dev
    uv run python -m rag.dialogue report --run-id <run_id> --split dev
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from rag.agent import FALLBACK_REASON, RouteDecision, retrieve, route
from rag.answer import Turn, answer, carried, source_marker
from rag.chunk import detect_locale
from rag.eval import (
    ANSWERS_DIR,
    ARTEFACT_DIR,
    SAMPLING,
    code_identity,
    index_identity,
    sha256_of,
    snapshot_identity,
    system_identity,
    write_artefact,
)
from rag.formatcheck import dates_in
from rag.probe import configure_cli_logging
from rag.search import DEFAULT_RERANK_MODEL, RELEVANCE_CUTOFF, TOP_K, Hit, build_reranker

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator, Mapping, Sequence

    from qdrant_client import QdrantClient

    from rag.chunk import EditionKey
    from rag.formatcheck import AnswerDate
    from rag.index import DenseEncoder, SparseEncoder
    from rag.llm import ChatStreamer, Completer, Message
    from rag.search import Reranker

type Split = Literal["dev", "heldout"]
SPLITS: tuple[Split, ...] = ("dev", "heldout")

# A visitor reads no course edition (apps/qa/views.py).
VISITOR_SCOPE: tuple[EditionKey, ...] = ()

type Label = Literal["right", "wrong", "absent"]

# Where an error starts: the earliest step that went wrong.
type Cause = Literal[
    "not-in-index",
    "chunk-split",
    "misrouted",
    "not-retrieved",
    "no-date",
    "forgot",
    "wrong-programme",
    "misread",
    "invented",
    "wrong-language",
]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Fact(_Record):
    id: str
    must: bool
    due: list[int] = Field(min_length=1)
    text: str
    dates: list[date]
    urls: list[str] = Field(min_length=1)


class Trap(_Record):
    id: str
    text: str
    urls: list[str] = Field(min_length=1)


class Dialogue(_Record):
    """One line of gold/graduation.jsonl."""

    id: str
    locale: str
    split: Split
    today: date
    turns: list[str] = Field(min_length=1)
    facts: list[Fact]
    traps: list[Trap]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [entry.id for entry in (*self.facts, *self.traps)]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.id}: two facts or traps share an id")
        for entry in (*self.facts, *self.traps):
            if unofficial := [url for url in entry.urls if not _official(url)]:
                raise ValueError(f"{self.id} {entry.id}: not a UniFi page: {unofficial}")
        numbers = range(1, len(self.turns) + 1)
        for fact in self.facts:
            if not set(fact.due) <= set(numbers):
                raise ValueError(f"{self.id} {fact.id}: due at a turn that does not exist")
        for number in numbers:
            if not any(fact.must for fact in self.due_at(number)):
                raise ValueError(f"{self.id}: turn {number} asks for no `must` fact")
        today = (self.today.day, self.today.month)
        if any(
            (found.day, found.month) == today for line in self.turns for found in dates_in(line)
        ):
            raise ValueError(f"{self.id}: a student line states today's date")
        return self

    def due_at(self, number: int) -> list[Fact]:
        return [fact for fact in self.facts if number in fact.due]

    def unlisted(self, text: str) -> list[AnswerDate]:
        """The dates of an answer that are neither a listed fact's nor today: a
        hint for whoever labels it, not an error by themselves."""
        listed = {self.today, *(day for fact in self.facts for day in fact.dates)}
        return [
            found
            for found in dates_in(text)
            if not any(
                (found.day, found.month) == (day.day, day.month) and found.year in (None, day.year)
                for day in listed
            )
        ]


class FrozenTurn(_Record):
    """One line of dialogue.jsonl."""

    id: str
    dialogue: str
    turn: int
    question: str
    locale: str
    route: RouteDecision
    hits: list[Hit]
    route_messages: list[dict[str, str]]
    answer_messages: list[dict[str, str]]
    answer: str
    refused: bool


class Cell(_Record):
    """What one turn's answer says of one fact it was asked for."""

    label: Label
    quote: str = ""
    cause: Cause | None = None


class OtherError(_Record):
    """A wrong statement that is no cell of its turn."""

    quote: str
    why: str
    cause: Cause | None = None


class LabelledTurn(_Record):
    """One line of a labels file."""

    id: str
    facts: dict[str, Cell]
    errors: list[OtherError]
    in_locale: bool


def _official(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host == "unifi.it" or host.endswith(".unifi.it"))


def _rows[RowT: BaseModel](path: Path, row: type[RowT]) -> list[RowT]:
    return [
        row.model_validate_json(line) for line in path.read_bytes().splitlines() if line.strip()
    ]


def load_dialogues(path: Path) -> list[Dialogue]:
    dialogues = _rows(path, Dialogue)
    if len({dialogue.id for dialogue in dialogues}) != len(dialogues):
        raise ValueError(f"{path}: two dialogues share an id")
    return dialogues


@dataclass
class _Recorded:
    """The model clients of one turn, keeping the messages each was sent."""

    completer: Completer
    streamer: ChatStreamer
    route_messages: list[Message] = field(default_factory=list[dict[str, str]])
    answer_messages: list[Message] = field(default_factory=list[dict[str, str]])

    def complete(self, messages: Sequence[Message]) -> str:
        self.route_messages = list(messages)
        return self.completer.complete(messages)

    def stream(self, messages: Sequence[Message]) -> Iterator[str]:
        self.answer_messages = list(messages)
        return self.streamer.stream(messages)


def replay(
    dialogue: Dialogue,
    client: QdrantClient,
    dense: DenseEncoder,
    sparse: SparseEncoder,
    reranker: Reranker | None,
    completer: Completer,
    streamer: ChatStreamer,
) -> Iterator[FrozenTurn]:
    said: list[Turn] = []
    for number, question in enumerate(dialogue.turns, start=1):
        model = _Recorded(completer, streamer)
        locale = detect_locale(question)
        history = carried(said)
        decision = route(question, model, history)
        hits = retrieve(client, decision, dense, sparse, reranker, scope=VISITOR_SCOPE)
        text = "".join(answer(question, hits, model, locale, history))
        said.append(Turn(question=question, answer=text))
        yield FrozenTurn(
            id=f"{dialogue.id}-{number}",
            dialogue=dialogue.id,
            turn=number,
            question=question,
            locale=locale,
            route=decision,
            hits=hits,
            route_messages=model.route_messages,
            answer_messages=model.answer_messages,
            answer=text,
            refused=not hits,
        )


@contextmanager
def _undisclosed(split: Split) -> Generator[None]:
    """A reply the router cannot use is logged with its text (rag/llm.py): not
    for the held-out split, whose failures `run` only counts."""
    log = logging.getLogger("rag.llm")
    log.disabled = split == "heldout"
    try:
        yield
    finally:
        log.disabled = False


def run(args: argparse.Namespace) -> None:
    from config.env import env
    from rag.index import build_dense_encoder, build_sparse_encoder, open_client
    from rag.llm import build_completer, build_streamer

    code = code_identity()
    dialogues = [
        dialogue
        for dialogue in load_dialogues(args.gold_file)
        if args.split in ("all", dialogue.split)
    ]
    run_id = args.run_id or "dialogue-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    print(f"run_id: {run_id}")
    turns_path = ANSWERS_DIR / run_id / "dialogue.jsonl"
    for path in (ARTEFACT_DIR / f"{run_id}.json", turns_path):
        if path.exists():
            raise SystemExit(f"{path} holds an earlier run: give this one another --run-id")

    model = (env.llm_base_url, env.llm_api_key, env.llm_model)
    turns: list[FrozenTurn] = []
    with closing(open_client(args.qdrant)) as client:
        points = index_identity(client)
        identity: dict[str, Any] = {
            "code": code,
            "gold": {
                "path": args.gold_file.as_posix(),
                "sha256": sha256_of(args.gold_file),
                "split": args.split,
            },
            "scope": list(VISITOR_SCOPE),
            "index": {
                "points": points,
                "snapshot": snapshot_identity(args.index_snapshot, points)
                if args.index_snapshot is not None
                else None,
            },
            "retrieval_settings": {
                "dense_model": args.dense_model,
                "rerank_model": args.rerank_model,
                "top_k": TOP_K,
                "relevance_cutoff": RELEVANCE_CUTOFF,
            },
            "system": system_identity(args.revision, args.quantisation),
        }
        dense = build_dense_encoder(args.dense_model)
        sparse = build_sparse_encoder()
        reranker = build_reranker(args.rerank_model)
        completer = build_completer(*model, **SAMPLING)
        streamer = build_streamer(*model, **SAMPLING)
        for dialogue in dialogues:
            with _undisclosed(dialogue.split):
                for turn in replay(dialogue, client, dense, sparse, reranker, completer, streamer):
                    turns.append(turn)
                    if dialogue.split == "dev":
                        print(f"{turn.id} {turn.locale} {turn.route.target} hits {len(turn.hits)}")
            print(f"dialogues {len({turn.dialogue for turn in turns})}/{len(dialogues)}")

    unusable = sum(turn.route.reason == FALLBACK_REASON for turn in turns)
    print(f"router replies not used: {unusable}/{len(turns)}")
    turns_path.parent.mkdir(parents=True, exist_ok=True)
    turns_path.write_bytes("".join(turn.model_dump_json() + "\n" for turn in turns).encode("utf-8"))
    artefact = {
        "run_id": run_id,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **identity,
        "answers": {"path": turns_path.as_posix(), "sha256": sha256_of(turns_path)},
        "labels": {},
    }
    print(f"artefact: {write_artefact(artefact)}")


def load_split(
    run_id: str, split: Split
) -> tuple[dict[str, Any], list[Dialogue], list[FrozenTurn]]:
    """A run's artefact, and one split's dialogues and frozen turns, refused
    when the set or the answers changed since the run."""
    artefact: dict[str, Any] = json.loads((ARTEFACT_DIR / f"{run_id}.json").read_bytes())
    for block in ("gold", "answers"):
        path = Path(artefact[block]["path"])
        if sha256_of(path) != artefact[block]["sha256"]:
            raise SystemExit(f"{path} changed since {run_id}")
    dialogues = [
        dialogue
        for dialogue in load_dialogues(Path(artefact["gold"]["path"]))
        if dialogue.split == split
    ]
    held = {dialogue.id for dialogue in dialogues}
    turns = [
        turn
        for turn in _rows(Path(artefact["answers"]["path"]), FrozenTurn)
        if turn.dialogue in held
    ]
    if not turns:
        raise SystemExit(f"{run_id} did not run the split {split}")
    return artefact, dialogues, turns


def _written(found: AnswerDate) -> str:
    return f"{found.day:02}/{found.month:02}" + (f"/{found.year}" if found.year else "")


def label_sheet(run_id: str, dialogues: Sequence[Dialogue], turns: Sequence[FrozenTurn]) -> str:
    parts = [
        f"# Label sheet: {run_id}\n",
        'The rules are gold/README.md\'s, section "graduation.jsonl". A fact is due at the '
        "turns its cells name; what a fact puts in parentheses may be left out.\n",
    ]
    for dialogue in dialogues:
        parts.append(f"---\n\n# {dialogue.id} · today is {dialogue.today:%d/%m/%Y}\n")
        for fact in dialogue.facts:
            must = "must" if fact.must else "may"
            parts.append(f"- `{fact.id}` ({must}) {fact.text}\n  {' '.join(fact.urls)}")
        for trap in dialogue.traps:
            parts.append(f"- trap `{trap.id}` {trap.text}\n  {' '.join(trap.urls)}")
        for turn in turns:
            if turn.dialogue != dialogue.id:
                continue
            cells = " · ".join(f"`{fact.id}`" for fact in dialogue.due_at(turn.turn))
            unlisted = " · ".join(_written(found) for found in dialogue.unlisted(turn.answer))
            excerpts = "\n\n".join(
                f"[{number}] {source_marker(hit)}\n{hit.chunk.text}"
                for number, hit in enumerate(turn.hits, start=1)
            )
            parts.append(
                f"\n## {turn.id}\n\n**Student**\n\n{turn.question}\n\n"
                f"**Answer**\n\n{turn.answer.strip()}\n\n"
                f"**Cells** {cells}\n\n**Dates in no fact** {unlisted or 'none'}\n\n"
                f"**Excerpts**\n\n{excerpts or 'none'}\n"
            )
    return "\n".join(parts)


def sheet(args: argparse.Namespace) -> None:
    artefact, dialogues, turns = load_split(args.run_id, args.split)
    directory = Path(artefact["answers"]["path"]).parent
    by_id = {dialogue.id: dialogue for dialogue in dialogues}
    written = directory / f"sheet-{args.split}.md"
    written.write_text(label_sheet(args.run_id, dialogues, turns), encoding="utf-8")
    empty = directory / f"labels-{args.split}.template.jsonl"
    empty.write_text(
        "".join(
            json.dumps(
                {
                    "id": turn.id,
                    "facts": {
                        fact.id: {"label": None, "quote": "", "cause": None}
                        for fact in by_id[turn.dialogue].due_at(turn.turn)
                    },
                    "errors": [],
                    "in_locale": None,
                }
            )
            + "\n"
            for turn in turns
        ),
        encoding="utf-8",
    )
    print(f"sheet: {written}\nempty labels: {empty}")


def _flat(text: str) -> str:
    return " ".join(text.split())


def problems(
    labels: Sequence[LabelledTurn],
    dialogues: Mapping[str, Dialogue],
    turns: Sequence[FrozenTurn],
    *,
    causes: bool,
) -> list[str]:
    """What keeps a labels file from being counted; with `causes`, an error
    that names none as well."""
    if [label.id for label in labels] != [turn.id for turn in turns]:
        return ["the rows are not the split's turns, one each and in order"]
    found: list[str] = []
    for label, turn in zip(labels, turns, strict=True):
        due = {fact.id: fact for fact in dialogues[turn.dialogue].due_at(turn.turn)}
        said = _flat(turn.answer)
        if label.facts.keys() != due.keys():
            found.append(f"{turn.id}: the cells are {', '.join(due)}")
            continue
        for fact_id, cell in label.facts.items():
            where = f"{turn.id} {fact_id}"
            if (cell.label == "absent") != (not cell.quote.strip()):
                found.append(f"{where}: a quote goes with `right` and `wrong`, and with them only")
            elif _flat(cell.quote) not in said:
                found.append(f"{where}: the answer does not say {cell.quote!r}")
            if causes and cell.cause is None and _is_error(cell, due[fact_id]):
                found.append(f"{where}: an error without its cause")
        for error in label.errors:
            if not error.quote.strip() or _flat(error.quote) not in said:
                found.append(f"{turn.id}: the answer does not say {error.quote!r}")
            if causes and error.cause is None:
                found.append(f"{turn.id}: an error without its cause")
    return found


def _is_error(cell: Cell, fact: Fact) -> bool:
    return cell.label == "wrong" or (cell.label == "absent" and fact.must)


def count(
    dialogue: Dialogue, turns: Sequence[FrozenTurn], labels: Mapping[str, LabelledTurn]
) -> dict[str, Any]:
    """One dialogue's numbers. It passes when nothing in it is wrong and every
    `must` is said at every turn that asks for it: a system that only declines
    states nothing wrong, and does not pass."""
    facts = {fact.id: fact for fact in dialogue.facts}
    mine = [labels[turn.id] for turn in turns if turn.dialogue == dialogue.id]
    cells = [(cell, facts[fact_id]) for label in mine for fact_id, cell in label.facts.items()]
    others = [error for label in mine for error in label.errors]
    musts = [cell for cell, fact in cells if fact.must]
    wrong = sum(cell.label == "wrong" for cell, _ in cells) + len(others)
    said = sum(cell.label == "right" for cell in musts)
    causes = Counter(
        entry.cause
        for entry in (*(cell for cell, fact in cells if _is_error(cell, fact)), *others)
        if entry.cause is not None
    )
    return {
        "passed": wrong == 0 and said == len(musts),
        "wrong": wrong,
        "must": {"said": said, "of": len(musts)},
        "wrong_language": sum(not label.in_locale for label in mine),
        "causes": dict(sorted(causes.items())),
    }


def total(counts: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    rows = list(counts)
    return {
        "passed": sum(row["passed"] for row in rows),
        "dialogues": len(rows),
        "wrong": sum(row["wrong"] for row in rows),
        "must": {key: sum(row["must"][key] for row in rows) for key in ("said", "of")},
        "wrong_language": sum(row["wrong_language"] for row in rows),
    }


def _unmatched(errors: Iterable[OtherError], others: Sequence[OtherError]) -> list[OtherError]:
    """The errors no other names: two passes may quote one error at two
    lengths, so a quote inside the other is the same error."""
    quotes = [_flat(other.quote) for other in others]
    return [
        error
        for error in errors
        if not any(_flat(error.quote) in quote or quote in _flat(error.quote) for quote in quotes)
    ]


def _same_errors(one: Sequence[OtherError], other: Sequence[OtherError]) -> bool:
    return len(one) == len(other) and not _unmatched(one, other) and not _unmatched(other, one)


def agreement(one: Sequence[LabelledTurn], other: Sequence[LabelledTurn]) -> dict[str, Any]:
    """How often the two blind passes gave the same label. It says that the
    rules are read one way, not that the labels are right."""
    pairs = list(zip(one, other, strict=True))
    cells = [(a.facts[key].label, b.facts[key].label) for a, b in pairs for key in a.facts]
    return {
        "cells": len(cells),
        "same_label": sum(a == b for a, b in cells),
        "turns": len(pairs),
        "same_on_other_errors": sum(_same_errors(a.errors, b.errors) for a, b in pairs),
    }


def resettled(
    one: Sequence[LabelledTurn], other: Sequence[LabelledTurn], final: Sequence[LabelledTurn]
) -> list[str]:
    """What the third reading changed though both passes said the same: a cell,
    the language, an error both found and it drops, or one neither found."""
    changed: list[str] = []
    for a, b, c in zip(one, other, final, strict=True):
        changed += [
            f"{c.id} {key}"
            for key, cell in c.facts.items()
            if a.facts[key].label == b.facts[key].label != cell.label
        ]
        if a.in_locale == b.in_locale != c.in_locale:
            changed.append(f"{c.id} in_locale")
        alone = _unmatched(a.errors, b.errors)
        shared = [error for error in a.errors if error not in alone]
        recounted = _same_errors(a.errors, b.errors) and len(c.errors) != len(a.errors)
        if (
            recounted
            or _unmatched(shared, c.errors)
            or _unmatched(c.errors, [*a.errors, *b.errors])
        ):
            changed.append(f"{c.id} errors")
    return changed


def refuse(path: Path, split: Split, found: Sequence[str]) -> None:
    """Stop on labels that cannot be counted. The held-out split's reasons quote
    its answers: they go to a file for whoever labels it, not to the terminal."""
    if not found:
        return
    if split == "dev":
        raise SystemExit(f"{path}:\n" + "\n".join(found))
    reasons = path.with_name(f"problems-{split}.txt")
    reasons.write_text(f"{path}:\n" + "\n".join(found) + "\n", encoding="utf-8")
    raise SystemExit(f"{path}: {len(found)} problems, listed in {reasons}")


def report(args: argparse.Namespace) -> None:
    artefact, dialogues, turns = load_split(args.run_id, args.split)
    directory = Path(artefact["answers"]["path"]).parent
    by_id = {dialogue.id: dialogue for dialogue in dialogues}
    final_path = directory / f"labels-{args.split}.jsonl"
    read: dict[Path, list[LabelledTurn]] = {}
    for path in (
        directory / f"labels-{args.split}-a.jsonl",
        directory / f"labels-{args.split}-b.jsonl",
        final_path,
    ):
        try:
            read[path] = _rows(path, LabelledTurn)
        except ValidationError as malformed:
            refuse(path, args.split, [str(malformed)])
        # The held-out split is counted and not explained.
        causes = path == final_path and args.split == "dev"
        refuse(path, args.split, problems(read[path], by_id, turns, causes=causes))
    one, other, final = read.values()
    changed = resettled(one, other, final)
    refuse(final_path, args.split, [f"changes what both passes gave: {entry}" for entry in changed])

    labels = {label.id: label for label in final}
    counts = {dialogue.id: count(dialogue, turns, labels) for dialogue in dialogues}
    block: dict[str, Any] = {
        "sha256": sha256_of(final_path),
        "agreement": agreement(one, other),
        "total": total(counts.values()),
    }
    if args.split == "dev":
        block["dialogues"] = counts
    artefact["labels"][args.split] = block
    print(json.dumps(block, indent=2, ensure_ascii=False))
    print(f"artefact: {write_artefact(artefact)}")


def main(argv: list[str] | None = None) -> None:
    from rag.index import DEFAULT_DENSE_MODEL, add_qdrant_argument

    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)

    first = steps.add_parser("run", help="ask the dialogues and freeze every turn")
    first.add_argument("gold_file", type=Path)
    first.add_argument(
        "--split",
        required=True,
        choices=[*SPLITS, "all"],
        help="`heldout` runs at the baseline and at the end only (gold/README.md)",
    )
    first.add_argument("--run-id", default=None, help="default: dialogue-<UTC timestamp>")
    add_qdrant_argument(first)
    first.add_argument(
        "--index-snapshot",
        type=Path,
        default=None,
        metavar="DIR",
        help="the rag.snapshot directory the index was restored from; the run "
        "stops if the index holds other points",
    )
    first.add_argument("--dense-model", default=DEFAULT_DENSE_MODEL)
    first.add_argument("--rerank-model", default=DEFAULT_RERANK_MODEL)
    first.add_argument("--revision", default=None, help="the served model's HF revision")
    first.add_argument("--quantisation", default=None, help="e.g. fp16, awq")

    for name, text in (
        ("sheet", "write what a split is labelled on, and its empty labels"),
        ("report", "check a split's labels and add its counts to the artefact"),
    ):
        step = steps.add_parser(name, help=text)
        step.add_argument("--run-id", required=True)
        step.add_argument("--split", required=True, choices=SPLITS)

    args = parser.parse_args(argv)
    configure_cli_logging()
    {"run": run, "sheet": sheet, "report": report}[args.step](args)


if __name__ == "__main__":
    main()
