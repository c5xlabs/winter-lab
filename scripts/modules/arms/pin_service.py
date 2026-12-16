"""Freezes what every arm of an experiment shares, once."""

from __future__ import annotations

import logging
from pathlib import Path

from core.errors import LabError
from core.git import IWriteGit
from core.progress import IProgress
from core.winter import IWinter
from modules.arms.arm_layout import ArmLayout
from modules.arms.arm_tree_service import ArmTreeService
from modules.arms.pins import IPinsRepository, Pins
from modules.arms.settings import ArmSettings
from modules.arms.source_service import SourceService
from modules.arms.workspace_files import IWorkspaceFiles
from modules.experiment.model import Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_repository import IReadTrialRepository

logger = logging.getLogger(__name__)


class PinService:
    """Brings the workspace up at its base in a throwaway env, lets winter freeze it, and keeps the diff. Every arm is
    cut from the base and that diff, so all share one set of pins."""

    def __init__(
        self,
        experiment: Experiment,
        settings: ArmSettings,
        layout: ArmLayout,
        results: ResultsLayout,
        trials: IReadTrialRepository,
        source: SourceService,
        trees: ArmTreeService,
        git: IWriteGit,
        winter: IWinter,
        files: IWorkspaceFiles,
        pins: IPinsRepository,
        progress: IProgress,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._layout = layout
        self._results = results
        self._trials = trials
        self._source = source
        self._trees = trees
        self._git = git
        self._winter = winter
        self._files = files
        self._pins = pins
        self._progress = progress

    def pin(self) -> Pins:
        name = self._experiment.name
        if self._trials.under(self._results.results):
            raise LabError(f"{name} already has trials; never re-pin one — start a new experiment")
        source = self._source.refresh()
        base = self._git.resolve(source, self._settings.base)
        env = f"{name}-pin"
        if self._files.exists(self._layout.lab / env):
            raise LabError(f"lab env {env} exists from an earlier pin; `winter ws destroy {env} --force` it first")
        self._git.set_branch(source, env, base)
        self._progress.say(f"initializing {env} at {base[:12]} to freeze its extensions …")
        self._winter.init_env(self._layout.lab, env)
        pins = self._freeze(self._layout.env_root(env), base)
        self._winter.destroy_env(self._layout.lab, env)
        self._git.delete_branch(source, env)
        self._pins.save_pins(*pins)
        logger.info("pinned %s at %s with %d extensions", name, base, len(pins[0].extensions))
        self._check_patches()
        return pins[0]

    def _freeze(self, root: Path, base: str) -> tuple[Pins, str]:
        self._winter.freeze(root)
        if self._settings.as_of:
            self._move_back(root, self._settings.as_of)
        # Staged first: the lock is a new file, and a plain diff skips untracked ones.
        frozen = self._files.frozen_files(root)
        self._git.stage(root, frozen)
        patch = self._git.staged_diff(root, paths=frozen)
        held = {e["name"]: e["commit"] for e in self._files.read_lock(root).get("standalone", [])}
        return Pins(base, held), patch + "\n" if patch else ""

    def _move_back(self, root: Path, as_of: str) -> None:
        """Move every pin back to the commit its extension's mainline stood at `as_of`, so a replayed bench reads the
        harness as it was when the work began."""
        config, lock = self._files.read_config(root), self._files.read_lock(root)
        paths = {s["name"]: s.get("path", s["name"]) for s in config.get("standalone_repository", [])}
        moves = []
        for entry in lock.get("standalone", []):
            name, now = entry["name"], entry["commit"]
            then = self._git.mainline_at(root / paths[name], as_of)
            if then is None:
                # Younger than the replayed work: no version of it existed then, so it stays as the freeze found it.
                self._progress.say(f"  {name}: no commit before {as_of}; kept at {now[:10]}")
            elif then != now:
                self._progress.say(f"  {name}: {now[:10]} -> {then[:10]} (as of {as_of})")
                moves.append((now, then))
        self._files.replace_in_frozen(root, moves)

    def _check_patches(self) -> None:
        """Arm patches are diffs against the pinned workspace; say now which no longer apply."""
        for arm, plan in self._settings.plans.items():
            if plan.patch:
                try:
                    self._trees.build(arm)
                except LabError as e:
                    self._progress.say(f"arm {arm}: patch does not apply to the pinned workspace\n{e}")
