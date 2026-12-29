"""rag.formatcheck: each check on answers shaped like those the M3 runs froze."""

from typing import Any

from rag.formatcheck import CHECKS, dates_in, gives_a_date, run_checks, uncited

EXCERPTS = [
    "Segreteria studenti: Segreteria.Ingegneria@unifi.it, tel. +39 055-2757000.",
    "Le lezioni iniziano il 19 settembre. Erasmus: erasmusdesk(AT)unifi.it",
]


def check(name: str, answer: str, **given: Any) -> bool | None:
    settings: dict[str, Any] = {
        "locale": "en",
        "question_type": None,
        "contexts": EXCERPTS,
        "refused": False,
    }
    results = run_checks(answer, **(settings | given))
    assert tuple(results) == CHECKS
    return results[name]


def test_an_answer_that_gives_a_date_names_its_academic_year() -> None:
    dated = [
        (
            "第一学期 19/09/2022 - 16/12/2022 [2]",
            "2026/27学年第一学期 19/09/2026 - 16/12/2026 [2]",
        ),
        ("申请截止日期为2027年3月10日", "2026-2027学年的申请截止日期为3月10日"),
        (
            "La domanda va presentata entro il 15 gennaio.",
            "Per l'a.a. 2026/2027, entro il 15 gennaio.",
        ),
        ("Apply by January 15.", "Apply by 15th January (A.Y. 2026\N{EN DASH}27)."),
        ("Lessons end on 16.12.2026.", "Lessons of 2026/2027 end on 16.12.2026."),
        ("La seconda rata scade il 15/01.", "La seconda rata 2026/27 scade il 15/01."),
        # An ISO date opens like an academic year and is none.
        ("The call closes on 2026-10-21.", "The 2026-27 call closes on 2026-10-21."),
    ]
    for without, named in dated:
        assert check("academic_year", without) is False, without
        assert check("academic_year", named) is True, named

    undated = [
        "The minimum mark is 18/30 and honours are 30/30 [1].",
        "Students of year 2 may apply; the programme follows D.M. 270/04.",
        "The office is open 9-13, and the 2026/27 call is online.",
        "The session of March 2027 is the last one.",
        "The kinetic energy is 1/2 m v^2, and the desk answers 24/7.",
    ]
    for answer in undated:
        assert check("academic_year", answer) is None, answer


def test_every_day_of_a_list_or_a_range_is_a_date() -> None:
    february = [(17, 2, 2027), (18, 2, 2027), (19, 2, 2027)]
    for answer in (
        "Gli appelli sono il 17, 18 e 19 febbraio 2027.",
        "Appello: 17/02/2027 18/02/2027 19/02/2027",
        "The sessions are on February 17, 18 and 19, 2027.",
        "答辩日期为2027年2月17日、18日和19日。",
    ):
        assert dates_in(answer) == february, answer
    for answer in ("dal 17 al 19 febbraio", "tra il 17 e il 19 febbraio", "17-19/02"):
        assert dates_in(answer) == [(17, 2, None), (19, 2, None)], answer
    assert dates_in("entro il 18.01.2027, o dal 2027-02-14 al 16/03/27") == [
        (18, 1, 2027),
        (14, 2, 2027),
        (16, 3, 2027),
    ]
    for answer in (
        "**17**, **18** e **19 febbraio 2027**",
        "**Appello:**17, 18 e 19 febbraio 2027",
        "2027年2月17、18和19日",
    ):
        assert dates_in(answer) == february, answer
    for dash in "-~\N{EN DASH}\N{FULLWIDTH TILDE}":
        assert dates_in(f"2027年2月17{dash}19日") == [(17, 2, 2027), (19, 2, 2027)], dash
    assert dates_in("ore 13:30, 17 febbraio 2027") == [(17, 2, 2027)]
    # A year, a decree and a mark beside a date are no days of its list.
    assert dates_in("Nel 2026 e 17 febbraio; D.M. 270/04 e 3 marzo") == [
        (17, 2, None),
        (3, 3, None),
    ]
    assert not gives_a_date("Il voto è 18/30, 1/2 punto in più dal 2027.")


def test_every_citation_names_an_excerpt_the_answer_was_given() -> None:
    assert check("citations", "Lessons start in September [2], see the office [1].") is True
    assert check("citations", "Lessons start in September.") is True
    assert check("citations", "Lessons start in September [3].") is False
    assert check("citations", "The responsible professor cannot be identified. [None]") is False
    assert check("citations", "The root is `nodes[0]` [1], or $\\sqrt[3]{x}$ [2].") is True
    assert check("citations", "The grant covers $3,000 [None] and rent of $1,200 [1].") is False
    refusal = "I could not find course material relevant to this question."
    assert check("citations", refusal, contexts=[], refused=True) is None


