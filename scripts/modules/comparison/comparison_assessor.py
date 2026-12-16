"""Judges a comparison's trial as it ends."""

from __future__ import annotations

from modules.comparison.behavior import reached
from modules.comparison.judge import IJudge
from modules.comparison.settings import ComparisonSettings
from modules.trials.assessment import Assessment, FinishedTrial, ITrialAssessor


class ComparisonAssessor:
    """Notes what the trial reached, and has the judge grade what it left behind."""

    def __init__(self, settings: ComparisonSettings, judge: IJudge) -> None:
        self._settings = settings
        self._judge = judge

    def assess(self, trial: FinishedTrial) -> Assessment:
        return Assessment(reached=reached(trial.calls, self._settings.reached), graded=self._judge.grade(trial))


def _conforms_trial_assessor(x: ComparisonAssessor) -> ITrialAssessor:
    return x
