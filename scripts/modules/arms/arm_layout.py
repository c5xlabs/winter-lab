"""Where arms and the lab's own state lie. Computes paths; reads and writes nothing."""

from __future__ import annotations

from pathlib import Path

from modules.experiment.model import digest


class ArmLayout:
    """The lab's directories for one experiment."""

    def __init__(self, lab: Path, experiment: str, workspace: str) -> None:
        self.lab = lab
        self._experiment = experiment
        self._workspace = workspace

    @property
    def source(self) -> Path:
        """The lab's checkout of the workspace under study, where every arm's branch lives."""
        return self.lab / "projects" / self._workspace

    def env(self, arm: str) -> str:
        """The arm's env name in the lab, opaque to a trial that reads its own path."""
        return "w" + digest(self._experiment, arm, length=7)

    def root(self, arm: str) -> Path:
        return self.env_root(self.env(arm))

    def env_root(self, env: str) -> Path:
        return self.lab / env / self._workspace

    def sealed(self, arm: str) -> Path:
        """Beside the arm's workspace, never inside it."""
        return self.lab / self.env(arm) / "sealed"

    def cache(self, repo: str) -> Path:
        return self._state / "cache" / f"{repo}.git"

    def served(self, repo: str, variant: str) -> Path:
        return self._state / "repos" / digest(self._experiment, repo, variant, length=10) / f"{repo}.git"

    def put_aside(self, arm: str, env: str) -> Path:
        """Where a squashed trial repo's link to its worktree waits, out of the trial's sight."""
        return self._state / "squash" / self._experiment / arm / f"{env}.gitfile"

    @property
    def _state(self) -> Path:
        return self.lab / ".winter" / "lab"
