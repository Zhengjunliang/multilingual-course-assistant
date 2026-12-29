"""rag.dialogue: a dialogue replayed as the site answers a visitor, and labels
that count only when the answer says what they quote. Stub models, an embedded
index, no GPU and no network."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from test_agent import SLIDES_REPLY, WEB_REPLY, ScriptedCompleter
from test_answer import StubStreamer
from test_eval import build_index, write_manifest
from test_index import StubDense, StubSparse
from test_search import KeywordReranker

from rag.answer import HISTORY_WINDOW_TURNS
from rag.dialogue import Dialogue, load_dialogues, main

GOLD = Path(__file__).resolve().parent.parent / "gold" / "graduation.jsonl"
PAGE = "https://www.ingegneria.unifi.it/vp-185-per-laurearsi.html"
RUN_ID = "dialogue-test"
RUN = Path("data/eval") / RUN_ID
ARTEFACT = Path("eval") / f"{RUN_ID}.json"

# The stub index's web excerpt answers a query that opens with "Le".
FEES_REPLY = WEB_REPLY.replace("diploma supplement", "Le tasse")
DEADLINE = "La domanda si presenta entro il 18/01/2027, l'appello è il 5 marzo."


def dialogue(**changed: Any) -> dict[str, Any]:
    fact = {"must": True, "text": "entro il 18/01/2027", "dates": ["2027-01-18"], "urls": [PAGE]}
    return {
        "id": "d001",
        "locale": "it",
        "split": "dev",
        "today": "2026-12-29",
        "turns": [f"Domanda numero {number}?" for number in range(1, 6)],
        "facts": [
            fact | {"id": "f1", "due": [1, 2, 3, 4, 5]},
            fact | {"id": "f2", "due": [2], "must": False},
        ],
        "traps": [{"id": "t1", "text": "18/01/2027 come consolidamento", "urls": [PAGE]}],
    } | changed


def test_the_committed_set_holds_six_dialogues_of_six_turns() -> None:
    dialogues = load_dialogues(GOLD)
    assert [entry.id for entry in dialogues] == [f"d{number:03}" for number in range(1, 7)]
    assert [entry.split for entry in dialogues] == ["dev"] * 3 + ["heldout"] * 3
    assert {(entry.locale, len(entry.turns)) for entry in dialogues} == {("it", 6)}


@pytest.mark.parametrize(
    ("changed", "refusal"),
    [
        ({"turns": ["Oggi è il 29 dicembre, faccio in tempo?"] * 5}, "today's date"),
        ({"turns": ["Domanda?"] * 4}, "a turn that does not exist"),
        ({"turns": ["Domanda?"] * 6}, "turn 6 asks for no `must` fact"),
        ({"traps": [{"id": "f1", "text": "x", "urls": [PAGE]}]}, "share an id"),
        ({"traps": [{"id": "t1", "text": "x", "urls": ["https://notunifi.it/a"]}]}, "not a UniFi"),
        ({"traps": [{"id": "t1", "text": "x", "urls": []}]}, "at least 1 item"),
    ],
)
def test_a_dialogue_that_cannot_be_scored_is_refused(changed: dict[str, Any], refusal: str) -> None:
    Dialogue.model_validate(dialogue())
    with pytest.raises(ValidationError, match=refusal):
        Dialogue.model_validate(dialogue(**changed))


@pytest.fixture
def replies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A working directory with an index and a set of one dev and one held-out
    dialogue. The router's replies, in order, are the list returned."""
    monkeypatch.chdir(tmp_path)
    build_index(tmp_path / "qdrant")
    write_manifest(tmp_path / "snap", slides=1, web=2)
    rows = [dialogue(), dialogue(id="d004", split="heldout")]
    Path("gold.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")

    routed: list[str] = []
    completer = ScriptedCompleter([])
    completer.replies = routed
    monkeypatch.setattr("rag.index.build_dense_encoder", lambda model_name: StubDense())
    monkeypatch.setattr("rag.index.build_sparse_encoder", StubSparse)
    monkeypatch.setattr("rag.dialogue.build_reranker", lambda model_name: KeywordReranker())
    monkeypatch.setattr("rag.llm.build_completer", lambda *args, **kwargs: completer)
    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: StubStreamer())
    monkeypatch.setattr("rag.eval.server_identity", lambda *args: {"version": "stub"})
    monkeypatch.setattr("rag.dialogue.code_identity", lambda: {"commit": "c0de", "dirty": False})
    return routed


