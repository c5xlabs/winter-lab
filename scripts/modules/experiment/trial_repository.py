"""The seam to saved trials."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_record import TrialRecord


@dataclass(frozen=True)
class SavedSession:
    """What a session left behind: what it printed, and the harness's own copy where it keeps one."""

    transcript: str
    export: str = ""


@dataclass(frozen=True)
class SavedTrial:
    """A trial's record and where its files are."""

    files: TrialFiles
    record: TrialRecord


class IReadTrialRepository(Protocol):
    """Reads saved trials."""

    def find(self, files: TrialFiles) -> TrialRecord | None: ...

    def in_folder(self, folder: Path) -> list[SavedTrial]:
        """The trials recorded in one folder, by replicate."""
        ...

    def under(self, results: Path) -> list[SavedTrial]:
        """Every trial recorded anywhere under the results."""
        ...

    def session(self, files: TrialFiles) -> SavedSession | None:
        """`None` when the trial's transcript is gone."""
        ...

    def prompt(self, files: TrialFiles) -> str | None: ...

    def transcripts(self, root: Path) -> list[TrialFiles]:
        """The trials with a transcript under a folder, or the one a path names."""
        ...


class IWriteTrialRepository(IReadTrialRepository, Protocol):
    """Saves trials."""

    def save(self, files: TrialFiles, record: TrialRecord) -> None: ...

    def save_extra(self, files: TrialFiles, changed: Mapping[str, Any]) -> None:
        """Replace part of what a type keeps in a record, every other byte as it was."""
        ...

    def save_session(self, files: TrialFiles, session: SavedSession, prompt: str) -> None: ...

    def save_export(self, files: TrialFiles, export: str) -> None: ...

    def save_readable(self, files: TrialFiles, text: str) -> None: ...

    def save_patch(self, files: TrialFiles, patch: str) -> None: ...

    def save_verdict(self, path: Path, text: str) -> None: ...
