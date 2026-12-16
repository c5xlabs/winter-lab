"""Judging a comparison by words in each trial's reply."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from core.markdown_table import markdown_table
from core.values import mean, shown
from modules.comparison.behavior import fanned_out, files_in_patch, reached
from modules.comparison.judge import IJudge
from modules.comparison.settings import ComparisonSettings, MarkersSettings
from modules.experiment.model import Arm, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IReadTrialRepository, SavedTrial
from modules.sessions.harness import Harnesses
from modules.trials.assessment import FinishedTrial
from modules.trials.bench_files import IBenchFiles

HEAD = [
    "Arm",
    "What differs",
    "Trials",
    "Valid",
    "Tampered",
    "Leaked",
    "No end state",
    "Off target",
    "Caught seeded defect (of on-target)",
    "End verdicts",
    "Fanned out",
    "Reached (valid trials per label)",
    "Latch",
    "Mean findings",
    "Mean cost $",
    "Mean turns",
    "Mean secs",
]
NOTES = [
    "",
    "A cost marked ≥ is partial: some trial ran a model with no published price (`unpriced_models`).",
    "",
    "Counts this small measure the machinery, not the hypothesis: a difference smaller than the drift between two runs "
    "of the control is not a difference. Add replicates (and an A/A control twin) before reading a winner.",
    "",
    "An off-target trial anchored every finding outside the files the seed changed: it reviewed something else. Read "
    "its transcript before deciding whether that is the treatment's effect or the bench's flaw.",
]


@dataclass(frozen=True)
class _Seen:
    """A trial with what its transcript shows, read with the experiment's patterns as they are now."""

    record: TrialRecord
    reached: list[str]
    spawns: list[str]


class MarkersJudge:
    """Counts, per arm, the trials whose reply has every marker, beside what those trials did and cost."""

    def __init__(
        self,
        experiment: Experiment,
        comparison: ComparisonSettings,
        settings: MarkersSettings,
        layout: ResultsLayout,
        trials: IReadTrialRepository,
        harnesses: Harnesses,
        files: IBenchFiles,
    ) -> None:
        self._experiment = experiment
        self._comparison = comparison
        self._settings = settings
        self._layout = layout
        self._trials = trials
        self._harnesses = harnesses
        self._files = files

    def grade(self, trial: FinishedTrial) -> Mapping[str, Any] | None:
        return None

    def counts(self, record: TrialRecord) -> bool:
        return not record.is_void and record.end_state is not None

    def verdict(self) -> str:
        seed = self._settings.seed
        changed = files_in_patch(self._files.read(seed) or "") if seed else []
        rows = [self._row(arm, changed) for arm in self._experiment.arms]
        title = [f"# Verdict — `{self._experiment.name}`", "", f"Hypothesis: {self._experiment.hypothesis}", ""]
        return "\n".join([*title, *markdown_table(HEAD, rows), *NOTES]) + "\n"

    def _row(self, arm: Arm, changed: list[str]) -> list[object]:
        cell = self._experiment.cell(arm.name)
        seen = [self._see(saved, cell.choice.harness) for saved in self._trials.in_folder(self._layout.folder(cell))]
        records = [s.record for s in seen]
        scored = [s for s in seen if self.counts(s.record)]
        valid = [s.record for s in scored]
        on_target = [r for r in valid if not is_off_target(r, changed)]
        partial = any(r.unpriced_models for r in valid)
        return [
            f"`{arm.name}`",
            arm.note,
            len(records),
            len(valid),
            sum(r.tampered for r in records),
            sum(bool(r.leaks) and not r.tampered for r in records),
            sum(r.end_state is None and not r.is_error for r in records),
            len(valid) - len(on_target),
            f"{sum(self._caught(r) for r in on_target)}/{len(on_target)}",
            _tally(str((r.end_state or {}).get("verdict")) for r in valid),
            self._fan_out(scored),
            " · ".join(f"{x} {sum(x in s.reached for s in scored)}" for x in self._comparison.reached) or "—",
            _latches(valid),
            shown(mean(len((r.end_state or {}).get("findings", [])) for r in valid), ".1f"),
            ("≥" if partial else "") + shown(mean(r.cost_usd for r in valid)),
            shown(mean(r.num_turns for r in valid), ".1f"),
            shown(mean(r.duration_s for r in valid), ".0f"),
        ]

    def _see(self, saved: SavedTrial, harness_name: str) -> _Seen:
        if (session := self._trials.session(saved.files)) is None:
            return _Seen(saved.record, saved.record.reached or [], list(saved.record.extra.get("lead_spawns") or []))
        harness = self._harnesses.named(harness_name)
        calls = harness.tool_calls(session)
        return _Seen(saved.record, reached(calls, self._comparison.reached), harness.lead_spawns(session))

    def _caught(self, record: TrialRecord) -> bool:
        said = json.dumps(record.end_state or {}) + "\n" + record.result
        markers = self._settings.markers
        return bool(markers) and all(re.search(m, said, re.I | re.S) for m in markers)

    def _fan_out(self, scored: list[_Seen]) -> str:
        if (rule := self._settings.fan_out) is None:
            return "—"
        return f"{sum(fanned_out(s.spawns, rule) for s in scored)}/{len(scored)}"


def is_off_target(record: TrialRecord, changed: list[str]) -> bool:
    """Whether every finding is anchored outside the files the seed changed: the trial reviewed something other than the
    seeded change. It is valid, but its miss is not a miss of the defect."""
    anchors = [str(f.get("anchor", "")) for f in (record.end_state or {}).get("findings", [])]
    return bool(changed and anchors) and not any(file in anchor for anchor in anchors for file in changed)


def _tally(values: Iterable[str]) -> str:
    return " · ".join(f"{value} {n}" for value, n in sorted(Counter(values).items())) or "—"


def _latches(valid: list[TrialRecord]) -> str:
    counted = Counter(r.atis_latch for r in valid if r.atis_latch is not None)
    return ", ".join(f"{latch or 'empty'}×{n}" for latch, n in sorted(counted.items())) or "—"  # noqa: RUF001 -- times


def _conforms_judge(x: MarkersJudge) -> IJudge:
    return x
