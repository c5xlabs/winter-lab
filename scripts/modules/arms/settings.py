"""What the arms module needs to be told about an experiment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ServedRepo:
    """A `[[repo]]` the lab serves to its arms in place of the remote: `patch` in every variant, then the variant's."""

    name: str
    base: str | None = None
    patch: str | None = None
    variants: Mapping[str, str] = field(default_factory=dict)
    message: str = "Update project files"
    author: str = "winter <winter@localhost>"


@dataclass(frozen=True)
class SubagentModel:
    """The model the agents an arm installs are bound to."""

    model: str
    effort: str | None


@dataclass(frozen=True)
class ArmPlan:
    """What one arm changes: a patch to the workspace, and the variant it takes of each served repo."""

    patch: str | None = None
    variants: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ArmSettings:
    """How an experiment's arms are cut. `envs` is how many trial envs the lab gives an arm, `None` for no limit."""

    experiment_dir: Path
    workspace: str
    base: str
    bench_repo: str
    seed_base: str
    plans: Mapping[str, ArmPlan]
    served: tuple[ServedRepo, ...] = ()
    as_of: str | None = None
    envs: int | None = None
    binds_subagents: bool = False
    subagents: Mapping[str, SubagentModel] = field(default_factory=dict)
