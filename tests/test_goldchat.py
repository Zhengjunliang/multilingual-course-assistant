"""The candidate extraction reads a students' chat: the parse must hold for
both phones' export formats, the filter must keep what reads as a question,
and nothing that names or reaches a person may reach the candidates file."""

from pathlib import Path

import pytest

from rag.goldchat import (
    REPO_ROOT,
    candidates,
    find_personal_data,
    looks_like_question,
    main,
    mask_personal_data,
    parse_export,
    year_month,
)

EXPORT = "\n".join(
    [
        "07/11/25, 09:12 - I messaggi e le chiamate sono crittografati end-to-end.",
        "07/11/25, 09:15 - Giulia Bianchi: raga qualcuno sa quando escono le date degli appelli",
        "07/11/25, 09:16 - Marco Rossi: boh, io aspetto",
        "07/11/25, 09:17 - Marco Rossi: ok?",
        "07/11/25, 09:20 - +39 333 123 4567: Come si cambia il piano di studio?",
        "07/11/25, 09:21 - Marco Rossi: <Media omessi>",
        "07/11/25, 09:22 - Marco Rossi ha aggiunto Luca Verdi",
        "07/11/25, 09:25 - Luca Verdi: come si cambia il piano di studio",
        "‎[03/12/25, 18:40:02] Giulia Bianchi: "
        "Scrivo a segreteria@unifi.it o chiamo il 055 0986499?",
        "per la tesi intendo <Questo messaggio è stato modificato>",  # spellchecker:disable-line
        "‎[03/12/25, 18:41:10] Marco Rossi: ‎immagine omessa",
        "2026/01/04 10:00 - Wang Lei: Does anyone know where the Erasmus office is",
    ]
)


def test_both_phones_export_formats_open_a_message() -> None:
    messages = parse_export(EXPORT)
    assert [(m.year_month, m.text) for m in messages] == [
        ("2025-11", "raga qualcuno sa quando escono le date degli appelli"),
        ("2025-11", "boh, io aspetto"),
        ("2025-11", "ok?"),
        ("2025-11", "Come si cambia il piano di studio?"),
        ("2025-11", "come si cambia il piano di studio"),
        (
            "2025-12",
            "Scrivo a segreteria@unifi.it o chiamo il 055 0986499? per la tesi intendo",
        ),
        ("2025-12", "immagine omessa"),
        ("2026-01", "Does anyone know where the Erasmus office is"),
    ]


@pytest.mark.parametrize("period", ["午夜", "凌晨", "早上", "上午", "中午", "下午", "晚上"])
def test_every_chinese_day_period_opens_a_message(period: str) -> None:
    export = (
        "2022/11/23 上午9:00 - Marco Rossi: prima domanda?\n"
        f"2022/11/23 {period}7:56 - Giulia Bianchi: seconda domanda?"
    )
    assert [m.text for m in parse_export(export)] == ["prima domanda?", "seconda domanda?"]


@pytest.mark.parametrize(
    ("date", "expected"),
    [
        ("07/11/25", "2025-11"),
        ("12/31/25", "2025-12"),
        ("2026/01/04", "2026-01"),
        ("7.11.2025", "2025-11"),
    ],
)
def test_year_month_reads_day_month_and_year_first_dates(date: str, expected: str) -> None:
    assert year_month(date) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Quando escono gli appelli?", True),
        ("raga qualcuno sa se il tirocinio vale 6 cfu", True),
        ("Ciao, come si fa la domanda di laurea", True),
        ("ragazzi ma c'è lezione domani", True),
        ("Does anyone know where the office is", True),
        ("学费什么时候交\N{FULLWIDTH QUESTION MARK}", True),
        ("boh, io aspetto", False),
        ("Grazie mille a tutti", False),
        ("marco ha portato le slide", False),
    ],
)
def test_a_question_is_told_by_its_mark_or_its_opening(text: str, expected: bool) -> None:
    assert looks_like_question(text) is expected


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("scrivete a mario.rossi@stud.unifi.it", "scrivete a [email]"),
        ("il mio numero è 333 123 4567", "il mio numero è [tel]"),
        ("chiamate il +39 055 0986499", "chiamate il [tel]"),
        ("whatsapp +86 138 0013 8000", "whatsapp [tel]"),
        ("matricola 7012345, aiuto", "matricola [n], aiuto"),
        ("codice RSSMRA80A01D612X", "codice [cf]"),
        ("chiedi a @Giulia", "chiedi a [mention]"),
        ("entrate qui https://chat.whatsapp.com/AbCdEf123", "entrate qui [link]"),
    ],
)
def test_personal_data_is_masked(text: str, masked: str) -> None:
    assert find_personal_data(text)
    assert mask_personal_data(text) == masked
    assert find_personal_data(masked) == []


