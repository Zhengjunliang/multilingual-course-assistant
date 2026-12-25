"""rag.gap: the scores of a judged parallel run in English and Chinese against Italian."""

import json
from pathlib import Path

import pytest

from rag.eval import main
from rag.gap import ENGLISH_PAGE, interval
from rag.gold import load_gold

SITE = "https://www.unifi.it"
ENGINEERING = "https://www.ingegneria.unifi.it"
# Each base question's type, page and verdicts in Italian, English and Chinese.
RUN = {
    "b001": ("fact", f"{SITE}/en/study-us/fees", ("perfect", "incorrect", "perfect")),
    "b002": ("fact", f"{SITE}/en/node/5830", ("acceptable", "acceptable", "missing")),
    "b003": ("procedure", f"{SITE}/it/tasse", ("missing", "failed", "perfect")),
    "b004": ("out-of-scope", None, ("acceptable", "perfect", "acceptable")),
}


def write_run(judged: bool = True) -> None:
    gold: list[dict[str, object]] = []
    questions: dict[str, dict[str, object]] = {}
    for base, (kind, url, verdicts) in RUN.items():
        for locale, verdict in zip(("it", "en", "zh"), verdicts, strict=True):
            shared = {"locale": locale, "base": base, "type": kind}
            gold.append(
                shared
                | {
                    "id": f"{base}-{locale}",
                    "question": "?",
                    "answer_ref": f"data/gold/answers/{base}.md",
                    "target": "unifi_web",
                    "source": "written",
                    "urls": [url] if url else [],
                }
            )
            questions[f"{base}-{locale}"] = (
                shared | {"format": {}} | ({"verdict": verdict} if judged else {})
            )
    Path("gold.jsonl").write_text("".join(json.dumps(row) + "\n" for row in gold), "utf-8")
    Path("eval").mkdir(exist_ok=True)
    artefact = {"gold": {"path": "gold.jsonl"}, "questions": questions}
    Path("eval/gap-test.json").write_text(json.dumps(artefact), "utf-8")


def test_each_question_is_compared_with_itself_in_italian(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_run()
    main(["report", "--run-id", "gap-test"])

    english, chinese = capsys.readouterr().out.split("it -> zh")
    rows = {line[:20].strip(): line[20:].split() for line in english.splitlines()[1:]}
    # n, Italian, English, gap; then better, same, worse. b003 has no English
    # verdict, so its Italian one counts for nothing here.
    assert rows["all"][:4] == ["3", "0.67", "0.17", "-0.50"]
    assert rows["all"][-3:] == ["1", "1", "1"]
    assert rows["fact"][:4] == ["2", "0.75", "-0.25", "-1.00"]
    assert rows["procedure"] == ["0"]
    # One question alone: every resample is the question itself.
    assert rows["out-of-scope"][3:6] == ["+0.50", "[+0.50,", "+0.50]"]
    # The out-of-scope question has no page, in any language.
    assert rows["a page in English"][:4] == ["1", "1.00", "-1.00", "-2.00"]
    assert rows["no page in English"][:4] == ["1", "0.50", "0.50", "+0.00"]
    assert "page in English" not in chinese

    write_run(judged=False)
    with pytest.raises(SystemExit, match="not a judged run"):
        main(["report", "--run-id", "gap-test"])


def test_the_interval_holds_the_middle_95_percent_of_the_resampled_means() -> None:
    # Two questions give means of 0, 0.5 and 1 in a quarter, a half and a
    # quarter of the resamples: both ends lie inside the 95%.
    assert interval([0.0, 1.0]) == (0.0, 1.0)
    # Of a hundred alike but one, a resample's mean rarely reaches 0.04.
    low, high = interval([0.0] * 99 + [1.0])
    assert low == 0.0
    assert 0.02 <= high <= 0.04
    # Ten in a hundred: the ends a 90% or a 99% interval would not share.
    assert interval([0.0] * 90 + [1.0] * 10) == (0.04, 0.16)


@pytest.mark.parametrize(
    ("url", "english"),
    [
        (f"{SITE}/en/study-us/orientation/open-day", True),
        (f"{SITE}/en/node/5830", False),
        (
            f"{SITE}/en/study-us/your-learning-path/offices-and-services/forms-and-certificates",
            False,
        ),
        (f"{SITE}/it/studia-con-noi", False),
        (f"{ENGINEERING}/p538.html", True),
        (f"{ENGINEERING}/vp-537-examination-sessions.html", True),
        (f"{ENGINEERING}/index.php?module=CMpro&func=viewpage&pageid=538&newlang=eng", True),
        (f"{ENGINEERING}/index.php?module=CMpro&func=viewpage&pageid=386&newlang=ita", False),
        (f"{ENGINEERING}/p386.html", False),
    ],
)
def test_a_page_in_english_is_told_by_its_text_not_its_path(url: str, english: bool) -> None:
    assert bool(ENGLISH_PAGE.search(url)) is english


def test_thirty_two_campus_questions_have_a_page_in_english() -> None:
    answerable = [row for row in load_gold(Path("gold/real.jsonl")) if row.answerable and row.urls]
    bases = {row.base for row in answerable}
    in_english = {
        row.base for row in answerable if any(ENGLISH_PAGE.search(url) for url in row.urls)
    }
    assert (len(in_english), len(bases - in_english)) == (32, 13)
