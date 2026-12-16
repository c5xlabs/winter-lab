"""Prepares the envs trials run in."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from core.errors import LabError
from core.git import Identity, IWriteGit
from core.process_runner import IProcessRunner
from core.winter import IWinter
from modules.arms.arm_layout import ArmLayout
from modules.arms.served_repo_service import ServedRepoService
from modules.trials.bench_files import IBenchFiles
from modules.trials.settings import BenchSettings
from modules.trials.trial_env import TrialEnv

logger = logging.getLogger(__name__)


class TrialEnvService:
    """Brings a trial env up in an arm with its bench repo as the arm has it: reset, seeded, its removed files gone, its
    history cut where the bench cuts it, and its setup run, all outside the measured session."""

    def __init__(
        self,
        settings: BenchSettings,
        layout: ArmLayout,
        served: ServedRepoService,
        git: IWriteGit,
        winter: IWinter,
        files: IBenchFiles,
        runner: IProcessRunner,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._served = served
        self._git = git
        self._winter = winter
        self._files = files
        self._runner = runner
        self._restoring = threading.Lock()

    def prepare(self, arm: str, number: int) -> TrialEnv:
        """Trial env `t<number>`, fresh. Not safe to run for two envs at once: winter's state is shared."""
        root, name = self._require_arm(arm), f"t{number}"
        env = self._env(arm, root, name)
        aside = self._layout.put_aside(arm, name)
        self._files.put_link_back(env.repo, aside)  # winter and git see the env as they left it
        self._winter.init_env(root, name)
        self._git.check_out(env.repo, env.bench_commit)
        self._seed(env.repo)
        self._arrange_history(env, aside)
        for command in self._settings.setup:
            self._runner.run(["bash", "-c", command], cwd=env.repo, timeout=1800).require()
        logger.info("prepared %s in arm %s at %s", name, arm, env.bench_commit)
        return env

    def existing(self, arm: str, number: int) -> TrialEnv | None:
        root = self._require_arm(arm)
        env = self._env(arm, root, f"t{number}")
        return env if self._files.is_dir(env.path) else None

    def restore(self, env: TrialEnv) -> bool:
        """Put a shared env's repo back as its arm has it, and say whether anything had changed: what one trial changes,
        the next would read."""
        with self._restoring:
            if not self._git.is_changed(env.repo):
                return False
            self._git.discard_changes(env.repo)
            return True

    def _require_arm(self, arm: str) -> Path:
        root = self._layout.root(arm)
        if not self._files.is_dir(root):
            raise LabError(f"arm {arm} is not materialized; run `lab.py arm <experiment> {arm}`")
        return root

    def _env(self, arm: str, root: Path, name: str) -> TrialEnv:
        path = root / name
        return TrialEnv(arm, root, path, path / self._settings.repo, self._served.bench_commit(arm))

    def _seed(self, repo: Path) -> None:
        if seed := self._settings.seed:
            self._git.apply_staged(repo, seed.patch)
            self._git.commit(repo, seed.message, Identity.parse(seed.author))

    def _arrange_history(self, env: TrialEnv, aside: Path) -> None:
        history = self._settings.history
        gone = self._files.present(env.repo, self._settings.removed_files.get(env.arm, ()))
        if gone:
            self._git.remove(env.repo, gone)
        if history.squash:
            self._files.set_link_aside(env.repo, aside)
            self._git.start_over(env.repo, history.branch, history.message, Identity.parse(history.author))
        elif gone:
            self._git.commit(env.repo, history.removal_message, Identity.parse(history.author))
