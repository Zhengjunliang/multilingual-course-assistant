"""The gold smoke check is the M2 tuning signal: a hit must mean the right
file AND the right page inside the chunk's span, and the CLI must report a
rate that survives an empty index without dividing by zero."""

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from pydantic import SecretStr
from test_agent import ScriptedCompleter
from test_index import StubDense, StubSparse, make_chunk
from test_search import ORM_TEXT, TASSE_TEXT, TASSE_URL, KeywordReranker, make_web_chunk

from rag.chunk import Chunk, EditionKey, chunk_id_of
from rag.gold import (
    EVAL_SCOPE,
    GoldQuestion,
    first_hit_rank,
    is_hit,
    load_gold,
    main,
    missing_answer_refs,
    parallel_errors,
    routing_report,
)
from rag.goldchat import find_personal_data
from rag.index import WEB_COLLECTION, ensure_collection, index_chunks, open_client
from rag.search import Hit


def other_scope_editions() -> list[Chunk]:
    """A passage of every edition the evaluation scope pins besides
    `make_chunk`'s, unrelated to any question, so that the edition guard lets
    a run through."""
    sha = "cd" * 32
    passage = make_chunk(
        0, "Gauss's law ties the flux through a closed surface to the charge inside."
    )
    return [
        passage.model_copy(
            update={
                "course": key.course,
                "academic_year": key.academic_year,
                "source_file": "other.pdf",
                "source_sha256": sha,
                "chunk_id": chunk_id_of(key, sha, "classic", 0),
            }
        )
        for key in EVAL_SCOPE
        if key != EditionKey("B028451", "2025-2026")
    ]


def make_question(page: int = 1) -> GoldQuestion:
    return GoldQuestion(
        id="q001",
        locale="en",
        question="What is an ORM?",
        source_file="deck.pdf",
        page=page,
        answer_ref="data/gold/answers/q001.md",
    )


def test_hit_requires_both_file_and_page_span() -> None:
    hits = [Hit(chunk=make_chunk(0, ORM_TEXT), score=1.0)]  # deck.pdf, pages=[1]
    assert is_hit(make_question(page=1), hits)
    assert not is_hit(make_question(page=7), hits)
    assert not is_hit(make_question(page=1), [])


def test_the_rank_is_the_first_hit_that_answers_counted_from_one() -> None:
    # deck.pdf pages 1, 2, 3, 2: page 2 answers first at rank 2, not at rank 4.
    hits = [Hit(chunk=make_chunk(index, ORM_TEXT), score=1.0) for index in (0, 1, 2, 1)]
    assert first_hit_rank(make_question(page=1), hits) == 1
    assert first_hit_rank(make_question(page=2), hits) == 2
    assert first_hit_rank(make_question(page=3), hits) == 3
    assert first_hit_rank(make_question(page=7), hits) is None


def test_target_defaults_to_slides() -> None:
    assert make_question().target == "slides"
    assert make_question().urls == []


def make_campus_question() -> GoldQuestion:
    return GoldQuestion(
        id="c001",
        locale="en",
        question="How do I apply for graduation?",
        answer_ref="data/gold/answers/c001.md",
        target="unifi_web",
        urls=["https://www.ingegneria.unifi.it/vp-185-per-laurearsi.html"],
    )


def test_campus_hit_scores_by_url_not_by_page() -> None:
    """A question carrying `urls` dispatches to URL matching (trailing-slash
    insensitive); slides chunks (url=None) can never satisfy it."""
    web_chunk = make_chunk(0, ORM_TEXT).model_copy(
        update={
            "kind": "web",
            "course": "ingegneria",
            "academic_year": None,
            "url": "https://www.ingegneria.unifi.it/vp-185-per-laurearsi.html/",
        }
    )
    assert is_hit(make_campus_question(), [Hit(chunk=web_chunk, score=1.0)])
    assert not is_hit(make_campus_question(), [Hit(chunk=make_chunk(0, ORM_TEXT), score=1.0)])
    slides_first = [Hit(chunk=make_chunk(0, ORM_TEXT), score=1.0), Hit(chunk=web_chunk, score=0.5)]
    assert first_hit_rank(make_campus_question(), slides_first) == 2


