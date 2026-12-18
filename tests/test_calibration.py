"""rag.calibration: the answers #21 labels, and the sheet they are labelled on."""

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from rag.calibration import judge_sample
from rag.eval import main
from rag.gold import load_gold

# gold/README.md, section "judge-answers.jsonl", on gold/real.jsonl's 50 base
# questions: the answers of the baseline run m3-real-run1 the author labels.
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

    # A second run would overwrite the author's labels: it refuses.
    (answers.parent / "label-sheet.md").write_text("label: perfect", encoding="utf-8")
    with pytest.raises(SystemExit, match="may hold labels"):
        main(["label-sheet", "--run-id", RUN_ID])
    assert (answers.parent / "label-sheet.md").read_text(encoding="utf-8") == "label: perfect"
