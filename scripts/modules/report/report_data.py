"""Gathers the numbers a report is made of."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence

from core.clock import IClock
from core.errors import LabError
from modules.experiment.model import Arm, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IReadTrialRepository
from modules.report.content import Data, IReportContent
from modules.report.report_files import IReportFiles
from modules.report.verdict_table import verdict_rows

# Factors the driver acts on. Two arms that differ in one are not twins, whatever their fingerprints say.
SETTINGS = {"harness", "model", "effort", "scenario"}
NAMING = {"name", "note", "replicates"}


class ReportData:
    """Puts the verdict and the records side by side, per arm, and refuses to go on when they disagree."""

    def __init__(
        self,
        experiment: Experiment,
        layout: ResultsLayout,
        content: IReportContent,
        trials: IReadTrialRepository,
        files: IReportFiles,
        clock: IClock,
    ) -> None:
        self._experiment = experiment
        self._layout = layout
        self._content = content
        self._trials = trials
        self._files = files
        self._clock = clock

    def collect(self) -> Data:
        name = self._experiment.name
        if (verdict := self._files.verdict()) is None:
            raise LabError(f"{name} has no results/verdict.md; run `lab.py verdict {name}` first")
        rows, prints = verdict_rows(verdict), self._files.fingerprints()
        saved = self._trials.under(self._layout.results)
        by_arm: dict[str, list[TrialRecord]] = defaultdict(list)
        for trial in saved:
            by_arm[trial.record.arm].append(trial.record)
        control = next((arm for arm in self._experiment.arms if not self._content.set_apart(arm)), None)
        if control is None:
            raise LabError(f"{name} has no arm to compare the others with")
        data: Data = {
            # A copy of an experiment keeps its name in its records, whatever its folder is called.
            "experiment": next((r.experiment for records in by_arm.values() for r in records), name),
            "kind": self._experiment.kind,
            "hypothesis": self._experiment.hypothesis,
            "built": self._clock.today(),
            "replicates": self._experiment.replicates,
            "arms": [
                self._arm(arm, control, by_arm[arm.name], rows.get(arm.name, {}), prints)
                for arm in self._experiment.arms
            ],
        }
        self._content.complete(data, saved)
        return data

    def _arm(
        self,
        arm: Arm,
        control: Arm,
        trials: Sequence[TrialRecord],
        row: Mapping[str, str],
        prints: Mapping[str, str | None],
    ) -> Data:
        trials = sorted(trials, key=self._content.order)
        valid = [r for r in trials if self._content.counts(r)]
        data: Data = {
            "name": arm.name,
            "label": self._label(arm),
            "note": arm.note,
            "role": self._role(arm, control, prints),
            "trials": len(trials),
            "valid": len(valid),
            "models": sorted({m for r in trials for m in r.models}),
            "latch": dict(Counter(r.atis_latch or "empty" for r in valid)),
            "unpriced": sorted({m for r in valid for m in r.unpriced_models}),
            "cost": [r.cost_usd for r in valid],
            "steps": [r.num_turns for r in valid],
            "seconds": [r.duration_s for r in valid],
            "verdict": dict(row),
        }
        data |= self._content.arm_data(arm, trials, row)
        if not self._content.agrees(data):
            raise LabError(
                f"arm {arm.name}: results/verdict.md and the records disagree; run "
                f"`lab.py verdict {self._experiment.name}`"
            )
        return data

    def _label(self, arm: Arm) -> str:
        if apart := self._content.set_apart(arm):
            return apart.label
        return " / ".join(str(arm.definition[f]) for f in self._experiment.factors if f in arm.definition) or arm.name

    def _role(self, arm: Arm, control: Arm, prints: Mapping[str, str | None]) -> str:
        if apart := self._content.set_apart(arm):
            return apart.role
        if arm is control:
            return "control"
        named = NAMING | (set(self._experiment.factors) - SETTINGS)
        mine, theirs = ({k: v for k, v in a.definition.items() if k not in named} for a in (arm, control))
        mark = prints.get(arm.name)
        return "twin" if mine == theirs and mark and mark == prints.get(control.name) else "treatment"
