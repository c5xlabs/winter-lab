"""What the comparison type needs to be told about an experiment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

KIND = "compare"


@dataclass(frozen=True)
class FanOutRule:
    """When a lead counts as having fanned out: it spawned `least` agents itself, or one of the named `leads`."""

    least: int = 2
    leads: tuple[str, ...] = ()


@dataclass(frozen=True)
class ComparisonSettings:
    """What every comparison has: the prompt each arm's trials get, and what to look for in what they did. An arm whose
    prompt is the variable has its own."""

    prompts: Mapping[str, Path]
    reached: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MarkersSettings:
    """Judging by words: a trial caught the defect when every marker is in its reply. No markers, no judgment. `seed` is
    the change the trials were to look at."""

    markers: tuple[str, ...] = ()
    fan_out: FanOutRule | None = None
    seed: Path | None = None


@dataclass(frozen=True)
class HiddenTestsSettings:
    """Judging by tests the trial never saw. `run` writes junit XML to the path put in for `{junit}`."""

    hidden: Path
    run: tuple[str, ...]
    targets: tuple[str, ...] = ()
    timeout_s: int = 1800