def test_missing_answer_refs_lists_dangling_ids(tmp_path: Path) -> None:
    present = tmp_path / "data" / "gold" / "answers" / "q001.md"
    present.parent.mkdir(parents=True)
    present.write_text("answer", encoding="utf-8")
    q1 = make_question()
    q2 = q1.model_copy(update={"id": "q002", "answer_ref": "data/gold/answers/q002.md"})
    assert missing_answer_refs([q1, q2], tmp_path) == ["q002"]


def test_gold_file_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "smoke.jsonl"
    path.write_text(make_question().model_dump_json() + "\n\n", encoding="utf-8")
    assert load_gold(path) == [make_question()]


GOLD_DIR = Path(__file__).resolve().parent.parent / "gold"
# The two sets promoted from rag.golddraft, whose ids it numbers from 1 on every run.
DRAFTED_PREFIXES = {"campus.jsonl": "c", "campus-autogrow.jsonl": "g"}


def committed_question_sets() -> dict[str, list[dict[str, object]]]:
    """Every committed gold file whose rows carry an `id`; the relevance-gate labels do not."""
    sets = {}
    for path in sorted(GOLD_DIR.glob("*.jsonl")):
        lines = path.read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
        if rows and "id" in rows[0]:
            sets[path.name] = rows
    return sets


def test_each_gold_set_keeps_its_own_id_prefix_and_answer_files() -> None:
    """Answers live in one directory, named by id: two sets sharing a prefix
    overwrite each other's answers there, and nothing else notices."""
    sets = committed_question_sets()
    prefixes = {}
    for name, rows in sets.items():
        found = {str(row["id"])[0] for row in rows}
        assert len(found) == 1, f"{name} mixes id prefixes {sorted(found)}"
        prefixes[name] = found.pop()
    assert len(set(prefixes.values())) == len(prefixes), prefixes
    for name, prefix in prefixes.items():
        if name not in DRAFTED_PREFIXES:
            assert prefix not in DRAFTED_PREFIXES.values(), f"{name} uses a drafted prefix"
    ids = [row["id"] for rows in sets.values() for row in rows]
    assert len(ids) == len(set(ids))
    # One answer for each base question, which its three rows share, or for each row.
    refs = {
        row.get("base") or row["id"]: row["answer_ref"] for rows in sets.values() for row in rows
    }
    assert len(set(refs.values())) == len(refs)


def parallel_rows() -> list[GoldQuestion]:
    """One answerable campus base question, asked in the three locales."""
    return [
        GoldQuestion(
            id=f"r001-{locale}",
            locale=locale,
            question=question,
            answer_ref="data/gold/answers/r001.md",
            target="unifi_web",
            urls=[TASSE_URL],
            base="r001",
            source="real",
            type="fact",
        )
        for locale, question in (
            ("it", "quanto si paga di tasse"),
            ("en", "how much are the fees"),
            ("zh", "学费是多少"),
        )
    ]


def test_a_base_question_is_three_rows_alike_but_for_their_wording(tmp_path: Path) -> None:
    rows = parallel_rows()
    it, en, zh = rows
    # A row of an earlier set declares nothing and is left alone.
    assert parallel_errors([*rows, make_question()]) == []

    assert parallel_errors([it, en]) == [
        "r001: rows in ['en', 'it'], not one in each of ['en', 'it', 'zh']"
    ]
    assert parallel_errors([it, en, zh.model_copy(update={"type": "procedure"})]) == [
        "r001: its rows disagree on type"
    ]
    assert parallel_errors([it, en, zh.model_copy(update={"answer_ref": "elsewhere.md"})]) == [
        "r001: its rows disagree on answer_ref"
    ]
    assert parallel_errors([it, en, zh.model_copy(update={"id": "r001-cn"})]) == [
        "r001-cn: the id of a parallel row is <base>-<locale>"
    ]
    assert parallel_errors([make_question().model_copy(update={"source": "faq"})]) == [
        "q001: base, source and type come together"
    ]
    # A page to hit and a question no page answers contradict each other, both ways.
    unscorable = "an answerable question names its page, an out-of-scope one none"
    assert parallel_errors([row.model_copy(update={"urls": []}) for row in rows]) == [
        f"{row.id}: {unscorable}" for row in rows
    ]
    assert parallel_errors([row.model_copy(update={"type": "out-of-scope"}) for row in rows]) == [
        f"{row.id}: {unscorable}" for row in rows
    ]

    path = tmp_path / "real.jsonl"
    path.write_text("".join(row.model_dump_json() + "\n" for row in (it, en)), encoding="utf-8")
    with pytest.raises(ValueError, match="r001: rows in"):
        load_gold(path)


