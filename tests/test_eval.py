"""rag.eval: the two steps of the M3 evaluation on an embedded index, with stub
encoders, a stub generator and a stub judge: no model, no GPU, no network."""

import hashlib
import json
import shutil
import subprocess
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from test_agent import ScriptedCompleter
from test_answer import StubStreamer
from test_index import StubDense, StubSparse, make_chunk
from test_search import ORM_TEXT, TASSE_TEXT, TASSE_URL, KeywordReranker, make_web_chunk

from config.env import env
from rag.eval import METRICS, code_identity, main, server_answers, summarise
from rag.formatcheck import CHECKS
from rag.gold import GoldQuestion
from rag.index import WEB_COLLECTION, DenseEncoder, ensure_collection, index_chunks, open_client
from rag.judge import CRAG_SYSTEM_PROMPT, DECLINE_SYSTEM_PROMPT, CragVerdict, grade

RUN_ID = "eval-test"
ARTEFACT = Path("eval") / f"{RUN_ID}.json"
ANSWERS = Path("data/eval") / RUN_ID / "answers.jsonl"
VERDICTS = ANSWERS.with_name("verdicts.jsonl")
PERFECT = '{"reason": "It says what the reference says.", "verdict": "perfect"}'
INCORRECT = '{"reason": "The reference names another year.", "verdict": "incorrect"}'
# The first call on an answer the reference answers: whether it only declines.
ANSWERED = '{"reason": "It states what an ORM does.", "declines": false}'
DECLINED = '{"reason": "It only says that its sources do not say.", "declines": true}'
# What StubStreamer answers, in English whatever the question's language.
ANSWER = "An ORM maps objects to tables [1]"


def build_index(path: Path) -> None:
    """One slides point and two web points, each web point from its own crawl."""
    qdrant = open_client(path)
    ensure_collection(qdrant, StubDense().dimension())
    index_chunks(qdrant, [make_chunk(0, ORM_TEXT)], StubDense(), StubSparse())
    ensure_collection(qdrant, StubDense().dimension(), collection=WEB_COLLECTION)
    web = [
        make_web_chunk(1, TASSE_TEXT).model_copy(update={"ingest_run_id": "crawl-a"}),
        make_web_chunk(2, "Graduation sessions run three times a year.").model_copy(
            update={"url": "https://www.unifi.it/en/graduation", "ingest_run_id": "crawl-b"}
        ),
    ]
    for chunk in web:
        index_chunks(qdrant, [chunk], StubDense(), StubSparse(), WEB_COLLECTION)
    qdrant.close()


def write_manifest(directory: Path, slides: int, web: int) -> None:
    directory.mkdir()
    collections = {
        "slides": {"points": slides, "sha256": "aa" * 32},
        "unifi_web": {"points": web, "sha256": "bb" * 32},
    }
    manifest = {"taken_at": "2026-11-01T20:08:00+00:00", "collections": collections}
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


