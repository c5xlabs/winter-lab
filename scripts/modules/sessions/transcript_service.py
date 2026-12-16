"""Turns saved sessions into things a person can read, and keeps what a harness would prune."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path

from core.errors import LabError
from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_repository import IWriteTrialRepository, SavedSession
from modules.sessions.harness import Harnesses


class TranscriptService:
    """Writes readable transcripts and session exports beside the trials they belong to."""

    def __init__(self, harnesses: Harnesses, trials: IWriteTrialRepository) -> None:
        self._harnesses = harnesses
        self._trials = trials

    def write_readable(self, files: TrialFiles) -> Path:
        """The prompt the trial was sent, then its session, as markdown."""
        if (session := self._trials.session(files)) is None:
            raise LabError(f"{files.transcript} does not exist")
        harness = self._harnesses.that_wrote(session.transcript)
        if not session.export and (export := harness.export(session.transcript)) is not None:
            self._trials.save_export(files, export)
            session = SavedSession(session.transcript, export)
        prompt = self._trials.prompt(files)
        asked = (
            "(not recorded: this trial predates prompt recording)"
            if prompt is None
            else "".join("> " + line for line in prompt.splitlines(keepends=True))
        )
        head = f"# {files.folder.name} / {files.stem}\n\n## Prompt\n\n{asked}\n\n"
        self._trials.save_readable(files, head + "## Session\n\n" + harness.markdown(session))
        return files.readable

    def export_missing(self, roots: Sequence[Path], *, again: bool) -> Iterator[tuple[TrialFiles, int]]:
        """Keep a copy of each session under `roots` whose harness has one and whose trial does not yet, or of all of
        them. Yields each trial with the rows saved, 0 when the harness no longer holds the session."""
        for files in (f for root in roots for f in self._trials.transcripts(root)):
            session = self._trials.session(files)
            if session is None or (session.export and not again):
                continue
            export = self._harnesses.that_wrote(session.transcript).export(session.transcript)
            if export is None:
                continue
            if export:
                self._trials.save_export(files, export)
            yield files, export.count("\n")