def test_an_answer_without_its_citation_marks_keeps_the_rest_of_its_text() -> None:
    assert uncited("Lessons start in September [2][3], see the office [1].") == (
        "Lessons start in September, see the office."
    )
    assert uncited("目前仅处于筹备阶段[1]。") == "目前仅处于筹备阶段。"
    assert uncited("cannot be identified. [None]") == "cannot be identified."
    assert uncited("- Hold a degree.\n\n[2][3][4]") == "- Hold a degree.\n\n"
    assert uncited("Year 2 of the 2026/27 call [12]") == "Year 2 of the 2026/27 call"
    code = "The tree's root [2]:\n```python\nreturn nodes[0]\n```\nand `x = [None] * n` [1]."
    assert (
        uncited(code) == "The tree's root:\n```python\nreturn nodes[0]\n```\nand `x = [None] * n`."
    )
    math = "A cube root, $\\sqrt[3]{x}$ [3], or \\(a[1]\\) [1]."
    assert uncited(math) == "A cube root, $\\sqrt[3]{x}$, or \\(a[1]\\)."
    # Neither a price nor a lone delimiter opens math, and a code span or a
    # fence closes only where CommonMark closes it.
    not_verbatim = [
        ("It covers $3,000 [2] and rent of $1,200 [3].", "It covers $3,000 and rent of $1,200."),
        ("Costs \\$5 [1] and \\$6 [2].", "Costs \\$5 and \\$6."),
        ("In prose \\( opens [2]\nand \\) closes [3].", "In prose \\( opens\nand \\) closes."),
        ("Run ``echo `date` `` [1], then `ls` [2].", "Run ``echo `date` ``, then `ls`."),
        ("~~~\nreturn nodes[0]\n~~~\nThe root [1].", "~~~\nreturn nodes[0]\n~~~\nThe root."),
        ("```nodes[0]``` is the root [1].\nMore [2].", "```nodes[0]``` is the root.\nMore."),
        ("- Press the ` key [1]\n- Then `Enter` [2]", "- Press the ` key\n- Then `Enter`"),
        ("Costa 300$/mese [1] e 1.200$/anno [2].", "Costa 300$/mese e 1.200$/anno."),
        ("Run ``a [1] then `b` [2].", "Run ``a then `b`."),
        ("```\nx[0]\n``` [1]\nThen [2].", "```\nx[0]\n```\nThen."),
    ]
    for answer, expected in not_verbatim:
        assert uncited(answer) == expected, answer


def test_an_answer_is_in_its_question_s_language() -> None:
    italian = "Le lezioni del primo anno iniziano il 19 settembre [2]."
    assert check("language", italian, locale="it") is True
    assert check("language", italian, locale="en") is False
    assert check("language", "第一学期的课程从九月开始 [2]", locale="zh") is True
    # The refusal is a fixed sentence, English for every locale but Italian.
    assert check("language", "I could not find course material.", locale="zh", refused=True) is None


def test_a_procedure_is_answered_in_numbered_steps() -> None:
    numbered = [
        "1. Open the portal.\n2. Fill in the form.\n3. Pay the fee.",
        "To graduate:\n\n**1.** Apply online [1]\n**2.** Upload the thesis [2]",
        "1) Accedi al portale\n2) Compila la domanda",
        "步骤如下\n1、登录系统\n2、提交申请",
    ]
    for answer in numbered:
        assert check("steps", answer, question_type="procedure") is True, answer
    prose = "Students apply online, then upload the thesis within 15 days, in 6 steps [1][2]."
    assert check("steps", prose, question_type="procedure") is False
    assert check("steps", "1. One step only.", question_type="procedure") is False
    assert check("steps", prose, question_type="fact") is None
    assert check("steps", prose, question_type="procedure", refused=True) is None


def test_a_contact_in_an_answer_stands_in_an_excerpt_it_cites() -> None:
    assert check("contacts", "The office answers by email [1].") is None
    quoted = "Write to segreteria.ingegneria@unifi.it or call 055 2757000 [1]."
    assert check("contacts", quoted) is True
    # The same contacts, citing the excerpt that holds neither, or none.
    assert check("contacts", quoted.replace("[1]", "[2]")) is False
    assert check("contacts", quoted.replace(" [1]", "")) is False
    # The page writes the address with `(AT)`; the answer that restores it quotes the page.
    assert check("contacts", "Write to erasmusdesk@unifi.it [2].") is True
    assert check("contacts", "Write to erasmus@unifi.it [1].") is False
    assert check("contacts", "Call 055 2751234 [1].") is False
