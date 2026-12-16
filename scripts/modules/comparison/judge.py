"""How a comparison is judged."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from modules.experiment.trial_record import TrialRecord
from modules.trials.assessment import FinishedTrial


class IJudge(Protocol):
    """Judges trials, and sets the arms side by side."""

    def grade(self, trial: FinishedTrial) -> Mapping[str, Any] | None:
        """What has to be judged while the trial's env is still as it was left; `None` when nothing has."""
        ...

    def counts(self, record: TrialRecord) -> bool:
        """Whether a trial is scored. One that never reached its end state, for a blocked tool or a spent budget,
        measured nothing, and must not be scored as a miss."""
        ...

    def verdict(self) -> str: ...
