"""Brings one arm up as a workspace of its own."""

from __future__ import annotations

import logging
from typing import Any

from core.errors import LabError
from core.git import Identity, IWriteGit
from core.progress import IProgress
from core.winter import Fingerprint, IWinter
from modules.arms.arm_layout import ArmLayout
from modules.arms.arm_tree_service import ArmTreeService
from modules.arms.pins import IPinsRepository
from modules.arms.seal_service import SealService
from modules.arms.settings import ArmSettings, SubagentModel
from modules.arms.source_service import SourceService
from modules.arms.workspace_files import IWorkspaceFiles
from modules.experiment.model import Cell, Experiment
from modules.experiment.results_layout import ResultsLayout

logger = logging.getLogger(__name__)


class ArmService:
    """Materializes arms: the arm's tree as a commit, checked out in a lab env that winter initializes."""

    def __init__(
        self,
        experiment: Experiment,
        settings: ArmSettings,
        layout: ArmLayout,
        results: ResultsLayout,
        source: SourceService,
        trees: ArmTreeService,
        sealing: SealService,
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
        self._source = source
        self._trees = trees
        self._sealing = sealing
        self._git = git
        self._winter = winter
        self._files = files
        self._pins = pins
        self._progress = progress

    def require_capacity(self) -> None:
        """Every replicate gets its own trial env in each arm, and the probe one more."""
        need, envs = max(cell.replicates for cell in self._experiment.cells()) + 1, self._settings.envs
        if envs is not None and need > envs:
            raise LabError(
                f"{self._experiment.name} needs {need} trial envs per arm (replicates + t0); the lab's "
                f"{self._settings.workspace} entry holds envs = {envs}. Raise it (and the lab's ports_per_env to fit) "
                "or cut replicates."
            )

    def materialize(self, cell: Cell) -> dict[str, Any]:
        """Bring an arm up, or bring one that is already this definition up to date; what it turned out to be."""
        self.require_capacity()
        arm = cell.arm.name
        if self._pins.pins() is None:
            raise LabError("run `lab.py pin` first: every arm must share one set of pins")
        source = self._source.refresh()
        tree, env, root = self._trees.build(arm), self._layout.env(arm), self._layout.root(arm)
        if self._files.exists(root):
            if self._git.tree(root) != tree:
                raise LabError(
                    f"arm {arm} exists at a different definition; `winter ws destroy {env} --force` it first"
                )
        else:
            # The env's worktree checks out the branch named for the env, so the arm's commit goes there first. A trial
            # env lives inside that worktree, where `git show HEAD` shows this commit: it has no parent, and every
            # arm's carries the same message, or a trial could read its arm's treatment off its own HEAD.
            commit = self._git.commit_tree(source, tree, "workspace", Identity("winter", "winter@localhost"))
            self._git.set_branch(source, env, commit)
        self._progress.say(f"initializing arm {env} (worktree, port band, nested ws init) …")
        self._winter.init_env(self._layout.lab, env)
        if self._settings.binds_subagents:
            self._bind_subagents(cell)
        if self._settings.as_of:
            self._sealing.seal(arm, self._settings.as_of)
        return self._describe(arm)

    def fingerprint(self, arm: str) -> Fingerprint:
        return self._winter.fingerprint(self._layout.root(arm))

    def _describe(self, arm: str) -> dict[str, Any]:
        root = self._layout.root(arm)
        band, now = self._files.local_band(root), self.fingerprint(arm)
        described = {
            "arm": arm,
            "env": self._layout.env(arm),
            "commit": self._git.resolve(root, "HEAD"),
            "base_port": band.base_port,
            "service_prefix": band.service_prefix,
            "fingerprint": now.digest,
            "workspace": now.workspace,
            "standalones": now.standalones,
        }
        self._pins.save_arm(self._results.arm_record(arm), described)
        logger.info("arm %s is up at %s, fingerprint %s", arm, described["commit"], now.digest)
        return described

    def _bind_subagents(self, cell: Cell) -> None:
        """Point every agent the arm installs at one model, the experiment's for this harness or else the arm's own, so
        a session that delegates still measures only its arm's model. A fork or a generic agent is not a named agent,
        and inherits its parent's."""
        root, choice = self._layout.root(cell.arm.name), cell.choice
        bound = self._settings.subagents.get(choice.harness) or SubagentModel(choice.model, choice.effort)
        profile = f'model = "{bound.model}"' + (f', effort = "{bound.effort}"' if bound.effort else "")
        names = self._files.agent_names(root)
        block = "".join(f"\n[agent_model_overrides.{n}]\n{choice.harness} = {{ {profile} }}\n" for n in names)
        self._files.bind_agents(root, block)
        self._winter.init(root)
