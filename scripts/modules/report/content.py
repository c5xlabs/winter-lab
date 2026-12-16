"""What a report asks of an experiment's type."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from modules.experiment.model import Arm
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import SavedTrial

# A report's data, as `data.json` holds it; a figure is drawn from nothing else.
Data = dict[str, Any]
Figure = Callable[[Data], str]


@dataclass(frozen=True)
class Slot:
    """A figure's place in the page, and the heading it starts from."""

    figure: str
    title: str


@dataclass(frozen=True)
class SetApart:
    """An arm that is neither control, twin, nor treatment."""

    role: str
    label: str


@dataclass(frozen=True)
class ReportLayout:
    """A type's page. `main` carries the argument, each figure under the finding it supports; `appendix` holds the rest.
    `sections` fills the template's places for whole sections, and `figures` draws what only this type has, which those
    sections may name too."""

    title: str
    main: Sequence[Slot]
    appendix: Sequence[Slot]
    figures: Mapping[str, Figure]
    sections: Mapping[str, str] = field(default_factory=dict)


class IReportContent(Protocol):
    """Adds one type's numbers and figures to the report every type shares."""

    @property
    def layout(self) -> ReportLayout: ...

    def set_apart(self, arm: Arm) -> SetApart | None: ...

    def counts(self, record: TrialRecord) -> bool:
        """Whether a trial is scored, by the verdict's own rule."""
        ...

    def order(self, record: TrialRecord) -> Any:
        """What an arm's trials are listed by."""
        ...

    def arm_data(self, arm: Arm, trials: Sequence[TrialRecord], row: Mapping[str, str]) -> Data:
        """An arm's own numbers, its `headline` among them. `row` is its row of the verdict's table."""
        ...

    def agrees(self, arm: Data) -> bool:
        """Whether the verdict's row for an arm says what its trials do."""
        ...

    def complete(self, data: Data, trials: Sequence[SavedTrial]) -> None:
        """Add what needs every arm's numbers at once."""
        ...

    def finish(self, page: str, data: Data) -> str:
        """A last pass over the filled page."""
        ...
