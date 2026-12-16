"""What a type is handed when a trial's session ends, and what it hands back."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from modules.experiment.model import Cell
from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import SavedSession
from modules.sessions.harness import ToolCall
from modules.trials.trial_env import TrialEnv


@dataclass(frozen=True)
class TrialTask:
    """One trial to run: the prompt its session gets and the files it is kept in. `subject` says what this trial is
    about, for a type that gives each trial its own. A trial that shares its env with others gets the env's repo put
    back after it."""

    cell: Cell
    replicate: int
    prompt: str
    files: TrialFiles
    subject: str | None = None
    shares_env: bool = False


@dataclass(frozen=True)
class FinishedTrial:
    """A trial whose session has ended, its env still as the session left it unless the env is shared."""

    task: TrialTask
    env: TrialEnv
    session: SavedSession
    calls: list[ToolCall]
    reply: str
    repo_was_changed: bool = False


@dataclass(frozen=True)
class Assessment:
    """What a type makes of a trial. `extra` is kept in the record for the type alone to read; `summary` is what it adds
    to the line the person at the terminal sees."""

    reached: list[str] = field(default_factory=list)
    graded: Mapping[str, Any] | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)
    summary: Mapping[str, Any] = field(default_factory=dict)


class ITrialAssessor(Protocol):
    """Judges a trial as its experiment's type does."""

    def assess(self, trial: FinishedTrial) -> Assessment: ...


class ITrialReporter(Protocol):
    """Hears of each trial as it finishes."""

    def finished(self, record: TrialRecord, summary: Mapping[str, Any]) -> None: ...
