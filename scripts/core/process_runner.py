"""The seam every external command goes through."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from core.errors import CommandError


@dataclass(frozen=True)
class ProcessResult:
    """A finished command. One that ran out of time has exit code -9 and the output it got to."""

    argv: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def require(self) -> str:
        """The command's trimmed output; a command that failed raises."""
        if not self.ok:
            raise CommandError(self.argv, self.exit_code, self.stdout, self.stderr)
        return self.stdout.strip()


class IProcessRunner(Protocol):
    """Runs one command to its end. `env` replaces the whole environment; without it the driver's own is used."""

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> ProcessResult: ...
