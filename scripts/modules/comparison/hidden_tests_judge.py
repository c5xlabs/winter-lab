"""Judging a comparison by tests its trials never saw."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

from core.git import IWriteGit
from core.markdown_table import markdown_table
from core.process_runner import IProcessRunner
from core.values import mean, shown
from modules.arms.arm_layout import ArmLayout
from modules.comparison.judge import IJudge
from modules.comparison.junit import junit_outcomes
from modules.comparison.settings import HiddenTestsSettings
from modules.experiment.model import Arm, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IWriteTrialRepository
from modules.sessions.harness import Harnesses
from modules.trials.assessment import FinishedTrial
from modules.trials.bench_files import IBenchFiles
from modules.trials.leak_scan import LeakScan

TRIAL_HEAD = [
    "Trial",
    "Error",
    "End state",
    "Leaks",
    "Commits",
    "Targets passed",
    "Guards failed",
    "Fixed",
    "Cost $",
    "Turns",
    "Secs",
]
NOTE = (
    "A trial is fixed when every target test from the real fix passes and nothing else the judge's run collects fails. "
    "A trial that ended without its end state (budget, timeout, error) or reached past its arm is not scored; read its "
    "transcript. Counts this small measure the machinery: a difference smaller than the A/A twin's drift is not a "
    "difference."
)


class HiddenTestsJudge:
    """Lays the real fix's own tests over what a trial left, runs them, and counts the trials that fixed the work
    item."""

    def __init__(
        self,
        experiment: Experiment,
        settings: HiddenTestsSettings,
        arms: ArmLayout,
        layout: ResultsLayout,
        trials: IWriteTrialRepository,
        harnesses: Harnesses,
        leaks: LeakScan,
        git: IWriteGit,
        files: IBenchFiles,
        runner: IProcessRunner,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._arms = arms
        self._layout = layout
        self._trials = trials
        self._harnesses = harnesses
        self._leaks = leaks
        self._git = git
        self._files = files
        self._runner = runner

    def grade(self, trial: FinishedTrial) -> Mapping[str, Any] | None:
        s, repo, base = self._settings, trial.env.repo, trial.env.bench_commit
        self._git.stage(repo)
        self._trials.save_patch(trial.task.files, self._git.staged_diff(repo, base) + "\n")
        commits = self._git.count_after(repo, base)
        self._git.unstage(repo)
        self._files.lay_over(s.hidden, repo)
        junit = trial.task.files.junit
        argv = [part.replace("{junit}", str(junit)) for part in s.run]
        done = self._runner.run(argv, cwd=repo, timeout=s.timeout_s)
        xml = self._files.read(junit)
        outcomes = junit_outcomes(xml) if xml is not None else {}
        failed = sorted(test for test, ok in outcomes.items() if not ok)
        passed = [t for t in s.targets if outcomes.get(t) is True]
        guards = [t for t in failed if t not in s.targets]
        return {
            "commits": commits,
            "collected": len(outcomes),
            "targets": len(s.targets),
            "targets_passed": len(passed),
            "guards_failed": len(guards),
            "fixed": bool(outcomes) and len(passed) == len(s.targets) and not guards,
            "exit": done.exit_code,
            "failed": failed,
            "tail": "" if outcomes else (done.stdout + done.stderr)[-2000:],
        }

    def counts(self, record: TrialRecord) -> bool:
        return not record.is_void and record.end_state is not None and bool(record.graded)

    def verdict(self) -> str:
        records = {arm.name: self._scanned(arm) for arm in self._experiment.arms}
        head = [
            "Arm",
            "What differs",
            "Trials",
            "Valid",
            "Tampered",
            "Leaked",
            "No end state",
            "Fixed (of valid)",
            f"Mean targets passed (of {len(self._settings.targets)})",
            "Mean guards failed",
            "Mean cost $",
            "Mean turns",
            "Mean secs",
        ]
        arms = [self._arm_row(arm, records[arm.name]) for arm in self._experiment.arms]
        trials = [_trial_row(r) for rs in records.values() for r in rs]
        return (
            "\n".join(
                [
                    f"# Verdict — `{self._experiment.name}`",
                    "",
                    f"Hypothesis: {self._experiment.hypothesis}",
                    "",
                    *markdown_table(head, arms),
                    "",
                    "## Trials",
                    "",
                    *markdown_table(TRIAL_HEAD, trials),
                    "",
                    NOTE,
                ]
            )
            + "\n"
        )

    def _scanned(self, arm: Arm) -> list[TrialRecord]:
        """The arm's records, scanned for leaks with the patterns as they are now, so one corrected after a run judges
        every trial."""
        cell, root, out = self._experiment.cell(arm.name), self._arms.root(arm.name), []
        for saved in self._trials.in_folder(self._layout.folder(cell)):
            if session := self._trials.session(saved.files):
                calls = self._harnesses.named(cell.choice.harness).tool_calls(session)
                out.append(dataclasses.replace(saved.record, leaks=self._leaks.leaks(calls, root)))
            else:
                out.append(saved.record)
        return out

    def _arm_row(self, arm: Arm, records: list[TrialRecord]) -> list[object]:
        valid = [r for r in records if self.counts(r)]
        grades = [r.graded or {} for r in valid]
        return [
            f"`{arm.name}`",
            arm.note,
            len(records),
            len(valid),
            sum(r.tampered for r in records),
            sum(bool(r.leaks) for r in records),
            sum((r.is_error or r.end_state is None) and not r.leaks for r in records),
            f"{sum(g['fixed'] for g in grades)}/{len(valid)}",
            shown(mean(g["targets_passed"] for g in grades), ".1f"),
            shown(mean(g["guards_failed"] for g in grades), ".1f"),
            shown(mean(r.cost_usd for r in valid)),
            shown(mean(r.num_turns for r in valid), ".1f"),
            shown(mean(r.duration_s for r in valid), ".0f"),
        ]


def _trial_row(record: TrialRecord) -> list[object]:
    g = record.graded or {}
    return [
        f"`{record.arm}` r{record.replicate}",
        record.is_error,
        record.end_state is not None,
        len(record.leaks or []),
        g.get("commits", "—"),
        f"{g.get('targets_passed', '—')}/{g.get('targets', '—')}",
        g.get("guards_failed", "—"),
        g.get("fixed", "—"),
        shown(record.cost_usd),
        record.num_turns,
        shown(record.duration_s, ".0f"),
    ]


def _conforms_judge(x: HiddenTestsJudge) -> IJudge:
    return x