def run(split: str) -> list[dict[str, Any]]:
    where = ["--qdrant", "qdrant", "--index-snapshot", "snap"]
    main(["run", "gold.jsonl", "--split", split, "--run-id", RUN_ID, *where])
    return [json.loads(line) for line in (RUN / "dialogue.jsonl").read_bytes().splitlines()]


def test_a_dialogue_is_replayed_as_a_visitor_with_its_own_answers_as_history(
    replies: list[str],
) -> None:
    replies += [SLIDES_REPLY, *[FEES_REPLY] * 4]
    turns = run("dev")

    assert [turn["id"] for turn in turns] == [f"d001-{number}" for number in range(1, 6)]
    # A visitor reads no course edition: a line routed to the slides is refused
    # and never reaches the model, though the index holds a slides chunk.
    assert turns[0]["refused"] is True
    assert turns[0]["answer_messages"] == []
    assert turns[1]["refused"] is False
    # Both prompts carry the last turns and no earlier one, the refusal among
    # what the system said.
    routed, asked = (turns[3][key][-1]["content"] for key in ("route_messages", "answer_messages"))
    assert turns[0]["answer"][:20] in asked
    for number in range(1, HISTORY_WINDOW_TURNS + 1):
        assert f"Domanda numero {number}?" in routed
        assert f"Domanda numero {number}?" in asked
    routed, asked = (turns[4][key][-1]["content"] for key in ("route_messages", "answer_messages"))
    assert "Domanda numero 1?" not in routed + asked

    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["scope"] == []
    assert artefact["gold"]["split"] == "dev"
    assert artefact["code"] == {"commit": "c0de", "dirty": False}
    assert artefact["index"]["snapshot"]["directory"] == "snap"
    assert artefact["system"]["sampling"] == {"temperature": 0.0, "seed": 0}
    with pytest.raises(SystemExit, match="holds an earlier run"):
        run("dev")


@pytest.fixture
def answered(replies: list[str]) -> None:
    """A finished run of both dialogues whose every answer is `DEADLINE`, then
    a Unicode line separator, which JSON leaves as it is and ends no row."""
    replies += [SLIDES_REPLY] * 10
    turns = run("all")
    answer = {"answer": DEADLINE + "\u2028Buona fortuna."}
    text = "".join(json.dumps(turn | answer, ensure_ascii=False) + "\n" for turn in turns)
    (RUN / "dialogue.jsonl").write_text(text, "utf-8")
    artefact = json.loads(ARTEFACT.read_bytes())
    from rag.eval import sha256_of

    artefact["answers"]["sha256"] = sha256_of(RUN / "dialogue.jsonl")
    ARTEFACT.write_text(json.dumps(artefact), "utf-8")


def test_a_run_prints_no_turn_of_the_held_out_split(
    replies: list[str], capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """What a held-out line was routed to, or that it was refused, would tell
    what to change for it; so would an unusable reply of the router, which is
    logged with its text."""
    replies += [SLIDES_REPLY] * 4 + ["a dev reply"] + [SLIDES_REPLY] * 4 + ["a held-out reply"]
    run("all")
    printed = capsys.readouterr().out
    assert "d001-1 " in printed
    assert "d004" not in printed
    assert "a dev reply" in caplog.text
    assert "a held-out reply" not in caplog.text
    assert "router replies not used: 2/10" in printed


def label(split: str, name: str = "", **first: Any) -> None:
    """A labels file where every cell is right, but for the first turn."""
    cell = {"label": "right", "quote": "entro il 18/01/2027"}
    held = "d001" if split == "dev" else "d004"
    rows: list[dict[str, Any]] = [
        {
            "id": f"{held}-{number}",
            "facts": {"f1": cell} | ({"f2": cell} if number == 2 else {}),
            "errors": [],
            "in_locale": True,
        }
        for number in range(1, 6)
    ]
    rows[0] |= first
    path = RUN / f"labels-{split}{name}.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8")


