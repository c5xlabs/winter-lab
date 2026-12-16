"""The comparison as an experiment type."""

from __future__ import annotations

import re
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.errors import LabError
from core.progress import IProgress
from modules.arms.arm_service import ArmService
from modules.comparison.judge import IJudge
from modules.comparison.settings import KIND, ComparisonSettings
from modules.experiment.experiment_type import IExperimentType, RunRequest
from modules.experiment.model import Cell, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_repository import IReadTrialRepository
from modules.trials.assessment import TrialTask
from modules.trials.bench_files import IBenchFiles
from modules.trials.trial_env_service import TrialEnvService
from modules.trials.trial_service import TrialService


class ComparisonType:
    """Runs a comparison in waves: all arms of one replicate side by side, so they share the same hour of provider
    weather."""

    def __init__(
        self,
        experiment: Experiment,
        settings: ComparisonSettings,
        layout: ResultsLayout,
        arms: ArmService,
        envs: TrialEnvService,
        runner: TrialService,
        judge: IJudge,
        trials: IReadTrialRepository,
        files: IBenchFiles,
        progress: IProgress,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._layout = layout
        self._arms = arms
        self._envs = envs
        self._runner = runner
        self._judge = judge
        self._trials = trials
        self._files = files
        self._progress = progress

    def run(self, request: RunRequest) -> str:
        request.refuse_flags(KIND)
        self._layout.require_factors()
        self._arms.require_capacity()
        cells = self._experiment.cells()
        for replicate in range(1, (self._experiment.replicates or 1) + 1):
            self._progress.say(f"wave {replicate}: {', '.join(c.label for c in cells)}")
            tasks = [self._task(cell, replicate) for cell in cells]
            todo = [t for t in tasks if request.force or self._trials.find(t.files) is None]
            # One after another: winter's state is not safe to change from two places at once.
            envs = [self._envs.prepare(t.cell.arm.name, replicate) for t in todo]
            with ThreadPoolExecutor(max_workers=len(todo) or 1) as pool:
                list(pool.map(self._runner.run, todo, envs))
        return ""

    def run_one(self, cell: Cell, replicate: int, force: bool) -> None:
        self._layout.require_factors()
        task = self._task(cell, replicate)
        if not force and self._trials.find(task.files) is not None:
            raise LabError(f"{task.files.record} exists; pass --force to rerun")
        self._runner.run(task, self._envs.prepare(cell.arm.name, replicate))

    def verdict(self, flags: Mapping[str, Any]) -> str:
        return self._judge.verdict()

    def _task(self, cell: Cell, replicate: int) -> TrialTask:
        if (path := self._settings.prompts.get(cell.arm.name)) is None:
            raise LabError(f"arm {cell.arm.name} has no prompt; set `prompt` in [bench] or the arm")
        if (text := self._files.read(path)) is None:
            raise LabError(f"arm {cell.arm.name}'s prompt, {path}, does not exist")
        # A bench's comments are the lab's, about what it changed. A trial never reads them, or it would know it is a
        # bench and, on a replay, which commit holds the real fix.
        prompt = re.sub(r"<!--.*?-->\s*", "", text, flags=re.S)
        return TrialTask(cell, replicate, prompt, self._layout.trial(cell, replicate))


def _conforms_experiment_type(x: ComparisonType) -> IExperimentType:
    return x