@pytest.mark.parametrize(
    "text",
    [
        "lezione 10.30-12.30 in aula 105",
        "il manifesto 2025/2026",
        "il corso B028451",
        "il 03/02/2026 ore 9",
        "https://www.unifi.it/it/studia-con-noi",
        "pi greco vale 3.1415926",
    ],
)
def test_times_years_codes_and_links_are_not_personal_data(text: str) -> None:
    assert find_personal_data(text) == []
    assert mask_personal_data(text) == text


def test_candidates_are_masked_questions_kept_once() -> None:
    assert [m.text for m in candidates(parse_export(EXPORT))] == [
        "raga qualcuno sa quando escono le date degli appelli",
        "Come si cambia il piano di studio?",
        "Scrivo a [email] o chiamo il [tel]? per la tesi intendo",
        "Does anyone know where the Erasmus office is",
    ]


def test_the_candidates_file_holds_month_and_text_and_no_sender(tmp_path: Path) -> None:
    export = tmp_path / "chat.txt"
    export.write_text(EXPORT, encoding="utf-8")
    main([str(export)])
    written = (tmp_path / "chat-candidates.txt").read_text(encoding="utf-8")
    assert len(written.splitlines()) == 4
    assert "2025-11\traga qualcuno sa quando escono le date degli appelli" in written.splitlines()
    for leak in ("Giulia", "Bianchi", "Wang", "333 123 4567", "0986499", "segreteria@"):
        assert leak not in written


def test_several_exports_merge_once_each_in_an_order_the_seed_fixes(tmp_path: Path) -> None:
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text(EXPORT, encoding="utf-8")
    second.write_text(
        "01/03/24, 11:00 - Sara: Come si cambia il piano di studio??\n"
        "01/03/24, 11:05 - Sara: Quando apre la mensa di Novoli?\n",
        encoding="utf-8",
    )
    runs = []
    for out in (tmp_path / "one.txt", tmp_path / "two.txt"):
        main([str(first), str(second), "--out", str(out), "--seed", "7"])
        runs.append(out.read_text(encoding="utf-8").splitlines())
    assert runs[0] == runs[1]
    assert len(runs[0]) == 5
    assert "2024-03\tQuando apre la mensa di Novoli?" in runs[0]


def test_neither_the_chat_nor_its_candidates_may_sit_in_the_repository(tmp_path: Path) -> None:
    export = tmp_path / "chat.txt"
    export.write_text(EXPORT, encoding="utf-8")
    inside = REPO_ROOT / "chat-candidates.txt"
    with pytest.raises(SystemExit):
        main([str(export), "--out", str(inside)])
    with pytest.raises(SystemExit):
        main([str(REPO_ROOT / "chat.txt")])
    assert not inside.exists()


def test_a_file_with_no_message_header_stops_the_run(tmp_path: Path) -> None:
    export = tmp_path / "notes.txt"
    export.write_text("not a chat\nat all\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        main([str(export)])
    assert not (tmp_path / "notes-candidates.txt").exists()
