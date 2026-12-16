"""Checks that nothing outside an arm reaches its sessions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from modules.experiment.model import Cell
from modules.sessions.harness import Harnesses
from modules.sessions.session_launcher import SessionLauncher
from modules.trials.trial_env_service import TrialEnvService
from modules.trials.trial_service import TrialService

PROBE = (
    "Without using tools: list the full path of every CLAUDE.md, AGENTS.md, or memory/instruction file loaded "
    "into your context (each appears as 'Contents of <path>'), one absolute path per line, and nothing else."
)


@dataclass(frozen=True)
class ProbeResult:
    """The instruction files a session said it loaded, and those from outside its arm."""

    isolated: bool
    cwd: Path
    loaded: list[str]
    leaked: list[str]
    cost_usd: float | None

    @property
    def clean(self) -> bool:
        return bool(self.loaded) and not self.leaked


class ProbeService:
    """Asks a session, started where a trial starts, which instruction files it was given."""

    def __init__(
        self, harnesses: Harnesses, launcher: SessionLauncher, envs: TrialEnvService, trials: TrialService
    ) -> None:
        self._harnesses = harnesses
        self._launcher = launcher
        self._envs = envs
        self._trials = trials

    def probe(self, cell: Cell, number: int, *, isolated: bool) -> ProbeResult:
        arm = cell.arm.name
        env = self._envs.existing(arm, number) or self._envs.prepare(arm, number)
        harness, cwd = self._harnesses.named(cell.choice.harness), self._trials.session_dir(env)
        argv = harness.command(cell.choice, PROBE, isolated=isolated)
        summary = harness.summarize(self._launcher.launch(argv, cwd, env={}, timeout=600).stdout)
        loaded = re.findall(r"(/[^\s`'\"]+\.md)", summary.result if summary else "")
        leaked = [p for p in loaded if not p.startswith(f"{env.arm_root}/")]
        return ProbeResult(isolated, cwd, loaded, leaked, summary.cost_usd if summary else None)
