"""Where each trial's files lie. Computes paths; reads and writes nothing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.errors import LabError
from modules.experiment.model import Cell, Experiment


@dataclass(frozen=True)
class TrialFiles:
    """One trial's files, side by side under one stem."""

    folder: Path
    stem: str

    @property
    def record(self) -> Path:
        return self.folder / f"{self.stem}.json"

    @property
    def transcript(self) -> Path:
        return self.folder / f"{self.stem}.transcript.jsonl"

    @property
    def export(self) -> Path:
        """The harness's own copy of the session, for a harness whose transcript leaves some out."""
        return self.folder / f"{self.stem}.opencode.jsonl"

    @property
    def prompt(self) -> Path:
        return self.folder / f"{self.stem}.prompt.md"

    @property
    def readable(self) -> Path:
        return self.folder / f"{self.stem}.md"

    @property
    def patch(self) -> Path:
        return self.folder / f"{self.stem}.patch"

    @property
    def junit(self) -> Path:
        return self.folder / f"{self.stem}.junit.xml"

    @classmethod
    def beside(cls, path: Path) -> TrialFiles:
        """The files of the trial that `path`, its record or its transcript, belongs to."""
        name = path.name
        stem = name.removesuffix(".transcript.jsonl") if name.endswith(".transcript.jsonl") else path.stem
        return cls(path.parent, stem)


class ResultsLayout:
    """Lays an experiment's results out by its factors: `results/<value of each factor>/`, with a level below for a
    trial's task where its type gives each trial one. An experiment without factors predates them and keeps
    `results/<arm>/r<replicate>`."""

    def __init__(self, experiment: Experiment, results: Path) -> None:
        self._experiment = experiment
        self.results = results

    @property
    def verdict(self) -> Path:
        return self.results / "verdict.md"

    def arm_record(self, arm: str) -> Path:
        return self.results / f"arm-{arm}.json"

    def folder(self, cell: Cell, task: str | None = None) -> Path:
        folder = self.results.joinpath(*self._levels(cell))
        return folder / task if task else folder

    def trial(self, cell: Cell, replicate: int, task: str | None = None) -> TrialFiles:
        stem = str(replicate) if self._experiment.factors else f"r{replicate}"
        return TrialFiles(self.folder(cell, task), stem)

    def require_factors(self) -> None:
        """Refuse an experiment whose trials would have nowhere of their own."""
        if not self._experiment.factors:
            raise LabError(
                f"{self._experiment.name} declares no `factors`; every experiment names the factors its results are "
                "laid out by (winter-lab:/context/rules.md#lab:declared-factors)"
            )
        taken: dict[Path, str] = {}
        for cell in self._experiment.cells():
            folder = self.folder(cell)
            if folder in taken:
                shared = folder.relative_to(self.results)
                raise LabError(f"arms {taken[folder]} and {cell.label} share the cell {shared}")
            taken[folder] = cell.label

    def _levels(self, cell: Cell) -> list[str]:
        if not self._experiment.factors:
            return [cell.label]
        for factor, value in cell.factor_values.items():
            if value is None:
                raise LabError(f"arm {cell.label} sets no value for factor {factor!r}")
        return [str(v).replace("/", "-") for v in cell.factor_values.values()]  # `openai/gpt` is one level, not two