def test_each_base_question_of_a_committed_set_has_its_three_locales() -> None:
    for name in committed_question_sets():
        load_gold(GOLD_DIR / name)


def test_no_gold_question_carries_personal_data() -> None:
    """The repository is public and real questions come from a students' chat:
    the rule that masks the chat's candidates is the one checked here."""
    flagged = {
        str(row["id"]): found
        for rows in committed_question_sets().values()
        for row in rows
        if (found := find_personal_data(str(row["question"])))
    }
    assert flagged == {}


def test_cli_min_score_reports_how_many_sources_each_question_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    qdrant_path = tmp_path / "qdrant"
    qdrant = open_client(qdrant_path)
    ensure_collection(qdrant, StubDense().dimension())
    texts = [ORM_TEXT, "Django views render the templates.", "Merge sort splits the array."]
    index_chunks(
        qdrant,
        [make_chunk(i, text) for i, text in enumerate(texts)] + other_scope_editions(),
        StubDense(),
        StubSparse(),
    )
    qdrant.close()

    # KeywordReranker calls a text relevant when it holds the question's first
    # word: two texts answer the first question, one the second.
    questions = [
        make_question(page=1).model_copy(update={"question": "django views"}),
        make_question(page=3).model_copy(update={"id": "q002", "question": "merge sort"}),
    ]
    gold_file = tmp_path / "smoke.jsonl"
    gold_file.write_text(
        "".join(question.model_dump_json() + "\n" for question in questions), encoding="utf-8"
    )
    monkeypatch.setattr("rag.index.build_dense_encoder", lambda model_name: StubDense())
    monkeypatch.setattr("rag.index.build_sparse_encoder", StubSparse)
    monkeypatch.setattr("rag.gold.build_reranker", lambda model_name: KeywordReranker())

    main([str(gold_file), "--qdrant", str(qdrant_path), "--min-score", "0.5"])
    out = capsys.readouterr().out
    assert "hit@5: 2/2 (100%)" in out
    assert "questions by number of sources, min score 0.5: 1: 1, 2: 1" in out

    main([str(gold_file), "--qdrant", str(qdrant_path)])
    assert "questions by number of sources" not in capsys.readouterr().out


def test_cli_reports_hits_and_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    qdrant_path = tmp_path / "qdrant"
    qdrant = open_client(qdrant_path)
    ensure_collection(qdrant, StubDense().dimension())
    index_chunks(
        qdrant, [make_chunk(0, ORM_TEXT), *other_scope_editions()], StubDense(), StubSparse()
    )
    qdrant.close()

    out_of_scope = [
        row.model_copy(update={"type": "out-of-scope", "urls": []}) for row in parallel_rows()
    ]
    gold_file = tmp_path / "smoke.jsonl"
    gold_file.write_text(
        "".join(
            question.model_dump_json() + "\n"
            for question in (make_question(page=1), make_question(page=7), *out_of_scope)
        ),
        encoding="utf-8",
    )

    def stub_dense(model_name: str) -> StubDense:
        return StubDense()

    def stub_sparse() -> StubSparse:
        return StubSparse()

    monkeypatch.setattr("rag.index.build_dense_encoder", stub_dense)
    monkeypatch.setattr("rag.index.build_sparse_encoder", stub_sparse)

    main([str(gold_file), "--qdrant", str(qdrant_path), "--no-rerank"])
    out = capsys.readouterr().out
    assert "q001 HIT " in out
    assert "q001 MISS" in out
    # No page answers an out-of-scope question: it is neither searched nor a miss.
    assert "r001" not in out
    assert "hit@5: 1/2 (50%)" in out
    assert "out of scope, not searched: 3" in out


def last_year_chunk() -> Chunk:
    chunk = make_chunk(0, ORM_TEXT)
    return chunk.model_copy(
        update={
            "academic_year": "2024-2025",
            "chunk_id": chunk.chunk_id.replace("2025-2026", "2024-2025"),
        }
    )