@pytest.fixture
def run_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A working directory holding an index, a gold file of one slides and one
    campus question, their reference answers, and stubs for every model."""
    monkeypatch.chdir(tmp_path)
    build_index(tmp_path / "qdrant")
    questions = [
        GoldQuestion(
            id="q001",
            locale="en",
            question="What is an ORM?",
            source_file="deck.pdf",
            page=1,
            answer_ref="data/gold/answers/q001.md",
        ),
        GoldQuestion(
            id="c001",
            locale="it",
            question=TASSE_TEXT,
            answer_ref="data/gold/answers/c001.md",
            target="unifi_web",
            urls=[TASSE_URL],
        ),
    ]
    (tmp_path / "gold.jsonl").write_text(
        "".join(question.model_dump_json() + "\n" for question in questions), encoding="utf-8"
    )
    answers = tmp_path / "data/gold/answers"
    answers.mkdir(parents=True)
    for question in questions:
        (answers / f"{question.id}.md").write_text(f"Reference for {question.id}.", "utf-8")

    def stub_dense(model_name: str) -> StubDense:
        return StubDense()

    def stub_sparse() -> StubSparse:
        return StubSparse()

    monkeypatch.setattr("rag.index.build_dense_encoder", stub_dense)
    monkeypatch.setattr("rag.index.build_sparse_encoder", stub_sparse)
    monkeypatch.setattr("rag.eval.build_reranker", lambda model_name: KeywordReranker())
    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: StubStreamer())
    monkeypatch.setattr("rag.eval.server_identity", lambda *args: {"version": "stub"})
    monkeypatch.setattr("rag.eval.server_answers", lambda *args: True)
    monkeypatch.setattr("rag.eval.code_identity", lambda: {"commit": "c0de" * 10, "dirty": False})
    return tmp_path


def generate(*flags: str) -> None:
    main(["generate", "gold.jsonl", "--qdrant", "qdrant", "--run-id", RUN_ID, *flags])


def test_run_artifact_records_snapshot_identity(run_dir: Path) -> None:
    """The artefact names the snapshot the index was restored from, and the
    points of each collection and crawl as the run found them; an index that
    holds other points than the snapshot stops the run."""
    write_manifest(run_dir / "snap", slides=1, web=2)
    generate("--index-snapshot", "snap", "--revision", "abc123", "--quantisation", "fp16")

    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["index"]["snapshot"] == {
        "directory": "snap",
        "taken_at": "2026-11-01T20:08:00+00:00",
        "sha256": {"slides": "aa" * 32, "unifi_web": "bb" * 32},
    }
    assert artefact["index"]["points"] == {
        "slides": {"points": 1},
        "unifi_web": {"points": 2, "runs": {"crawl-a": 1, "crawl-b": 1}},
    }
    assert artefact["index"]["ingest_source"] == "crawl"
    assert artefact["system"] == {
        "model": env.llm_model,
        "revision": "abc123",
        "quantisation": "fp16",
        "server": {"version": "stub"},
        "sampling": {"temperature": 0.0, "seed": 0},
    }
    assert artefact["gold"]["sha256"] == hashlib.sha256(Path("gold.jsonl").read_bytes()).hexdigest()
    assert artefact["answers"]["sha256"] == hashlib.sha256(ANSWERS.read_bytes()).hexdigest()

    write_manifest(run_dir / "other", slides=1, web=3)
    with pytest.raises(SystemExit, match="restore the snapshot"):
        generate("--index-snapshot", "other")


def test_artefacts_of_earlier_runs_leave_the_code_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier run's artefact sits uncommitted in `eval/` while the next
    run starts: the code is not dirty for it, and is for a changed source."""
    git = shutil.which("git")
    assert git is not None
    monkeypatch.chdir(tmp_path)

    def run(*args: str) -> None:
        subprocess.run(
            [git, "-c", "core.hooksPath=none", "-c", "commit.gpgsign=false", *args],
            capture_output=True,
            check=True,
        )

    run("init")
    Path("module.py").write_text("x = 1\n", encoding="utf-8")
    run("add", "module.py")
    run("-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", "init")
    Path("eval").mkdir()
    Path("eval/eval-earlier.json").write_text("{}\n", encoding="utf-8")
    assert code_identity()["dirty"] is False

    Path("module.py").write_text("x = 2\n", encoding="utf-8")
    assert code_identity()["dirty"] is True


