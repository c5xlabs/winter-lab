"""`IProcessRunner` over the standard library. All use of `subprocess` is confined here."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from core.process_runner import IProcessRunner, ProcessResult

logger = logging.getLogger(__name__)


class SubprocessRunner:
    """Runs commands as child processes, capturing what they print."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        self._environ = environ

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        given = dict(self._environ if env is None else env)
        if cwd is not None:
            # A shell trusts an inherited `PWD` that names its directory by another route, so a lab reached through a
            # symlink would hand the symlink's name to every arm, though the physical directory is the one kept neutral.
            given["PWD"] = str(cwd.resolve())
        try:
            done = subprocess.run(
                list(argv),
                cwd=cwd,
                env=given,
                stdin=subprocess.DEVNULL if stdin is None else None,
                input=stdin,
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as e:
            out = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            logger.warning("timed out after %ss: %s", timeout, argv[0])
            return ProcessResult(tuple(argv), -9, out, "timed out")
        logger.debug("exit %d in %s: %s", done.returncode, cwd, " ".join(argv)[:300])
        return ProcessResult(tuple(argv), done.returncode, done.stdout, done.stderr)


def _conforms_process_runner(x: SubprocessRunner) -> IProcessRunner:
    return x
