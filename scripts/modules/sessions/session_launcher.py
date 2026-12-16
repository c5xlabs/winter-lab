"""Starts headless sessions."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

from core.process_runner import IProcessRunner, ProcessResult

logger = logging.getLogger(__name__)


class SessionLauncher:
    """Runs a harness's command line to its end. Claude Code hands every session the account's claude.ai connectors
    (Jira, Slack, Gmail, Drive), so a trial acting on its work item could file a real ticket or send a real message as
    the account's owner; every session starts without them unless an experiment asks for them."""

    def __init__(self, runner: IProcessRunner, environ: Mapping[str, str], *, account_connectors: bool = False) -> None:
        self._runner = runner
        self._environ = dict(environ)
        if not account_connectors:
            self._environ["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"

    def launch(self, argv: Sequence[str], cwd: Path, *, env: Mapping[str, str], timeout: float) -> ProcessResult:
        done = self._runner.run(argv, cwd=cwd, env={**self._environ, **env}, timeout=timeout)
        logger.info("session in %s ended with exit %d", cwd, done.exit_code)
        return done
