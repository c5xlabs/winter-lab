"""What the trials module needs to be told about an experiment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class SeedSettings:
    """The change a bench commits to its repo before a trial. Its author must look like any worker's."""

    patch: Path
    message: str = "seeded change under review"
    author: str = "blizzard-worker <worker@localhost>"


@dataclass(frozen=True)
class HistorySettings:
    """How the bench repo's history is cut to one commit, and who makes the lab's own commits in it. An earlier version
    of a file is an answer a trial could read through git."""

    squash: bool = False
    branch: str = "dev"
    message: str = "Initial commit"
    removal_message: str = "Remove outdated docs"
    author: str = "Developer <developer@localhost>"


@dataclass(frozen=True)
class BenchSettings:
    """The repo a trial works in and what is done to it first. `removed_files` is by arm."""

    repo: str
    seed: SeedSettings | None = None
    history: HistorySettings = field(default_factory=HistorySettings)
    removed_files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    setup: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrialSettings:
    """How a trial's session starts and when it is stopped. `cwd` is where, its placeholders still in it; `leaks` are
    the patterns that void a trial."""

    timeout_s: int = 1800
    cwd: str | None = None
    work_item: Path | None = None
    leaks: tuple[str, ...] = ()
