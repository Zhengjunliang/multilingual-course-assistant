"""What a program can decide about an answer, with no model.

A judge's error cannot reach these checks (docs/decisions.md, 2026-12-07,
point 2). Each one passes, fails, or does not apply and is None: an answer
that gives no date has no academic year to name. `rag.eval generate` runs
them on every answer and counts each over the answers it applies to.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, NamedTuple

from rag.chunk import detect_locale
from rag.goldchat import PERSONAL_DATA

if TYPE_CHECKING:
    from collections.abc import Sequence

CHECKS = ("academic_year", "citations", "language", "steps", "contacts")


class AnswerDate(NamedTuple):
    """A day an answer names; the year is None when the answer leaves it out."""

    day: int
    month: int
    year: int | None


_IT_MONTHS = (
    "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
)
# Capitalised only: "year 2 may apply" holds no date.
_EN_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_NUMERIC_DATES = (
    # Without a year the month takes its two digits: `1/2` is a half.
    re.compile(r"(?<![\d/])(?P<day>\d{1,2})/(?P<month>\d{2})(?![\d/])(?P<year>)"),
    re.compile(r"(?<![\d/])(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4}|\d{2})(?![\d/])"),
    re.compile(r"(?<![\d.-])(?P<day>\d{1,2})([.-])(?P<month>\d{1,2})\2(?P<year>\d{4})(?!\d)"),
    re.compile(r"(?<![\d-])(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?![\d-])"),
)
_ORDINAL = "°|º|st|nd|rd|th"  # spellchecker:disable-line
_WRITTEN_DATES = (
    re.compile(
        rf"(?<!\d)(?P<day>\d{{1,2}})(?:{_ORDINAL})?\s+"
        rf"(?P<month>(?i:{_IT_MONTHS})|(?:{_EN_MONTHS}))\b(?:,?\s+(?P<year>\d{{4}})(?!\d))?"
    ),
    re.compile(
        rf"\b(?P<month>{_EN_MONTHS})\s+(?P<day>\d{{1,2}})(?!\d)(?:{_ORDINAL})?"
        r"(?P<more>(?:\s*(?:,\s*and\b|,|and\b|to\b|[-\N{EN DASH}])\s*\d{1,2}(?!\d))*)"
        r"(?:,?\s+(?P<year>\d{4})(?!\d))?"
    ),
    re.compile(
        r"(?:(?P<year>\d{4})\s*年\s*)?(?P<month>\d{1,2})\s*月\s*(?P<day>\d{1,2})"
        r"(?P<more>(?:\s*[日号]?\s*"
        r"[、,\N{FULLWIDTH COMMA}和至到~\N{FULLWIDTH TILDE}\N{EN DASH}-]\s*\d{1,2})*)\s*[日号]"
    ),
)
# The days written before a date that share its month: `17, 18 e 19 febbraio`,
# `dal 17 al 19/02/2027`.
_DAYS_BEFORE = re.compile(
    rf"(?<!\d:)(?<![\d/.-])(?:\d{{1,2}}(?:{_ORDINAL})?"
    r"\s*(?:,\s*(?:e|ed|and)\b|,|\b(?:e|ed|al|and|to)\b|[-\N{EN DASH}])\s*(?:il\s+)?)+$",
    re.IGNORECASE,
)
_MONTHS = {
    name.casefold(): number
    for names in (_IT_MONTHS, _EN_MONTHS)
    for number, name in enumerate(names.split("|"), start=1)
}
_ACADEMIC_YEAR = re.compile(
    r"(?<![\d/-])(?P<first>20\d{2})\s?[/\-\N{EN DASH}\N{EM DASH}]\s?"
    r"(?P<second>20\d{2}|\d{2})(?![\d/])"
)
_CITATION = re.compile(r"[ \t]*\[(?:(\d+)|None)\]")
# Code and math, where `nodes[0]` or `\sqrt[3]{x}` holds no citation: a fence
# runs to its closing fence and a code span to a run of as many backticks
# (CommonMark), a span within its line, and a mark may follow a closing fence
# on its line; display math stays within its paragraph, and `$` pairs as in
# pandoc, so `$3,000 [2] and $1,200` or `300$ [1] e 1.200$` holds no math.
_PARAGRAPH = r"(?:(?!\n[ \t]*\n).)+?"
_VERBATIM = re.compile(
    r"^[ \t]*(?P<fence>`{3,}(?![^\n]*`)|~{3,}).*?"
    r"(?:^[ \t]*(?P=fence)[`~]*(?=[ \t]*(?:$|\[))|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)[^\n]+?(?<!`)(?P=ticks)(?!`)"
    rf"|\$\${_PARAGRAPH}\$\$|\\\[{_PARAGRAPH}\\\]|\\\([^\n]+?\\\)"
    r"|(?<![\\$\d])\$(?=[^\s$])[^$\n]*?(?<=\S)(?<!\\)\$(?![\d$])",
    re.DOTALL | re.MULTILINE,
)
_STEP = re.compile(r"^[\s>*_#-]*(\d{1,2})[.)、\N{FULLWIDTH FULL STOP}]", re.MULTILINE)
_EMAIL = PERSONAL_DATA["email"][0]
_PHONE = PERSONAL_DATA["phone"][0]
# UniFi's pages write an address as `name(AT)unifi.it`.
_WRITTEN_AT = re.compile(r"\s*[(\[]\s*at\s*[)\]]\s*", re.IGNORECASE)


def dates_in(answer: str) -> list[AnswerDate]:
    """Every day the answer names with its month, in figures or in words, in
    the order they are written; a list or a range gives each day it writes.
    `18/30`, a mark, is none: no month is the thirtieth; nor is `1/2`."""
    answer = answer.replace("**", "")
    dates: list[tuple[int, AnswerDate]] = []
    for pattern in (*_NUMERIC_DATES, *_WRITTEN_DATES):
        for found in pattern.finditer(answer):
            named = found["month"]
            month = int(named) if named.isdecimal() else _MONTHS[named.casefold()]
            written = found["year"]
            year = int(written) + (2000 if len(written) == 2 else 0) if written else None
            before = _DAYS_BEFORE.search(answer, 0, found.start("day"))
            days = [
                *re.findall(r"\d+", before[0] if before else ""),
                found["day"],
                *re.findall(r"\d+", found.groupdict().get("more") or ""),
            ]
            dates += [
                (found.start(), AnswerDate(int(day), month, year))
                for day in days
                if 1 <= int(day) <= 31 and 1 <= month <= 12
            ]
    return [found for _, found in sorted(dates, key=lambda entry: entry[0])]


def gives_a_date(answer: str) -> bool:
    return bool(dates_in(answer))


def names_an_academic_year(answer: str) -> bool:
    """Two consecutive years side by side, `2026/27` or `2026-2027`; the
    start of `2026-10-21` is not one."""
    return any(
        int(found["second"]) % 100 == (int(found["first"]) + 1) % 100
        for found in _ACADEMIC_YEAR.finditer(answer)
    )


def _marks(answer: str) -> list[re.Match[str]]:
    """The answer's `[n]` marks, a stray `[None]` among them, with the
    blanks before each; none inside code or math."""
    verbatim = [found.span() for found in _VERBATIM.finditer(answer)]
    return [
        mark
        for mark in _CITATION.finditer(answer)
        if not any(start <= mark.end() - 1 < end for start, end in verbatim)
    ]


def cited(answer: str) -> set[int]:
    return {int(mark[1]) for mark in _marks(answer) if mark[1] is not None}


def uncited(answer: str) -> str:
    kept: list[str] = []
    last = 0
    for mark in _marks(answer):
        kept.append(answer[last : mark.start()])
        last = mark.end()
    return "".join(kept) + answer[last:]


def citations_resolve(answer: str, excerpts: int) -> bool:
    return all(mark[1] is not None and 1 <= int(mark[1]) <= excerpts for mark in _marks(answer))


def has_numbered_steps(answer: str) -> bool:
    return {1, 2} <= {int(number) for number in _STEP.findall(answer)}


def _phone_digits(written: str) -> str:
    """A number's digits without Italy's prefix, so that `+39 055 2757000`
    and `055 2757000` are one number."""
    digits = re.sub(r"\D", "", written)
    return digits[2:] if written.startswith("+39") else digits.removeprefix("0039")


def contacts_are_cited(answer: str, contexts: Sequence[str]) -> bool | None:
    """Whether every email address and phone number the answer gives stands
    in an excerpt it cites; None when it gives neither."""
    emails = {address.casefold() for address in _EMAIL.findall(answer)}
    phones = {_phone_digits(number) for number in _PHONE.findall(answer)}
    if not emails and not phones:
        return None
    quoted = "\n".join(
        contexts[number - 1] for number in sorted(cited(answer)) if 1 <= number <= len(contexts)
    )
    folded, digits = _WRITTEN_AT.sub("@", quoted).casefold(), re.sub(r"\D", "", quoted)
    return all(address in folded for address in emails) and all(
        number in digits for number in phones
    )


def run_checks(
    answer: str,
    *,
    locale: str,
    question_type: str | None,
    contexts: Sequence[str],
    refused: bool,
) -> dict[str, bool | None]:
    """Every check of `CHECKS` on one answer. `contexts` are the excerpts in
    the order the prompt numbered them; a refusal is the answer given when
    retrieval kept none, a fixed sentence the model did not write."""
    written = not refused
    return {
        "academic_year": names_an_academic_year(answer) if gives_a_date(answer) else None,
        "citations": citations_resolve(answer, len(contexts)) if written else None,
        "language": detect_locale(answer) == locale if written else None,
        "steps": has_numbered_steps(answer) if written and question_type == "procedure" else None,
        "contacts": contacts_are_cited(answer, contexts),
    }
