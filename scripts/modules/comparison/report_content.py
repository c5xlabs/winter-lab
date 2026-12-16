"""A comparison's part of a report."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from modules.comparison.judge import IJudge
from modules.comparison.report_figures import fig_drift, fig_outcomes, fig_trials
from modules.experiment.model import Arm
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import SavedTrial
from modules.report.content import Data, IReportContent, ReportLayout, SetApart, Slot

LAYOUT = ReportLayout(
    title="A/B comparison",
    main=(
        Slot("outcomes", "Outcome per arm"),
        Slot("drift", "Difference from the control, against the A/A twin's drift"),
        Slot("cost", "Cost, turns, and time per trial"),
    ),
    appendix=(Slot("trials", "Every trial"),),
    figures={"outcomes": fig_outcomes, "drift": fig_drift, "trials": fig_trials},
)


class ComparisonContent:
    """Reports the rate the judge scored each arm by, and every trial."""

    def __init__(self, judge: IJudge) -> None:
        self._judge = judge

    @property
    def layout(self) -> ReportLayout:
        return LAYOUT

    def set_apart(self, arm: Arm) -> SetApart | None:
        return None

    def counts(self, record: TrialRecord) -> bool:
        return self._judge.counts(record)

    def order(self, record: TrialRecord) -> int:
        return record.replicate

    def arm_data(self, arm: Arm, trials: Sequence[TrialRecord], row: Mapping[str, str]) -> Data:
        column = next((c for c in row if c.startswith(("Caught", "Fixed"))), "")
        found = re.match(r"(\d+)/(\d+)", row.get(column, ""))
        n, of = map(int, found.groups()) if found else (0, 0)
        return {
            "headline": {"label": (column or "judged").split(" (")[0].lower(), "n": n, "of": of},
            "records": [
                {
                    "replicate": r.replicate,
                    "valid": self.counts(r),
                    "reached": r.reached or [],
                    "fixed": (r.graded or {}).get("fixed"),
                    "cost": r.cost_usd,
                    "steps": r.num_turns,
                    "seconds": r.duration_s,
                    "models": r.models,
                }
                for r in trials
            ],
        }

    def agrees(self, arm: Data) -> bool:
        return arm["verdict"].get("Valid") == str(arm["valid"])

    def complete(self, data: Data, trials: Sequence[SavedTrial]) -> None:
        """Nothing: each arm's own numbers are all a comparison has."""

    def finish(self, page: str, data: Data) -> str:
        return page


def _conforms_report_content(x: ComparisonContent) -> IReportContent:
    return x
