"""The driver's errors. A `LabError` carries a message written for the person at the terminal; only the command line
turns one into an exit."""

from __future__ import annotations

from collections.abc import Sequence


class LabError(Exception):
    """The driver cannot go on, and the message says why and what to do."""


class CommandError(LabError):
    """An external command failed."""

    def __init__(self, argv: Sequence[str], exit_code: int, stdout: str, stderr: str) -> None:
        super().__init__(f"command failed ({exit_code}): {' '.join(argv)}\n{stdout}\n{stderr}")
        self.argv = tuple(argv)
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
