"""rag.calibration: the answers #21 labels, the sheet they are labelled on, and
the judge's agreement with the labels."""

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from rag.calibration import alpha, judge_sample, ordinal
from rag.eval import main
from rag.gold import load_gold

# gold/README.md, section "judge-answers.jsonl", on gold/real.jsonl's 50 base
# questions: the answers of the baseline run m3-real-run1 that are labelled.
REAL_SAMPLE = [
    *("r003-it", "r039-it", "r004-it", "r027-it", "r034-it"),
    *("r026-it", "r012-it", "r044-it", "r040-it", "r033-it"),
    *("r018-en", "r030-en", "r011-en", "r017-en", "r036-en"),
    *("r019-en", "r029-en", "r025-en", "r009-en", "r023-en"),
    *("r016-zh", "r024-zh", "r037-zh", "r048-zh", "r031-zh"),
    *("r008-zh", "r028-zh", "r049-zh", "r005-zh", "r014-zh"),
]
RUN_ID = "calibration-test"


def test_the_sample_is_thirty_base_questions_ten_in_each_locale() -> None:
    questions = {row.id: {"base": row.base} for row in load_gold(Path("gold/real.jsonl"))}
    sample = judge_sample(questions)

    assert sample == REAL_SAMPLE
    assert len({answer_id.rsplit("-", 1)[0] for answer_id in sample}) == 30
    assert Counter(answer_id.rsplit("-", 1)[1] for answer_id in sample) == {
        "it": 10,
        "en": 10,
        "zh": 10,
    }
    with pytest.raises(ValueError, match="29 base questions"):
        judge_sample({f"b{n:03}-it": {"base": f"b{n:03}"} for n in range(29)})


def test_the_label_sheet_holds_what_the_judge_reads_and_keeps_a_sheet_already_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    answers = tmp_path / "data/eval" / RUN_ID / "answers.jsonl"
    answers.parent.mkdir(parents=True)
    rows = [
        {
            "id": f"b{n:03}-{locale}",
            "locale": locale,
            "question": f"Question {n} in {locale}?",
            "reference": f"# b{n:03}\n\nReference {n}.\n",
            "contexts": ["The excerpt the judge never sees."],
            "answer": f"Answer {n} in {locale} [1].",
            "refused": False,
        }
        for n in range(1, 31)
        for locale in ("it", "en", "zh")
    ]
    answers.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    artefact = {
        "answers": {
            "path": answers.relative_to(tmp_path).as_posix(),
            "sha256": hashlib.sha256(answers.read_bytes()).hexdigest(),
        },
        "questions": {
            row["id"]: {
                "base": row["id"][:4],
                "type": "year-sensitive",
                "format": {},
                "verdict": "incorrect",
            }
            for row in rows
        },
    }
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / f"{RUN_ID}.json").write_text(json.dumps(artefact), encoding="utf-8")

    main(["label-sheet", "--run-id", RUN_ID])

    sheet = (answers.parent / "label-sheet.md").read_text(encoding="utf-8")
    sample = judge_sample(artefact["questions"])
    first = next(row for row in rows if row["id"] == sample[0])
    assert f"## 1 / 30 · {sample[0]}\n" in sheet
    assert first["question"] in sheet
    assert first["reference"].strip() in sheet
    assert first["answer"].removesuffix(" [1].") + "." in sheet
    assert sheet.count("label:\n") == 30
    for withheld in ("[1]", "excerpt the judge never sees", "year-sensitive", "verdict"):
        assert withheld not in sheet

    # A second run would overwrite the labels: it refuses.
    (answers.parent / "label-sheet.md").write_text("label: perfect", encoding="utf-8")
    with pytest.raises(SystemExit, match="may hold labels"):
        main(["label-sheet", "--run-id", RUN_ID])
    assert (answers.parent / "label-sheet.md").read_text(encoding="utf-8") == "label: perfect"