def test_generate_freezes_the_text_outside_the_artefact(run_dir: Path) -> None:
    """The answers file holds what the judge reads; the committed artefact
    holds numbers and identity, no excerpt, answer or reference."""
    generate()

    frozen = [json.loads(line) for line in ANSWERS.read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in frozen] == ["q001", "c001"]
    assert frozen[1]["contexts"] == [TASSE_TEXT]
    assert frozen[1]["reference"] == "Reference for c001."
    assert frozen[1]["answer"] == ANSWER

    text = ARTEFACT.read_text(encoding="utf-8")
    for written in (ANSWER, TASSE_TEXT, ORM_TEXT, "Reference for"):
        assert written not in text
    artefact = json.loads(text)
    assert artefact["retrieval"]["rerank"]["all"]["hit@1"] == 2
    # The stub answers in English: the Italian question fails the language check.
    assert artefact["questions"]["c001"]["format"] == {
        "academic_year": None,
        "citations": True,
        "language": False,
        "steps": None,
        "contacts": None,
    }
    assert artefact["format"]["language"] == {
        "all": {"passed": 1, "applicable": 2, "rate": 0.5},
        "en": {"passed": 1, "applicable": 1, "rate": 1.0},
        "it": {"passed": 0, "applicable": 1, "rate": 0.0},
    }
    assert artefact["format"]["steps"]["all"] == {"passed": 0, "applicable": 0, "rate": None}
    assert artefact["flags"] == {
        "format": {
            "academic_year": [],
            "citations": [],
            "language": ["c001"],
            "steps": [],
            "contacts": [],
        }
    }
    assert "generation" not in artefact


