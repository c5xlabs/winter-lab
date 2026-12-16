"""What the driver asks of an experiment's type. Everything outside a type's own package knows types only by this."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from core.errors import LabError
from modules.experiment.model import Cell


@dataclass(frozen=True)
class BenchTraits:
    """How a type's bench differs from a plain one. `removed_files` is by arm."""

    squash_by_default: bool = False
    removed_files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    denied_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunRequest:
    """A request to run trials. `flags` holds what the person set of the flags types add to `run`."""

    force: bool = False
    flags: Mapping[str, Any] = field(default_factory=dict)

    def refuse_flags(self, kind: str) -> None:
        if self.flags:
            named = ", ".join(f"--{name.replace('_', '-')}" for name in self.flags)
            raise LabError(f"{named}: not for an experiment of kind {kind}")


class IExperimentType(Protocol):
    """Runs and judges one experiment, as its type does."""

    def run(self, request: RunRequest) -> str:
        """Run every trial the experiment still lacks. Returns what there is to say about it, if anything."""
        ...

    def run_one(self, cell: Cell, replicate: int, force: bool) -> None: ...

    def verdict(self, flags: Mapping[str, Any]) -> str:
        """The scorecard, as markdown."""
        ...
