"""The env one trial runs in, and filling in text that names it. Pure."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TrialEnv:
    """A trial env in an arm, its bench repo reset and seeded. `bench_commit` is what the repo was reset to."""

    arm: str
    arm_root: Path
    path: Path
    repo: Path
    bench_commit: str

    def fill(self, text: str) -> str:
        """`text` with the placeholders that name the env replaced."""
        return (
            text.replace("{{trial_dir}}", str(self.path))
            .replace("{{trial_env}}", self.path.name)
            .replace("{{seed_base}}", self.bench_commit)
        )
