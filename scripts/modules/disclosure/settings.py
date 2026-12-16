"""What the disclosure type needs to be told about an experiment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

KIND = "progressive-disclosure-check"

# Tools a trial may not use: it answers a question, so it writes nothing and reaches nothing outside the checkout.
READ_ONLY_DENY = (
    "Edit",
    "Write",
    "NotebookEdit",
    "WebFetch",
    "WebSearch",
    "Bash(git commit:*)",
    "Bash(git push:*)",
    "Bash(gh:*)",
    "Bash(sf:*)",
    "Bash(sfdx:*)",
    "Bash(acli:*)",
    "Bash(npm:*)",
    "Bash(npx:*)",
    "Bash(pnpm:*)",
    "Bash(yarn:*)",
    "Bash(tsx:*)",
    "Bash(node:*)",
    "Bash(curl:*)",
    "Bash(wget:*)",
    "Bash(aws:*)",
    "Bash(sst:*)",
    "Bash(psql:*)",
    "Bash(docker:*)",
    "Bash(op:*)",
)


@dataclass(frozen=True)
class GraderSettings:
    """Who grades an answer its markers did not settle: `votes` calls to a model, or no one."""

    uses_model: bool = True
    model: str = "claude-haiku-5-5"
    votes: int = 3


@dataclass(frozen=True)
class ComparisonRule:
    """The comparison declared before any trial: `treatment` counts as not worse while it trails `control` by no more
    than `margin`."""

    control: str
    treatment: str
    margin: float


@dataclass(frozen=True)
class DisclosureArm:
    """What an arm goes without: every question's target in a dark one, and the files it removes."""

    is_dark: bool = False
    remove: tuple[str, ...] = ()


@dataclass(frozen=True)
class DisclosureSettings:
    bench_repo: str
    arms: Mapping[str, DisclosureArm]
    grader: GraderSettings = field(default_factory=GraderSettings)
    comparison: ComparisonRule | None = None
    parallel: int = 4

    @property
    def dark_arm(self) -> str | None:
        return next((name for name, arm in self.arms.items() if arm.is_dark), None)


@dataclass(frozen=True)
class ExampleChoice:
    """The question and agent a report follows through every arm; `None` leaves the choice to the report."""

    question: str | None = None
    agent: str | None = None