def report(split: str = "dev", **first: Any) -> dict[str, Any]:
    for name in ("-a", "-b", ""):
        label(split, name, **first)
    main(["report", "--run-id", RUN_ID, "--split", split])
    return json.loads(ARTEFACT.read_bytes())["labels"][split]


ABSENT = {"label": "absent", "cause": "forgot"}
INVENTED = {"quote": "l'appello è il 5 marzo", "why": "no such day", "cause": "invented"}


@pytest.mark.usefixtures("answered")
def test_a_dialogue_passes_when_nothing_is_wrong_and_every_must_is_said() -> None:
    right = report()
    assert right["dialogues"]["d001"] == {
        "passed": True,
        "wrong": 0,
        "must": {"said": 5, "of": 5},
        "wrong_language": 0,
        "causes": {},
    }
    assert right["agreement"] == {
        "cells": 6,
        "same_label": 6,
        "turns": 5,
        "same_on_other_errors": 5,
    }

    silent = report(facts={"f1": ABSENT})["dialogues"]["d001"]
    assert (silent["passed"], silent["wrong"]) == (False, 0)
    assert silent["must"] == {"said": 4, "of": 5}
    assert silent["causes"] == {"forgot": 1}

    # Every listed fact right, and one wrong statement no fact lists.
    unlisted = report(errors=[INVENTED])["dialogues"]["d001"]
    assert (unlisted["passed"], unlisted["wrong"]) == (False, 1)
    assert unlisted["must"] == {"said": 5, "of": 5}

    # A fact said in another language is right, and the language counted apart.
    assert report(in_locale=False)["total"] == {
        "passed": 1,
        "dialogues": 1,
        "wrong": 0,
        "must": {"said": 5, "of": 5},
        "wrong_language": 1,
    }


@pytest.mark.usefixtures("answered")
@pytest.mark.parametrize(
    ("first", "refusal"),
    [
        ({"facts": {"f1": {"label": "right", "quote": "entro il 2 febbraio"}}}, "does not say"),
        ({"facts": {"f1": {"label": "right"}}}, "a quote goes with"),
        ({"facts": {"f1": {"label": "absent"}}}, "without its cause"),
        ({"facts": {}}, "the cells are f1"),
        ({"errors": [INVENTED | {"quote": "si paga in banca"}]}, "does not say"),
        ({"errors": [INVENTED | {"cause": None}]}, "without its cause"),
        ({"id": "d001-9"}, "not the split's turns"),
    ],
)
def test_labels_the_answers_do_not_bear_out_are_refused(
    first: dict[str, Any], refusal: str
) -> None:
    with pytest.raises(SystemExit, match=refusal):
        report(**first)


@pytest.mark.usefixtures("answered")
def test_the_third_reading_settles_only_what_the_passes_disagree_on() -> None:
    label("dev", "-a")
    label("dev", "-b", facts={"f1": ABSENT})
    label("dev", facts={"f1": ABSENT})
    main(["report", "--run-id", RUN_ID, "--split", "dev"])
    assert json.loads(ARTEFACT.read_bytes())["labels"]["dev"]["agreement"]["same_label"] == 5

    label("dev", "-b")
    with pytest.raises(SystemExit, match="both passes gave: d001-1 f1"):
        main(["report", "--run-id", RUN_ID, "--split", "dev"])

    label("dev", "-a", in_locale=False)
    label("dev", "-b", in_locale=False)
    label("dev")
    with pytest.raises(SystemExit, match="both passes gave: d001-1 in_locale"):
        main(["report", "--run-id", RUN_ID, "--split", "dev"])


