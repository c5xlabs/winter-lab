"""`IProgress` on standard error, so a command's output stays clean."""

from __future__ import annotations

import sys

from core.progress import IProgress


class StderrProgress:
    """Prints progress for a person at the terminal."""

    def say(self, text: str) -> None:
        print(text, file=sys.stderr)


def _conforms_progress(x: StderrProgress) -> IProgress:
    return x