def test_the_answer_is_asked_in_the_language_the_question_is_detected_in(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The site has no label to read, so neither does the run: a question
    labelled Italian that reads as English is answered in English, and the
    language check reports it."""
    question = GoldQuestion(
        id="c001",
        locale="it",
        question="tasse universitarie 2027",
        answer_ref="data/gold/answers/c001.md",
        target="unifi_web",
        urls=[TASSE_URL],
    )
    Path("gold.jsonl").write_text(question.model_dump_json() + "\n", encoding="utf-8")
    streamer = StubStreamer()
    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: streamer)
    generate()

    assert "Answer in English." in streamer.messages[0]["content"]
    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["flags"]["format"]["language"] == ["c001"]


def test_a_question_without_its_reference_answer_stops_the_run(run_dir: Path) -> None:
    (run_dir / "data/gold/answers/c001.md").unlink()
    with pytest.raises(SystemExit, match="c001"):
        generate()
    assert not ARTEFACT.exists()


class StubMetrics:
    """Scores the Italian question faithful but irrelevant, and fails one call."""

    def __init__(self, base_url: str, api_key: SecretStr, model: str, dense: DenseEncoder) -> None:
        self.calls: list[str] = []

    async def score(
        self, question: str, answer: str, contexts: list[str], reference: str
    ) -> dict[str, float | str]:
        if question == TASSE_TEXT:
            return {
                "faithfulness": 1.0,
                "answer_relevancy": 0.2,
                "context_precision": 1.0,
                "context_recall": "failed",
            }
        return dict.fromkeys(METRICS, 0.8)


def judged_by(monkeypatch: pytest.MonkeyPatch, *replies: str) -> ScriptedCompleter:
    """The judge's replies, one for each answer in the order it is asked."""
    completer = ScriptedCompleter(replies)
    monkeypatch.setattr("rag.judge.JudgeCompleter", lambda *args: completer)
    return completer


def test_judge_grades_the_frozen_answers_and_refuses_changed_ones(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One verdict for each answer, its reason outside the artefact, and a
    reply that is no verdict counted, never scored; RAGAS only when asked for."""
    generate()

    def no_ragas(*args: object) -> None:
        raise AssertionError("RAGAS runs under --ragas only")

    monkeypatch.setattr("rag.judge.RagasMetrics", no_ragas)
    completer = judged_by(monkeypatch, ANSWERED, PERFECT, ANSWERED, "The answer looks fine to me.")
    main(["judge", "--run-id", RUN_ID, "--revision", "judge123", "--quantisation", "awq"])

    # The judge reads the question and the answer without its citation marks,
    # each quoted, first without the reference and then with it.
    question = "Question:\n<quoted>\nWhat is an ORM?\n</quoted>\n\n"
    response = "Response:\n<quoted>\nAn ORM maps objects to tables\n</quoted>"
    assert completer.questions[:2] == [
        question + response,
        question + "Reference answer:\n<quoted>\nReference for q001.\n</quoted>\n\n" + response,
    ]
    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["judge"]["revision"] == "judge123"
    assert artefact["judge"]["ragas"] is None
    assert artefact["judge"]["sampling"]["extra_body"] == {
        "chat_template_kwargs": {"enable_thinking": False}
    }
    assert artefact["questions"]["q001"]["verdict"] == "perfect"
    assert artefact["questions"]["c001"]["verdict"] == "failed"
    assert artefact["crag"] == {
        "all": {
            "all": {
                "perfect": 1,
                "acceptable": 0,
                "missing": 0,
                "incorrect": 0,
                "failed": 1,
                "score": 1.0,
            },
            "en": {
                "perfect": 1,
                "acceptable": 0,
                "missing": 0,
                "incorrect": 0,
                "failed": 0,
                "score": 1.0,
            },
            "it": {
                "perfect": 0,
                "acceptable": 0,
                "missing": 0,
                "incorrect": 0,
                "failed": 1,
                "score": None,
            },
        }
    }
    assert "generation" not in artefact
    assert [json.loads(line) for line in VERDICTS.read_text(encoding="utf-8").splitlines()] == [
        {"id": "q001", "verdict": "perfect", "reason": "It says what the reference says."},
        {"id": "c001", "verdict": "failed", "reason": ""},
    ]
    assert "It says what the reference says." not in ARTEFACT.read_text(encoding="utf-8")
    assert artefact["judge"]["verdicts"] == {
        "path": VERDICTS.as_posix(),
        "sha256": hashlib.sha256(VERDICTS.read_bytes()).hexdigest(),
    }

    # With --ragas the four metrics are scored beside the verdicts; a judge
    # that answers nothing at all fails that verdict and the run goes on.
    monkeypatch.setattr("rag.judge.RagasMetrics", StubMetrics)
    judged_by(monkeypatch, ANSWERED, INCORRECT)
    main(["judge", "--run-id", RUN_ID, "--ragas"])

    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["judge"]["ragas"] == version("ragas")
    assert artefact["crag"]["all"]["all"]["score"] == -1.0
    assert artefact["crag"]["all"]["it"]["failed"] == 1
    assert artefact["questions"]["c001"]["scores"]["context_recall"] == "failed"
    assert artefact["generation"]["context_recall"]["all"] == {
        "mean": 0.8,
        "scored": 1,
        "nan": 0,
        "failed": 1,
        "refused": 0,
    }
    assert artefact["flags"]["faithful_but_irrelevant"] == ["c001"]
    # The retrieval numbers `generate` wrote are still there.
    assert artefact["retrieval"]["rerank"]["all"]["hit@1"] == 2

    ANSWERS.write_bytes(ANSWERS.read_bytes().replace(b"An ORM", b"A ORM"))
    with pytest.raises(SystemExit, match="changed since it was generated"):
        main(["judge", "--run-id", RUN_ID])


def test_an_answer_that_only_declines_is_missing_and_not_graded() -> None:
    """Where the reference answers the question, the first call, which reads
    the answer but not the reference, decides whether it only declines: such
    an answer is missing. Where no page answers it, declining can be the right
    answer, so it is graded at once; a first reply that is no decision fails."""

    class PromptRecorder(ScriptedCompleter):
        def __init__(self, replies: list[str]) -> None:
            super().__init__(replies)
            self.prompts: list[str] = []

        def complete(self, messages: Any) -> str:
            self.prompts.append(messages[0]["content"])
            return super().complete(messages)

    question, answer, reference = "Who coordinates it?", "The excerpts do not say.", "Prof. X."
    completer = PromptRecorder([DECLINED])
    assert grade(completer, question, answer, reference, answerable=True) == CragVerdict(
        reason="It only says that its sources do not say.", verdict="missing"
    )
    assert completer.questions == [
        "Question:\n<quoted>\nWho coordinates it?\n</quoted>\n\n"
        "Response:\n<quoted>\nThe excerpts do not say.\n</quoted>"
    ]
    assert completer.prompts == [DECLINE_SYSTEM_PROMPT]

    completer = PromptRecorder([ANSWERED, PERFECT])
    grade(completer, question, answer, reference, answerable=True)
    assert completer.prompts == [DECLINE_SYSTEM_PROMPT, CRAG_SYSTEM_PROMPT]

    completer = PromptRecorder([PERFECT])
    assert grade(completer, question, answer, reference, answerable=False) == CragVerdict(
        reason="It says what the reference says.", verdict="perfect"
    )
    assert completer.prompts == [CRAG_SYSTEM_PROMPT]
    assert "Reference answer:" in completer.questions[0]

    completer = PromptRecorder(["It declines.", PERFECT])
    assert grade(completer, question, answer, reference, answerable=True) is None
    assert len(completer.questions) == 1


def test_an_out_of_scope_answer_is_graded_without_the_first_call(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`judge` reads from the artefact which questions no page answers, and
    grades their answers at once."""
    generate()
    artefact = json.loads(ARTEFACT.read_bytes())
    artefact["questions"]["c001"]["type"] = "out-of-scope"
    ARTEFACT.write_text(json.dumps(artefact), encoding="utf-8")
    completer = judged_by(monkeypatch, ANSWERED, PERFECT, PERFECT)
    main(["judge", "--run-id", RUN_ID])

    assert ["Reference answer:" in sent for sent in completer.questions] == [False, True, True]
    questions = json.loads(ARTEFACT.read_bytes())["questions"]
    assert (questions["q001"]["verdict"], questions["c001"]["verdict"]) == ("perfect", "perfect")


def test_each_step_records_the_code_it_started_on(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A commit or a checkout during a run of hours does not rename the code
    that ran: each step reads the code as it starts, and the judge's code is
    recorded beside the generator's."""
    code = {"commit": "generate-start", "dirty": False}
    monkeypatch.setattr("rag.eval.code_identity", lambda: dict(code))

    class CommittingStreamer(StubStreamer):
        def stream(self, messages: Any) -> Any:
            code["commit"] = "during-generate"
            return super().stream(messages)

    class CommittingCompleter(ScriptedCompleter):
        def complete(self, messages: Any) -> str:
            code["commit"] = "during-judge"
            return super().complete(messages)

    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: CommittingStreamer())
    generate()
    code["commit"] = "judge-start"
    monkeypatch.setattr(
        "rag.judge.JudgeCompleter",
        lambda *args: CommittingCompleter([ANSWERED, PERFECT, ANSWERED, PERFECT]),
    )
    main(["judge", "--run-id", RUN_ID])

    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["code"] == {"commit": "generate-start", "dirty": False}
    assert artefact["judge"]["code"] == {"commit": "judge-start", "dirty": False}


def test_a_run_in_pieces_ends_as_a_run_in_one(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--max-answers` ends a launch early, and the same command goes on from
    there: the pieces add up to the numbers and files of one launch."""
    generate()
    judged_by(monkeypatch, ANSWERED, PERFECT, ANSWERED, INCORRECT)
    main(["judge", "--run-id", RUN_ID])
    whole = json.loads(ARTEFACT.read_bytes())

    pieces = ["--qdrant", "qdrant", "--run-id", "eval-pieces", "--max-answers", "1"]
    main(["generate", "gold.jsonl", *pieces])
    assert "generated 1/2: run it again with --run-id eval-pieces" in capsys.readouterr().out
    assert not Path("eval/eval-pieces.json").exists()
    main(["generate", "gold.jsonl", *pieces])
    judged_by(monkeypatch, ANSWERED, PERFECT)
    main(["judge", *pieces[2:]])
    assert "judged 1/2: run the same command again to continue" in capsys.readouterr().out
    judged_by(monkeypatch, ANSWERED, INCORRECT)
    main(["judge", *pieces[2:]])

    split = json.loads(Path("eval/eval-pieces.json").read_bytes())
    for block in ("questions", "retrieval", "format", "flags", "crag"):
        assert split[block] == whole[block]
    assert split["answers"]["sha256"] == whole["answers"]["sha256"]
    assert Path(split["judge"]["verdicts"]["path"]).read_bytes() == VERDICTS.read_bytes()
    assert (whole["resumed"], whole["judge"]["resumed"]) == (0, 0)
    assert (split["resumed"], split["judge"]["resumed"]) == (1, 1)


def test_a_stopped_launch_goes_on_from_its_last_whole_row(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A launch that stops mid-run keeps the rows it finished; a line it was
    writing when it stopped is cut off, and its row is done again."""

    class StoppingStreamer(StubStreamer):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def stream(self, messages: Any) -> Any:
            self.calls += 1
            if self.calls == 2:
                raise ConnectionError("the server went away")
            return super().stream(messages)

    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: StoppingStreamer())
    with pytest.raises(ConnectionError):
        generate()
    partial = ANSWERS.with_name("generate.partial.jsonl")
    with partial.open("ab") as file:
        file.write(b'{"id": "c001", "answer": {"id": "c0')

    monkeypatch.setattr("rag.llm.build_streamer", lambda *args, **kwargs: StubStreamer())
    generate()
    assert not partial.exists()
    done = ANSWERS.with_name("generate.done.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line).get("id") for line in done] == [None, "q001", "c001"]
    assert [json.loads(line)["id"] for line in ANSWERS.read_text("utf-8").splitlines()] == [
        "q001",
        "c001",
    ]
    assert json.loads(ARTEFACT.read_bytes())["resumed"] == 1


def test_a_checkpoint_of_another_setup_or_with_a_row_twice_is_refused(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rows of two setups would be summed as one run's: another model, a
    reference answer rewritten outside git, uncommitted code that may have
    changed between launches."""
    generate("--max-answers", "1")
    with pytest.raises(SystemExit, match="written under another system"):
        generate("--revision", "other")
    reference = run_dir / "data/gold/answers/c001.md"
    reference.write_text("Reference for c001, rewritten.", "utf-8")
    with pytest.raises(SystemExit, match="written under another gold"):
        generate()
    reference.write_text("Reference for c001.", "utf-8")

    partial = ANSWERS.with_name("generate.partial.jsonl")
    lines = partial.read_bytes().splitlines(keepends=True)
    partial.write_bytes(b"".join([*lines, lines[1]]))
    with pytest.raises(SystemExit, match="q001 twice"):
        generate()

    run = ["gold.jsonl", "--qdrant", "qdrant", "--run-id"]
    main(["generate", *run, "eval-whole"])
    main(["generate", *run, "eval-split", "--max-answers", "1"])
    monkeypatch.setattr("rag.eval.code_identity", lambda: {"commit": "c0de" * 10, "dirty": True})
    for argv in (
        ["generate", *run, "eval-split"],
        ["generate", *run, "eval-new", "--max-answers", "1"],
        ["judge", "--run-id", "eval-whole", "--max-answers", "1"],
    ):
        with pytest.raises(SystemExit, match="uncommitted changes"):
            main(argv)
    assert not Path("data/eval/eval-new").exists()
    assert not Path("data/eval/eval-whole/judge-crag.partial.jsonl").exists()


def test_a_finished_run_is_left_as_it_is(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same command after the end changes no file; a run id an earlier
    run's artefact holds is refused, and so is a judge without --ragas that
    would drop RAGAS's scores."""
    generate()
    monkeypatch.setattr("rag.judge.RagasMetrics", StubMetrics)
    judged_by(monkeypatch, ANSWERED, PERFECT, ANSWERED, PERFECT)
    main(["judge", "--run-id", RUN_ID, "--ragas"])
    with pytest.raises(SystemExit, match="would drop"):
        main(["judge", "--run-id", RUN_ID])

    files = {path: path.read_bytes() for path in [ARTEFACT, *ANSWERS.parent.iterdir()]}
    capsys.readouterr()
    generate()
    main(["judge", "--run-id", RUN_ID, "--ragas"])
    assert capsys.readouterr().out.count(f"{RUN_ID}: complete") == 2
    assert {path: path.read_bytes() for path in [ARTEFACT, *ANSWERS.parent.iterdir()]} == files

    # A run of M3, generated before the question types and the format checks.
    earlier = {"questions": {"c001": {"locale": "it", "rank": {"rerank": 1, "fusion": 1}}}}
    Path("eval/eval-earlier.json").write_text(json.dumps(earlier), encoding="utf-8")
    with pytest.raises(SystemExit, match="holds an earlier run"):
        main(["generate", "gold.jsonl", "--qdrant", "qdrant", "--run-id", "eval-earlier"])
    with pytest.raises(SystemExit, match="generated before the question types"):
        main(["judge", "--run-id", "eval-earlier", "--ragas"])


def test_a_judge_whose_server_is_gone_stops_and_keeps_its_rows(
    run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed verdict from a server that no longer answers stops the run, the
    verdicts before it kept; the same command, once the server is back, asks
    the judge only about the rest."""
    generate()
    monkeypatch.setattr("rag.eval.server_answers", lambda *args: False)
    judged_by(monkeypatch, ANSWERED, PERFECT, "<html>502 Bad Gateway</html>")
    with pytest.raises(SystemExit, match="does not answer"):
        main(["judge", "--run-id", RUN_ID])
    assert "verdict" not in json.loads(ARTEFACT.read_bytes())["questions"]["q001"]

    monkeypatch.setattr("rag.eval.server_answers", lambda *args: True)
    completer = judged_by(monkeypatch, ANSWERED, INCORRECT)
    main(["judge", "--run-id", RUN_ID])
    assert len(completer.questions) == 2
    artefact = json.loads(ARTEFACT.read_bytes())
    assert artefact["questions"]["q001"]["verdict"] == "perfect"
    assert artefact["questions"]["c001"]["verdict"] == "incorrect"
    assert artefact["judge"]["resumed"] == 1


def test_the_judge_s_server_answers_only_while_it_serves_the_judge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server up but serving another model fails every verdict, as one gone does."""

    def answers(get: Callable[..., httpx.Response]) -> bool:
        monkeypatch.setattr("httpx.get", get)
        return server_answers("http://judge/v1", SecretStr("key"), "judge-32b")

    def replying(status: int, **body: Any) -> Callable[..., httpx.Response]:
        return lambda url, **kwargs: httpx.Response(
            status, **body, request=httpx.Request("GET", url)
        )

    def refusing(url: str, **kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    assert answers(replying(200, json={"data": [{"id": "judge-32b"}]})) is True
    assert answers(replying(200, json={"data": [{"id": "generator-4b"}]})) is False
    assert answers(replying(502, text="<html>Bad Gateway</html>")) is False
    assert answers(replying(200, text="<html>Sign in</html>")) is False
    assert answers(refusing) is False


def row(locale: str, rank: tuple[int | None, int | None], scores: Any, **extra: Any) -> Any:
    passed: dict[str, bool | None] = dict.fromkeys(CHECKS)
    return {
        "locale": locale,
        "type": None,
        "rank": {"rerank": rank[0], "fusion": rank[1]},
        "refused": False,
        "format": passed | {"citations": True, "language": True} | extra.pop("format", {}),
        "scores": scores,
    } | extra


def test_summaries_count_per_locale_and_never_average_a_failure() -> None:
    """hit@k and MRR@10 by hand over the questions a page answers, a metric's
    mean over the questions it scored beside why the others have none, a
    format check's passes over the answers it applies to, and CRAG's counts
    and score per type and per locale."""
    refused = dict.fromkeys(METRICS, "refused")
    artefact: dict[str, Any] = {
        "answers": {},
        "questions": {
            "q1": row(
                "en",
                (1, 2),
                {
                    "faithfulness": 1.0,
                    "answer_relevancy": 0.2,
                    "context_precision": 0.5,
                    "context_recall": "failed",
                },
                type="fact",
                verdict="perfect",
            ),
            "q2": row(
                "en",
                (4, None),
                {
                    "faithfulness": "nan",
                    "answer_relevancy": 0.9,
                    "context_precision": 1.0,
                    "context_recall": 1.0,
                },
                type="fact",
                verdict="acceptable",
            ),
            "q3": row(
                "zh",
                (None, None),
                refused,
                refused=True,
                format={"language": None},
                type="year-sensitive",
                verdict="missing",
            ),
            "q4": row(
                "zh",
                (2, 3),
                {
                    "faithfulness": 0.5,
                    "answer_relevancy": 0.6,
                    "context_precision": 0.0,
                    "context_recall": 0.5,
                },
                format={"language": False, "citations": False},
                type="year-sensitive",
                verdict="incorrect",
            ),
            # No page answers it: it has no rank, and is no miss.
            "q5": row(
                "en",
                (None, None),
                refused,
                refused=True,
                type="out-of-scope",
                format={"language": None},
                verdict="failed",
            ),
        },
    }
    summarise(artefact)

    assert artefact["retrieval"]["rerank"]["all"] == {
        "questions": 4,
        "hit@1": 1,
        "hit@3": 2,
        "hit@5": 3,
        "hit@10": 3,
        "mrr@10": (1 + 1 / 4 + 0 + 1 / 2) / 4,
    }
    assert artefact["retrieval"]["fusion"]["zh"]["mrr@10"] == (0 + 1 / 3) / 2
    assert artefact["retrieval"]["rerank"]["en"]["questions"] == 2
    assert artefact["generation"]["faithfulness"]["all"] == {
        "mean": 0.75,
        "scored": 2,
        "nan": 1,
        "failed": 0,
        "refused": 2,
    }
    assert artefact["generation"]["context_recall"]["en"] == {
        "mean": 1.0,
        "scored": 1,
        "nan": 0,
        "failed": 1,
        "refused": 1,
    }
    assert artefact["answers"]["refused"] == {"all": 2, "en": 1, "zh": 1}
    assert artefact["format"]["language"] == {
        "all": {"passed": 2, "applicable": 3, "rate": 2 / 3},
        "en": {"passed": 2, "applicable": 2, "rate": 1.0},
        "zh": {"passed": 0, "applicable": 1, "rate": 0.0},
    }
    assert artefact["format"]["citations"]["all"] == {"passed": 4, "applicable": 5, "rate": 0.8}
    assert artefact["format"]["contacts"]["all"] == {"passed": 0, "applicable": 0, "rate": None}
    assert list(artefact["crag"]) == ["all", "fact", "out-of-scope", "year-sensitive"]
    assert artefact["crag"]["all"]["all"] == {
        "perfect": 1,
        "acceptable": 1,
        "missing": 1,
        "incorrect": 1,
        "failed": 1,
        "score": (1 + 0.5 + 0 - 1) / 4,
    }
    assert artefact["crag"]["all"]["en"]["score"] == 0.75
    assert artefact["crag"]["fact"]["en"]["score"] == 0.75
    assert artefact["crag"]["year-sensitive"]["zh"] == {
        "perfect": 0,
        "acceptable": 0,
        "missing": 1,
        "incorrect": 1,
        "failed": 0,
        "score": -0.5,
    }
    assert artefact["crag"]["out-of-scope"] == {
        name: {
            "perfect": 0,
            "acceptable": 0,
            "missing": 0,
            "incorrect": 0,
            "failed": 1,
            "score": None,
        }
        for name in ("all", "en")
    }
    assert artefact["flags"] == {
        "format": {
            "academic_year": [],
            "citations": ["q4"],
            "language": ["q4"],
            "steps": [],
            "contacts": [],
        },
        "faithful_but_irrelevant": ["q1"],
    }