@pytest.mark.parametrize(
    ("difference", "published"),
    [
        (lambda margins, one, other: float(one != other), 0.743),
        (ordinal, 0.815),
        (lambda margins, one, other: float((one - other) ** 2), 0.849),
    ],
    ids=["nominal", "ordinal", "interval"],
)
def test_alpha_gives_the_published_values(
    difference: Callable[[Sequence[float], int, int], float], published: float
) -> None:
    """The worked example of Krippendorff's *Computing Krippendorff's
    Alpha-Reliability* (2011): four observers, twelve units, ratings missing."""
    observers = [
        [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
        [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
        [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
        [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
    ]
    units = [
        [rating - 1 for rating in unit if rating is not None]
        for unit in zip(*observers, strict=True)
    ]
    value = alpha(units, 5, difference)
    assert value is not None
    assert round(value, 3) == published


def test_alpha_is_undefined_when_every_rating_is_the_same() -> None:
    assert alpha([(1, 1), (1, 1)], 4) is None


def test_the_judge_is_measured_against_labels_frozen_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    replies = {"log": "abc1234", "status": ""}
    monkeypatch.setattr("rag.calibration.git", lambda command, *args: replies[command])
    questions: dict[str, dict[str, object]] = {
        f"b{n:03}-{locale}": {"base": f"b{n:03}", "type": "fact", "format": {}}
        for n in range(1, 31)
        for locale in ("it", "en", "zh")
    }
    sample = judge_sample(questions)
    artefact = tmp_path / "eval" / f"{RUN_ID}.json"
    artefact.parent.mkdir()
    labels = Path("labels.jsonl")

    def measure(verdicts: dict[str, str], labelled: Sequence[str] = sample) -> list[str]:
        """Every answer labelled acceptable, and graded so unless `verdicts` says otherwise."""
        rows = {
            key: row | {"verdict": verdicts.get(key, "acceptable")}
            for key, row in questions.items()
        }
        artefact.write_text(json.dumps({"questions": rows}), encoding="utf-8")
        labels.write_text(
            "".join(
                json.dumps(
                    {"run_id": RUN_ID, "id": key, "label": "acceptable", "note": f"Why {key}."}
                )
                + "\n"
                for key in labelled
            ),
            encoding="utf-8",
        )
        main(["measure-judge", labels.as_posix()])
        return capsys.readouterr().out.splitlines()

    generous, severe, worst, ungraded = sample[:4]
    lines = measure(
        {generous: "perfect", severe: "missing", worst: "incorrect", ungraded: "failed"}
    )
    assert lines[0] == f"{generous} acceptable -> perfect [Why {generous}.]"
    assert lines[3] == f"{ungraded} acceptable -> failed [Why {ungraded}.]"
    assert lines[4] == f"{sample[4]} acceptable -> acceptable"
    assert lines[30].split() == ["label", "perfect", "acceptable", "missing", "incorrect", "all"]
    assert lines[32].split() == ["acceptable", "1", "26", "1", "1", "29"]
    assert lines[35].split() == ["all", "1", "26", "1", "1", "29"]
    assert "the judge is more generous: 1, more severe: 2" in lines
    assert "alpha, ordinal, four levels: 0.011" in lines
    assert "alpha, ordinal, three levels: -0.018" in lines
    assert f"failed: {ungraded}" in lines
    assert "labels: labels.jsonl, commit abc1234" in lines
    assert lines[-2:] == ["agreement, perfect and acceptable as one: 27/29", "agreement: 26/29"]

    with pytest.raises(SystemExit, match="does not label the answers drawn"):
        measure({}, sample[1:])
    replies["status"] = " M labels.jsonl"
    with pytest.raises(SystemExit, match="not committed as it stands"):
        measure({})
    replies |= {"status": "", "log": ""}
    with pytest.raises(SystemExit, match="not committed as it stands"):
        measure({})
    replies["log"] = "abc1234"
    artefact.write_text(json.dumps({"questions": questions}), encoding="utf-8")
    labels.write_text(
        "".join(
            json.dumps({"run_id": RUN_ID, "id": key, "label": "missing", "note": ""}) + "\n"
            for key in sample
        ),
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="holds no verdicts"):
        main(["measure-judge", labels.as_posix()])