@pytest.mark.parametrize(
    ("indexed", "missing", "present"),
    [
        # A false 0/N on every course's questions.
        pytest.param(
            [last_year_chunk()],
            ["B028451:2025-2026", "B024251:2025-2026"],
            [],
            id="another-edition-only",
        ),
        # A false 0/N on one course's questions, and the other's measured on a
        # smaller index than the scope's.
        pytest.param(
            [make_chunk(0, ORM_TEXT)], ["B024251:2025-2026"], ["B028451:2025-2026"], id="one-course"
        ),
    ],
)
def test_an_index_missing_an_edition_of_the_scope_stops_the_run(
    indexed: list[Chunk],
    missing: list[str],
    present: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    qdrant_path = tmp_path / "qdrant"
    qdrant = open_client(qdrant_path)
    ensure_collection(qdrant, StubDense().dimension())
    index_chunks(qdrant, indexed, StubDense(), StubSparse())
    qdrant.close()
    gold_file = tmp_path / "smoke.jsonl"
    gold_file.write_text(make_question().model_dump_json() + "\n", encoding="utf-8")

    def no_model(*args: object) -> None:
        raise AssertionError("the edition guard must stop the run before any model is built")

    monkeypatch.setattr("rag.index.build_dense_encoder", no_model)
    monkeypatch.setattr("rag.index.build_sparse_encoder", no_model)
    with pytest.raises(SystemExit) as stopped:
        main([str(gold_file), "--qdrant", str(qdrant_path), "--no-rerank"])
    message = str(stopped.value)
    assert all(edition in message for edition in missing)
    assert not any(edition in message for edition in present)


def test_cli_scores_each_question_against_its_target_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A campus question must be answered from unifi_web and a slides question
    from slides — within one gold file, one run (the shape of the campus
    gate). Cross-collection leakage would show as a MISS on either row."""
    qdrant_path = tmp_path / "qdrant"
    qdrant = open_client(qdrant_path)
    ensure_collection(qdrant, StubDense().dimension())
    index_chunks(
        qdrant, [make_chunk(0, ORM_TEXT), *other_scope_editions()], StubDense(), StubSparse()
    )
    ensure_collection(qdrant, StubDense().dimension(), collection=WEB_COLLECTION)
    index_chunks(qdrant, [make_web_chunk(1, TASSE_TEXT)], StubDense(), StubSparse(), WEB_COLLECTION)
    qdrant.close()

    campus = GoldQuestion(
        id="c001",
        locale="it",
        question=TASSE_TEXT,
        answer_ref="data/gold/answers/c001.md",
        target="unifi_web",
        urls=[TASSE_URL],
    )
    gold_file = tmp_path / "campus.jsonl"
    gold_file.write_text(
        make_question(page=1).model_dump_json() + "\n" + campus.model_dump_json() + "\n",
        encoding="utf-8",
    )

    def stub_dense(model_name: str) -> StubDense:
        return StubDense()

    def stub_sparse() -> StubSparse:
        return StubSparse()

    monkeypatch.setattr("rag.index.build_dense_encoder", stub_dense)
    monkeypatch.setattr("rag.index.build_sparse_encoder", stub_sparse)

    main([str(gold_file), "--qdrant", str(qdrant_path), "--no-rerank"])
    out = capsys.readouterr().out
    assert "q001 HIT " in out
    assert "c001 HIT " in out
    assert TASSE_URL in out  # campus rows report the wanted url, not file/page
    assert "hit@5: 2/2 (100%)" in out


def record_search_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Replace `rag.gold`'s `search` with a recorder and stub the encoders, so a
    run reaches the call site without an index or a model behind it."""
    calls: list[dict[str, object]] = []

    def recorder(*args: object, **kwargs: object) -> list[Hit]:
        calls.append(kwargs)
        return []

    def stub_dense(model_name: str) -> StubDense:
        return StubDense()

    def stub_sparse() -> StubSparse:
        return StubSparse()

    monkeypatch.setattr("rag.gold.search", recorder)
    monkeypatch.setattr("rag.index.build_dense_encoder", stub_dense)
    monkeypatch.setattr("rag.index.build_sparse_encoder", stub_sparse)
    return calls


@pytest.mark.parametrize(
    ("flags", "pinned"),
    [
        # A live increment written between two runs must never move a gate
        # number (the eval-isolation rule, docs/architecture.md).
        pytest.param([], ("crawl", None), id="the-crawl-snapshot-by-default"),
        # Autogrow acceptance opens the filter explicitly, and `--snapshot`
        # narrows to one ingest run; both reach `search` unchanged.
        pytest.param(
            ["--snapshot", "run-x", "--ingest-source", "live"], ("live", "run-x"), id="as-told"
        ),
        # The rule's explicit release for the acceptance run: the condition is
        # dropped rather than pointed at "live", because a question may be
        # answered by either version of a page and the exam scores what the
        # assistant can actually retrieve.
        pytest.param(["--live", "on"], (None, None), id="live-on-drops-it"),
    ],
)
def test_cli_reads_the_crawl_snapshot_unless_told_otherwise(
    flags: list[str],
    pinned: tuple[str | None, str | None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = record_search_calls(monkeypatch)
    gold_file = tmp_path / "campus.jsonl"
    gold_file.write_text(make_campus_question().model_dump_json() + "\n", encoding="utf-8")

    main([str(gold_file), "--qdrant", str(tmp_path / "qdrant"), "--no-rerank", *flags])
    capsys.readouterr()
    assert [(call["ingest_source"], call["ingest_run_id"]) for call in calls] == [pinned]
    # The edition is pinned the same way, so a switch cannot move a gate number.
    assert [call["scope"] for call in calls] == [EVAL_SCOPE]


@pytest.fixture
def live_module_off_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Eval must not so much as look at the query-time writer while `--live` is
    off: a gate number that grew its own evidence is not a gate number.

    Three doors, because they are three different objects: an `import rag.live`
    made during the run reads `sys.modules`, a module that already imported it
    reaches the real one through the `rag` package attribute, and `rag.agent`
    holds its own binding to the write entry point.
    """

    def forbid(name: str) -> object:
        raise AssertionError(f"the --live off path reached rag.live.{name}")

    class Forbidden(ModuleType):
        def __getattr__(self, name: str) -> object:
            return forbid(name)

    forbidden = Forbidden("rag.live")
    monkeypatch.setitem(sys.modules, "rag.live", forbidden)
    monkeypatch.setattr("rag.live", forbidden)
    monkeypatch.setattr("rag.agent.fetch_and_ingest", lambda *args, **kwargs: forbid("fetch"))


def test_the_live_off_guard_is_armed(live_module_off_limits: None) -> None:
    """The positive control for the test below: a sentinel nobody can trip would
    let the guard rot away unnoticed, and the test would keep passing. Each of
    the three doors is checked shut here, so removing one fails a test."""
    import rag.agent
    import rag.live

    with pytest.raises(AssertionError):
        from rag.live import fetch_and_ingest  # noqa: F401 - the import is the assertion
    with pytest.raises(AssertionError):
        _ = rag.live.fetch_and_ingest
    with pytest.raises(AssertionError):
        # Through the module dict: the binding is what door three closes, and
        # reading it this way calls the patched object rather than asking the
        # type checker to satisfy the real signature.
        vars(rag.agent)["fetch_and_ingest"]()


def test_live_off_keeps_the_crawl_filter_and_never_touches_the_live_module(
    live_module_off_limits: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default arm of the autogrow acceptance: eval scores the frozen
    snapshot and grows nothing, whether or not `--live off` is spelled out."""
    calls = record_search_calls(monkeypatch)
    gold_file = tmp_path / "campus.jsonl"
    gold_file.write_text(make_campus_question().model_dump_json() + "\n", encoding="utf-8")

    main([str(gold_file), "--qdrant", str(tmp_path / "qdrant"), "--no-rerank", "--live", "off"])
    capsys.readouterr()
    assert [call["ingest_source"] for call in calls] == ["crawl"]


def test_live_on_says_which_ingest_source_it_overrode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two flags on the same dial: silently winning would let `--live on
    --ingest-source live` be recorded as a live-only measurement it never was."""
    calls = record_search_calls(monkeypatch)
    gold_file = tmp_path / "autogrow.jsonl"
    gold_file.write_text(make_campus_question().model_dump_json() + "\n", encoding="utf-8")

    main(
        [
            str(gold_file),
            "--qdrant",
            str(tmp_path / "qdrant"),
            "--no-rerank",
            "--live",
            "on",
            "--ingest-source",
            "live",
        ]
    )
    capsys.readouterr()
    assert "--ingest-source live ignored" in caplog.text
    assert [call["ingest_source"] for call in calls] == [None]


def routed(target: str, reason: str = "routed") -> str:
    return f'{{"target": "{target}", "query": "q", "fresh": false, "reason": "{reason}"}}'


def test_routing_report_scores_exact_wide_both_and_fallback() -> None:
    """Four numbers because one cannot separate the failure modes: `both` is a
    wide hit and never an exact one, and a fallback is a `both` the model never
    actually chose."""
    campus = make_campus_question()
    questions = [
        make_question(),  # slides -> slides: exact and wide
        campus,  # unifi_web -> both: wide only
        campus.model_copy(update={"id": "c002"}),  # unifi_web -> slides: neither
        campus.model_copy(update={"id": "c003"}),  # unparsable -> fallback both: wide only
    ]
    completer = ScriptedCompleter(
        [routed("slides"), routed("both"), routed("slides"), "sorry, no JSON"]
    )

    report = routing_report(questions, completer, run_id="gold-test")
    assert [row.routed_target for row in report.rows] == ["slides", "both", "slides", "both"]
    assert report.exact == 1
    assert report.wide == 3
    assert report.both == 2
    assert report.fallback == 1
    assert [row.id for row in report.rows if row.fallback] == ["c003"]


def test_routing_report_short_circuits_before_the_retrieval_stack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`--routing` is report-only: the dense/sparse/rerank stack costs ~2.4GB of
    VRAM that a report which never retrieves anything has no use for. Passing a
    retrieval flag alongside it must be called out, or `--routing --no-rerank`
    reads as a measurement of something it never touched."""

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("the routing report must not build the retrieval stack")

    def stub_completer(
        base_url: str,
        api_key: SecretStr,
        model: str,
        temperature: float = 0.0,
        seed: int | None = None,
    ) -> ScriptedCompleter:
        assert (temperature, seed) == (0.0, 0)  # routing is pinned: greedy plus a fixed seed
        return ScriptedCompleter([routed("slides"), routed("both")])

    monkeypatch.setattr("rag.index.build_dense_encoder", boom)
    monkeypatch.setattr("rag.index.build_sparse_encoder", boom)
    monkeypatch.setattr("rag.index.open_client", boom)
    monkeypatch.setattr("rag.gold.build_reranker", boom)
    monkeypatch.setattr("rag.llm.build_completer", stub_completer)

    gold_file = tmp_path / "routing.jsonl"
    gold_file.write_text(
        make_question().model_dump_json() + "\n" + make_campus_question().model_dump_json() + "\n",
        encoding="utf-8",
    )

    main([str(gold_file), "--routing", "--no-rerank"])
    assert "retrieval flags ignored: no_rerank" in caplog.text
    out = capsys.readouterr().out
    assert re.search(r"^run_id: gold-\d{8}-\d{6}$", out, re.MULTILINE)
    assert "q001 slides -> slides" in out
    assert "c001 unifi_web -> both" in out
    assert "exact-hit: 1/2 (50%)" in out
    assert "wide-hit: 2/2 (100%)" in out
    assert "both: 1/2 (50%)" in out
    assert "fallback: 0/2 (0%)" in out

    # `--live` rides the same ignored-flags report as every retrieval flag.
    main([str(gold_file), "--routing", "--live", "on"])
    assert "retrieval flags ignored: live" in caplog.text


def test_a_routing_run_traces_each_question_under_its_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    traced: Callable[[], tuple[ReadableSpan, ...]],
) -> None:
    """A run is found in Langfuse by the id it printed: one trace per
    question, each holding the router's generation, all under that id."""
    monkeypatch.setattr(
        "rag.llm.build_completer",
        lambda *args, **kwargs: ScriptedCompleter([routed("slides"), routed("both")]),
    )
    gold_file = tmp_path / "routing.jsonl"
    gold_file.write_text(
        make_question().model_dump_json() + "\n" + make_campus_question().model_dump_json() + "\n",
        encoding="utf-8",
    )

    main([str(gold_file), "--routing", "--run-id", "gold-baseline"])
    assert "run_id: gold-baseline" in capsys.readouterr().out

    spans = traced()
    roots = [span for span in spans if span.name == "routing"]
    tagged = [
        tuple(
            json.loads(str(dict(root.attributes or {})[f"langfuse.trace.metadata.{key}"]))
            for key in ("run_id", "question_id")
        )
        for root in roots
    ]
    assert sorted(tagged) == [("gold-baseline", "c001"), ("gold-baseline", "q001")]
    decisions = [span for span in spans if span.name == "RouteDecision"]
    assert sorted(span.parent.span_id for span in decisions if span.parent) == sorted(
        root.context.span_id for root in roots if root.context
    )
    # No session: that is how the reconciliation tells a site answer's trace,
    # which it deletes once its conversation is gone (apps/qa/traces.py).
    assert not any("session.id" in dict(span.attributes or {}) for span in spans)
