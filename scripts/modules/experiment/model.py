"""The experiment as a design: what it compares, and the cells that makes. Knows nothing of files or of any type."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from core.errors import LabError

DEFAULT_HARNESS = "claude"


@dataclass(frozen=True)
class SessionChoice:
    """What a trial's session runs on."""

    harness: str
    model: str
    effort: str | None


@dataclass(frozen=True)
class Arm:
    """One workspace definition under test. `definition` is everything the experiment wrote for it, which is what two
    arms are compared by."""

    name: str
    note: str = ""
    definition: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Agent:
    """A model and effort every arm is tried with, for an experiment that compares over several."""

    name: str
    definition: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Cell:
    """An arm, or one agent's share of it: the unit that has replicates and a place for its results."""

    arm: Arm
    agent: Agent | None
    choice: SessionChoice
    replicates: int
    factor_values: Mapping[str, Any]

    @property
    def label(self) -> str:
        return f"{self.arm.name}+{self.agent.name}" if self.agent else self.arm.name


@dataclass(frozen=True)
class Experiment:
    """A hypothesis and the arms that test it. `defaults` holds the settings an arm or agent may override."""

    name: str
    kind: str
    hypothesis: str
    arms: tuple[Arm, ...]
    agents: tuple[Agent, ...] = ()
    factors: tuple[str, ...] = ()
    defaults: Mapping[str, Any] = field(default_factory=dict)

    @property
    def replicates(self) -> int | None:
        return self.defaults.get("replicates")

    def arm(self, name: str) -> Arm:
        for arm in self.arms:
            if arm.name == name:
                return arm
        raise LabError(f"experiment {self.name} has no arm {name!r}")

    def cell(self, label: str) -> Cell:
        """A cell by its label: `<arm>`, or `<arm>+<agent>`."""
        arm, _, agent = label.partition("+")
        chosen = next((a for a in self.agents if a.name == agent), None)
        if agent and chosen is None:
            raise LabError(f"experiment {self.name} has no arm {label!r}")
        return self._cell(self.arm(arm), chosen)

    def cells(self, arm: Arm | None = None) -> list[Cell]:
        """Every cell the experiment runs, or one arm's: its arms, each split by agent where it has agents."""
        arms = [arm] if arm else self.arms
        return [self._cell(a, agent) for a in arms for agent in (self.agents or (None,))]

    def _cell(self, arm: Arm, agent: Agent | None) -> Cell:
        own = {**arm.definition, **(agent.definition if agent else {})}
        own["name"] = f"{arm.name}+{agent.name}" if agent else arm.name

        def setting(key: str, default: Any = None) -> Any:
            return own.get(key, self.defaults.get(key, default))

        return Cell(
            arm=arm,
            agent=agent,
            choice=SessionChoice(setting("harness", DEFAULT_HARNESS), setting("model"), setting("effort")),
            replicates=int(setting("replicates", 1)),
            factor_values={f: setting(f) for f in self.factors},
        )


def digest(*parts: str, length: int) -> str:
    """A name that says nothing. A trial reads its own directory, so a path that named the experiment or the arm would
    tell it what is under test."""
    return hashlib.sha256("/".join(parts).encode()).hexdigest()[:length]
