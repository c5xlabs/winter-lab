"""The progressive-disclosure check as an experiment type."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.errors import LabError
from core.progress import IProgress
from modules.arms.arm_service import ArmService
from modules.disclosure.bank import Bank, Question
from modules.disclosure.disclosure_judge import DisclosureJudge, counts
from modules.disclosure.settings import DisclosureSettings
from modules.experiment.experiment_type import IExperimentType, RunRequest
from modules.experiment.model import Cell, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_repository import IReadTrialRepository
from modules.trials.assessment import TrialTask
from modules.trials.trial_env_service import TrialEnvService
from modules.trials.trial_service import TrialService


class DisclosureType:
    """Asks every question in every arm of every agent. A replicate's trial env is prepared once per arm and shared by
    all its trials, which only read. The order is shuffled over arms and agents, so an hour of provider weather falls on
    all of them alike. A run stopped early resumes where it left off."""

    def __init__(
        self,
        experiment: Experiment,
        settings: DisclosureSettings,
        bank: Bank,
        layout: ResultsLayout,
        arms: ArmService,
        envs: TrialEnvService,
        runner: TrialService,
        judge: DisclosureJudge,
        trials: IReadTrialRepository,
        progress: IProgress,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._bank = bank
        self._layout = layout
        self._arms = arms
        self._envs = envs
        self._runner = runner
        self._judge = judge
        self._trials = trials
        self._progress = progress

    def run(self, request: RunRequest) -> str:
        """`questions` and `replicates` in the request's flags cut the run to some questions or the first replicates, as
        a first look does; `dry_run` only counts what is left."""
        self._layout.require_factors()
        self._arms.require_capacity()
        flags = request.flags
        bank = self._bank.only(flags["questions"]) if flags.get("questions") else self._bank
        last = max(cell.replicates for cell in self._experiment.cells())
        left: Counter[str] = Counter()
        for replicate in range(1, min(last, flags.get("replicates") or last) + 1):
            todo = self._todo(bank, replicate, request.force)
            left.update(task.cell.label for task in todo)
            if todo and not flags.get("dry_run"):
                self._run_replicate(todo, replicate)
        return self._describe(left) if flags.get("dry_run") else ""

    def run_one(self, cell: Cell, replicate: int, force: bool) -> None:
        raise LabError(
            f"{self._experiment.name} asks questions, so a trial needs one; use `run` with `--questions` and "
            "`--replicates`"
        )

    def verdict(self, flags: Mapping[str, Any]) -> str:
        return self._judge.verdict(regrade=bool(flags.get("regrade")))

    def _todo(self, bank: Bank, replicate: int, force: bool) -> list[TrialTask]:
        cells = [cell for cell in self._experiment.cells() if replicate <= cell.replicates]
        tasks = [self._task(cell, replicate, question) for cell in cells for question in bank.questions]
        return [task for task in tasks if force or self._is_unfinished(task)]

    def _task(self, cell: Cell, replicate: int, question: Question) -> TrialTask:
        # Asked as a teammate would type it, and nothing else.
        files = self._layout.trial(cell, replicate, question.id)
        return TrialTask(cell, replicate, question.prompt.strip(), files, subject=question.id, shares_env=True)

    def _is_unfinished(self, task: TrialTask) -> bool:
        record = self._trials.find(task.files)
        return record is None or not counts(record)

    def _run_replicate(self, todo: list[TrialTask], replicate: int) -> None:
        random.Random(f"{self._experiment.name}/{replicate}").shuffle(todo)
        self._progress.say(f"replicate {replicate}: {len(todo)} trials")
        arms = sorted({task.cell.arm.name for task in todo})
        envs = {arm: self._envs.prepare(arm, replicate) for arm in arms}
        with ThreadPoolExecutor(max_workers=self._settings.parallel) as pool:
            list(pool.map(lambda task: self._runner.run(task, envs[task.cell.arm.name]), todo))

    def _describe(self, left: Counter[str]) -> str:
        lines = []
        for label, n in left.items():
            choice = self._experiment.cell(label).choice
            lines.append(f"{n:5}  {label}  ({choice.model}, effort {choice.effort})")
        return "\n".join([*lines, f"{left.total():5}  trials to run, {self._settings.parallel} at a time"])


def _conforms_experiment_type(x: DisclosureType) -> IExperimentType:
    return x
