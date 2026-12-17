"""A long step's progress, kept a row at a time, so that a stopped run goes on
from its last whole row instead of from the start.

The precedent is lm-evaluation-harness's `--use_cache` (outside the
repository), which stores each request's result and, run again, sends only
the requests it lacks. Here `<name>.partial.jsonl` opens with the run's
identity, the header its artefact will carry less its timestamps, and every
line after it is one finished row, written whole and on disk before the next
row starts. Run again under the same identity, the step skips the rows the
file holds; under another, it stops, since rows of two setups would be summed
as one run's. When every row is in, the file becomes `<name>.done.jsonl`,
which the same command finds and leaves alone.
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path


class Checkpoint:
    def __init__(self, directory: Path, name: str) -> None:
        self.partial = directory / f"{name}.partial.jsonl"
        self.done = directory / f"{name}.done.jsonl"

    def complete(self, identity: dict[str, Any]) -> bool:
        """Whether the run was finished, refused when under another identity."""
        if not self.done.exists():
            return False
        first = self.done.read_bytes().split(b"\n", 1)[0]
        check(self.done, json.loads(first), identity)
        return True

    def resume(self, identity: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The rows earlier launches finished, by id. A first launch starts the
        file with the identity and finds none."""
        content = self.partial.read_bytes() if self.partial.exists() else b""
        whole = content[: content.rfind(b"\n") + 1]
        if len(whole) < len(content):
            # A launch stopped while writing a line: its row is done again.
            with self.partial.open("r+b") as file:
                file.truncate(len(whole))
        if not whole:
            self.partial.parent.mkdir(parents=True, exist_ok=True)
            self.append(identity)
            return {}
        try:
            held, *rows = [json.loads(line) for line in whole.split(b"\n")[:-1]]
        except ValueError:
            raise SystemExit(
                f"{self.partial} holds a line that is not JSON: delete it to start over"
            ) from None
        check(self.partial, held, identity)
        done: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row["id"] in done:
                raise SystemExit(f"{self.partial} holds {row['id']} twice: delete it to start over")
            done[row["id"]] = row
        return done

    def append(self, row: dict[str, Any]) -> None:
        """One line, written whole and on disk before the next row starts."""
        with self.partial.open("ab") as file:
            file.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())

    def finish(self) -> None:
        self.partial.replace(self.done)


def check(path: Path, held: dict[str, Any], identity: dict[str, Any]) -> None:
    """Refuse a file another setup wrote: compared as JSON reads it back."""
    expected = json.loads(json.dumps(identity))
    if held != expected:
        changed = sorted(
            key for key in held.keys() | expected.keys() if held.get(key) != expected.get(key)
        )
        raise SystemExit(
            f"{path} was written under another {', '.join(changed)}: "
            "delete it to start over, or give the run another id"
        )
