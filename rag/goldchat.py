"""Candidate gold questions from a WhatsApp group export.

The real questions of the gold sets come from a students' group chat. The
export stays on the author's machine: this module reads it where it lies and
writes beside it one candidate per line, the message's year and month, a tab,
and its text with personal data masked. Sender names are never written. The
author deletes the lines that are not questions for the assistant, and only
that file is shared. No model runs here, so the rule can be stated exactly.

    uv run python -m rag.goldchat "C:/Users/<you>/Downloads/<group>.txt"
"""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from rag.probe import configure_cli_logging

if TYPE_CHECKING:
    from collections.abc import Iterable

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
MIN_CHARS = 12
MAX_CHARS = 600

_INVISIBLE = re.compile("[\u200e\u200f\u202a-\u202e\ufeff]")
_HEADER = re.compile(
    r"^\[?(?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),?\s+"
    r"(?:上午|下午)?\s*\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[AaPp]\.?\s?[Mm]\.?)?"
    r"\]?\s*(?:-\s)?"
)
_TRAILING_MARKERS = re.compile(r"(?:\s*<[^<>]*>)+\s*$")
_GREETING = (
    r"(?:(?:raga|ragazzi|ragazze|ciao|salve|buongiorno|buonasera|scusate|scusa|ehi|hey|hi"
    r"|hello|ma|allora|una domanda|domanda)\b[\s,!.:]*)*"
)
_OPENER = (
    r"(?:come|quando|dove|chi|cosa|perch[eé]|quale|quali|quanto|quanti|quante|qualcuno"
    r"|qualcuna|sapete|sai|si sa|bisogna|serve|servono|c'?[eè]|ci sono"
    r"|[eè] possibile"  # spellchecker:disable-line
    r"|posso|possiamo|devo|dobbiamo|how|when|where|what|which|who|why|does|can|could"
    r"|anyone|anybody|is there|are there)\b"
)
_QUESTION_START = re.compile(rf"^{_GREETING}{_OPENER}", re.IGNORECASE)
_QUESTION_ANYWHERE = re.compile(
    r"\b(?:qualcuno (?:sa|ha|sapeva|di voi)|sapete|si sa|anyone know|does anyone)\b",
    re.IGNORECASE,
)

_PHONE = (
    r"(?<![\w+])(?:(?:\+|00)39[\s.-]?)?[03]\d(?:[\s.-]?\d){7,9}(?!\d)"
    r"|\+\d(?:[\s.-]?\d){8,14}(?!\d)"
)
# Applied in this order: an address and a chat link hold an `@` or digits that
# the later rules would otherwise half-mask.
PERSONAL_DATA: dict[str, tuple[re.Pattern[str], str]] = {
    "email": (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    "chat link": (
        re.compile(r"(?:https?://)?(?:chat\.whatsapp\.com|wa\.me|t\.me)/\S*", re.IGNORECASE),
        "[link]",
    ),
    "mention": (re.compile(r"(?<![\w.])@\S+"), "[mention]"),
    "fiscal code": (
        re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b", re.IGNORECASE),
        "[cf]",
    ),
    "phone": (re.compile(_PHONE), "[tel]"),
    "long number": (re.compile(r"(?<![\w.,])\d{6,}(?!\w|[.,]\d)"), "[n]"),
}


class ChatMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    year_month: str
    text: str


def year_month(date: str) -> str:
    """`YYYY-MM` of an export's date: year first when the first part has four
    digits, day first otherwise, month first when the middle part exceeds 12."""
    parts = re.split(r"[./-]", date)
    first, second, third = (int(part) for part in parts)
    if len(parts[0]) == 4:
        year, month = first, second
    elif second > 12:
        year, month = third, first
    else:
        year, month = third, second
    return f"{year + 2000 if year < 100 else year:04d}-{month:02d}"


def parse_export(text: str) -> list[ChatMessage]:
    """The messages of an export. A line with no header continues the message
    above it; a header with no `sender: ` is a system line."""
    groups: list[tuple[str, list[str]]] = []
    in_message = False
    for raw in text.splitlines():
        line = _INVISIBLE.sub("", raw)
        header = _HEADER.match(line)
        if header is None:
            if in_message:
                groups[-1][1].append(line.strip())
            continue
        _, separator, body = line[header.end() :].partition(": ")
        in_message = bool(separator)
        if in_message:
            groups.append((year_month(header["date"]), [body.strip()]))
    return [
        ChatMessage(year_month=month, text=body)
        for month, parts in groups
        if (body := _TRAILING_MARKERS.sub("", " ".join(part for part in parts if part)).strip())
    ]


def looks_like_question(text: str) -> bool:
    return (
        "?" in text
        or "\N{FULLWIDTH QUESTION MARK}" in text
        or _QUESTION_START.search(text) is not None
        or _QUESTION_ANYWHERE.search(text) is not None
    )


def mask_personal_data(text: str) -> str:
    for pattern, placeholder in PERSONAL_DATA.values():
        text = pattern.sub(placeholder, text)
    return text


def find_personal_data(text: str) -> list[str]:
    return [name for name, (pattern, _) in PERSONAL_DATA.items() if pattern.search(text)]


def candidates(messages: Iterable[ChatMessage]) -> list[ChatMessage]:
    """The question-like messages, masked, each text kept at its first occurrence."""
    seen: set[str] = set()
    kept: list[ChatMessage] = []
    for message in messages:
        if not looks_like_question(message.text):
            continue
        text = mask_personal_data(message.text)
        key = re.sub(r"\W+", "", text.casefold())
        if not MIN_CHARS <= len(text) <= MAX_CHARS or key in seen:
            continue
        seen.add(key)
        kept.append(message.model_copy(update={"text": text}))
    return kept


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="the WhatsApp export (.txt)")
    parser.add_argument(
        "--out", type=Path, help="the candidates file; by default beside the export"
    )
    args = parser.parse_args(argv)

    out: Path = args.out or args.export.with_name(f"{args.export.stem}-candidates.txt")
    for path in (args.export, out):
        if path.resolve().is_relative_to(REPO_ROOT):
            parser.error(f"{path} is inside the repository: the chat stays outside it")

    configure_cli_logging()
    text = args.export.read_text(encoding="utf-8-sig")
    messages = parse_export(text)
    if not messages:
        parser.error(f"no line reads as a WhatsApp message; the file starts {text[:30]!r}")
    kept = candidates(messages)
    out.write_text("".join(f"{m.year_month}\t{m.text}\n" for m in kept), encoding="utf-8")
    logger.info("%d messages, %d candidate questions written to %s", len(messages), len(kept), out)


if __name__ == "__main__":
    main()