# The same error quoted at another length, and another error.
SHORTER = INVENTED | {"quote": "è il 5 marzo"}
WINDOW = INVENTED | {"quote": "La domanda si presenta entro", "why": "it is sent, not presented"}


@pytest.mark.usefixtures("answered")
@pytest.mark.parametrize(
    ("one", "other", "final", "stands"),
    [
        ([INVENTED], [SHORTER], [INVENTED], True),
        ([INVENTED], [SHORTER], [], False),
        ([INVENTED, WINDOW], [INVENTED, WINDOW], [INVENTED], False),
        ([INVENTED], [INVENTED], [WINDOW], False),
        ([INVENTED], [INVENTED], [INVENTED, WINDOW], False),
        # Two errors are not one because a single quote holds both, nor one two.
        ([INVENTED, WINDOW], [INVENTED, WINDOW], [INVENTED | {"quote": DEADLINE}], False),
        ([INVENTED], [INVENTED], [INVENTED, SHORTER], False),
        # Each pass found one of its own: the third reading settles both.
        ([INVENTED], [WINDOW], [], True),
        ([INVENTED], [WINDOW], [WINDOW], True),
        ([INVENTED], [], [INVENTED], True),
    ],
)
def test_an_error_both_passes_found_stands_and_no_other_is_added(
    one: list[Any], other: list[Any], final: list[Any], stands: bool
) -> None:
    label("dev", "-a", errors=one)
    label("dev", "-b", errors=other)
    label("dev", errors=final)
    if not stands:
        with pytest.raises(SystemExit, match="both passes gave: d001-1 errors"):
            main(["report", "--run-id", RUN_ID, "--split", "dev"])
        return
    main(["report", "--run-id", RUN_ID, "--split", "dev"])
    counted = json.loads(ARTEFACT.read_bytes())["labels"]["dev"]
    assert counted["total"]["wrong"] == len(final)
    assert counted["agreement"]["same_on_other_errors"] == (5 if other == [SHORTER] else 4)


@pytest.mark.usefixtures("answered")
def test_the_held_out_split_is_labelled_apart_and_gives_totals_alone(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["sheet", "--run-id", RUN_ID, "--split", "dev"])
    sheet = (RUN / "sheet-dev.md").read_text("utf-8")
    assert "d001-1" in sheet
    assert "d004" not in sheet
    # The deadline is a listed fact's; the other date is pointed out.
    assert "**Dates in no fact** 05/03\n" in sheet
    empty = [
        json.loads(line) for line in (RUN / "labels-dev.template.jsonl").read_bytes().splitlines()
    ]
    assert [list(row["facts"]) for row in empty] == [["f1"], ["f1", "f2"], ["f1"], ["f1"], ["f1"]]

    # An error of the held-out split needs no cause, and none is reported.
    held = report("heldout", facts={"f1": {"label": "absent"}})
    assert set(held) == {"sha256", "agreement", "total"}
    assert held["total"]["passed"] == 0

    # A refused label is explained in a file beside it, not on the terminal.
    with pytest.raises(SystemExit) as refused:
        report("heldout", facts={"f1": {"label": "right", "quote": "entro marzo"}})
    assert "d004" not in str(refused.value) + capsys.readouterr().out
    assert "d004-1 f1" in (RUN / "problems-heldout.txt").read_text("utf-8")

    # Nor is a row that is no label at all, whose text pydantic would quote.
    with pytest.raises(SystemExit) as malformed:
        report("heldout", errors=[{"quote": "entro il 18/01/2027"}])
    assert "18/01" not in str(malformed.value) + capsys.readouterr().out
    assert "errors.0.why" in (RUN / "problems-heldout.txt").read_text("utf-8")
