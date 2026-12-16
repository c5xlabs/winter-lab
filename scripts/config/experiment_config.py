"""One experiment's configuration: `experiment.toml`, with its scenario under it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from config.lab_config import LabConfig
from config.toml_file import read_toml, required
from core.errors import LabError
from modules.arms.settings import ArmPlan, ArmSettings, ServedRepo, SubagentModel
from modules.experiment.experiment_type import BenchTraits
from modules.experiment.model import Agent, Arm, Experiment
from modules.sessions.settings import ClaudeSettings, OpencodeSettings
from modules.trials.settings import BenchSettings, HistorySettings, SeedSettings, TrialSettings

DEFAULT_KIND = "compare"
SCENARIO_FILES = ("seed", "work_item")  # the scenario keys that name a file beside it


@dataclass(frozen=True)
class ExperimentConfig:
    """Derives each shared module's settings. A type's own are derived by its file beside this one, from `values`."""

    lab: LabConfig
    directory: Path
    values: Mapping[str, Any]

    @classmethod
    def load(cls, lab: LabConfig, experiment: str) -> ExperimentConfig:
        """An experiment by its name, or by a path to its folder."""
        for directory in (lab.root / "experiments" / experiment, Path(experiment)):
            if (directory / "experiment.toml").is_file():
                values = read_toml(directory / "experiment.toml")
                return cls(lab, directory.resolve(), _with_scenario(lab, values))
        raise LabError(f"the lab has no experiment {experiment!r}")

    @property
    def name(self) -> str:
        return self.directory.name

    @property
    def kind(self) -> str:
        return self.values.get("kind", DEFAULT_KIND)

    @property
    def bench(self) -> Mapping[str, Any]:
        return required(self.values, "bench", self.name)

    @property
    def judge(self) -> Mapping[str, Any]:
        return self.values.get("judge", {})

    @property
    def bench_repo(self) -> str:
        return required(self.bench, "repo", f"{self.name}'s [bench]")

    @property
    def seed_patch(self) -> Path | None:
        return self.file(self.bench.get("seed"))

    def file(self, name: str | None) -> Path | None:
        """A file the experiment names, beside `experiment.toml` unless absolute."""
        return self.directory / name if name else None

    @cached_property
    def experiment(self) -> Experiment:
        return Experiment(
            name=self.name,
            kind=self.kind,
            hypothesis=self.values.get("hypothesis", ""),
            arms=tuple(
                Arm(required(arm, "name", f"an [[arm]] of {self.name}"), arm.get("note", ""), arm)
                for arm in self.values.get("arm", [])
            ),
            agents=tuple(
                Agent(required(agent, "name", f"an [[agent]] of {self.name}"), agent)
                for agent in self.values.get("agent", [])
            ),
            factors=tuple(self.values.get("factors") or ()),
            defaults={k: v for k, v in self.values.items() if not _is_table(v)},
        )

    @property
    def arm_settings(self) -> ArmSettings:
        workspace = required(self.values, "workspace", self.name)
        return ArmSettings(
            experiment_dir=self.directory,
            workspace=workspace,
            base=required(self.values, "base", self.name),
            bench_repo=self.bench_repo,
            seed_base=required(self.bench, "seed_base", f"{self.name}'s [bench]"),
            plans={
                arm.name: ArmPlan(arm.definition.get("patch"), arm.definition.get("repos") or {})
                for arm in self.experiment.arms
            },
            served=tuple(_served_repo(repo) for repo in self.values.get("repo", [])),
            as_of=self.bench.get("as_of"),
            envs=self.lab.envs_for(workspace),
            binds_subagents=bool(self.values.get("subagents_follow_arm") or self.values.get("subagents")),
            subagents={
                harness: SubagentModel(bound["model"], bound.get("effort"))
                for harness, bound in (self.values.get("subagents") or {}).items()
            },
        )

    @property
    def trial_settings(self) -> TrialSettings:
        return TrialSettings(
            timeout_s=int(self.values.get("timeout_s", TrialSettings.timeout_s)),
            cwd=self.bench.get("cwd"),
            work_item=self.file(self.bench.get("work_item")),
            leaks=tuple(self.judge.get("leaks", ())),
        )

    @property
    def account_connectors(self) -> bool:
        return bool(self.values.get("account_connectors"))

    @property
    def opencode_settings(self) -> OpencodeSettings:
        return OpencodeSettings(config=self.values.get("opencode_config"), prices=self.values.get("prices", {}))

    def bench_settings(self, traits: BenchTraits) -> BenchSettings:
        bench, seed = self.bench, self.seed_patch
        history = {
            "branch": bench.get("squash_branch"),
            "message": bench.get("squash_message"),
            "removal_message": bench.get("dark_message"),
            "author": bench.get("seed_author"),
        }
        return BenchSettings(
            repo=self.bench_repo,
            seed=SeedSettings(
                seed, **_given({"message": bench.get("seed_message"), "author": bench.get("seed_author")})
            )
            if seed
            else None,
            history=HistorySettings(squash=bool(bench.get("squash", traits.squash_by_default)), **_given(history)),
            removed_files=traits.removed_files,
            setup=tuple(bench.get("setup", ())),
        )

    def claude_settings(self, traits: BenchTraits) -> ClaudeSettings:
        values = self.values
        return ClaudeSettings(
            budget_usd=values.get("budget_usd_per_trial"),
            denied_tools=(*traits.denied_tools, *(values.get("disallowed_tools") or ())),
            allowed_tools=tuple(self.bench.get("allowed_tools") or ()),
            excluded_context=self.lab.context_files if values.get("isolate_lab_context", True) else (),
            prompt_cache_ttl=values.get("prompt_cache_ttl"),
            **_given(
                {"permission_mode": values.get("permission_mode"), "setting_sources": values.get("setting_sources")}
            ),
        )


def _with_scenario(lab: LabConfig, values: dict[str, Any]) -> dict[str, Any]:
    """`values` with the frozen input `[bench].scenario` names, shared between experiments, as the bench's defaults."""
    bench = values.get("bench", {})
    if not (name := bench.get("scenario")):
        return values
    root = lab.root / "scenarios" / name
    scenario = read_toml(root / "scenario.toml")
    scenario |= {key: str(root / scenario[key]) for key in SCENARIO_FILES if key in scenario}
    judge = values.get("judge", {})
    leaks = [*judge.get("leaks", []), *scenario.get("leaks", [])]
    return {**values, "bench": {**scenario, **bench}, "judge": {**judge, "leaks": leaks}}


def _served_repo(repo: Mapping[str, Any]) -> ServedRepo:
    return ServedRepo(
        name=required(repo, "name", "a [[repo]]"),
        base=repo.get("base"),
        patch=repo.get("patch"),
        variants=repo.get("variants") or {},
        **_given({"message": repo.get("message"), "author": repo.get("author")}),
    )


def _given(settings: Mapping[str, Any]) -> dict[str, Any]:
    """The settings that were written, so each other one keeps the default its dataclass declares."""
    return {k: v for k, v in settings.items() if v is not None}


def _is_table(value: object) -> bool:
    return isinstance(value, dict) or (isinstance(value, list) and any(isinstance(item, dict) for item in value))
