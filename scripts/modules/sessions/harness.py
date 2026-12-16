"""What the driver asks of a coding-agent harness, and what a session says in the driver's own terms."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from core.errors import LabError
from modules.experiment.model import SessionChoice
from modules.experiment.trial_repository import SavedSession


@dataclass(frozen=True)
class ToolCall:
    """One tool call a session or its subagents made, in order."""

    index: int
    tool: str
    input: Mapping[str, Any]
    result: str = ""
    by_subagent: bool = False


@dataclass(frozen=True)
class SessionSummary:
    """How a session closed."""

    result: str
    is_error: bool | None  # `None` when the session did not say
    cost_usd: float | None = None
    unpriced_models: list[str] = field(default_factory=list)
    num_turns: int | None = None
    segments: int | None = None
    permission_denials: int = 0
    usage: Any = None
    model_usage: Mapping[str, Any] | None = None
    subagents: int = 0


class IHarness(Protocol):
    """Starts one harness's sessions, and reads them."""

    @property
    def name(self) -> str: ...

    def command(self, choice: SessionChoice, prompt: str, *, isolated: bool = True) -> list[str]:
        """The command line of a headless session. Without `isolated`, the lab's own instructions reach it."""
        ...

    def environment(self) -> dict[str, str]:
        """What this harness's sessions need set."""
        ...

    def owns(self, transcript: str) -> bool:
        """Whether this harness wrote a transcript."""
        ...

    def export(self, transcript: str) -> str | None:
        """The harness's own copy of the session, where the transcript leaves some of it out."""
        ...

    def summarize(self, transcript: str) -> SessionSummary | None:
        """`None` when the session never closed."""
        ...

    def tool_calls(self, session: SavedSession) -> list[ToolCall]: ...

    def lead_spawns(self, session: SavedSession) -> list[str]:
        """The subagents the session itself spawned, by agent name: `generic` when unnamed. Those its subagents spawned
        are left out."""
        ...

    def latch(self, transcript: str) -> str | None:
        """The latch the server gave the session: empty when it gave none, `None` when that is not known."""
        ...

    def markdown(self, session: SavedSession) -> str: ...


class Harnesses:
    """The harnesses the driver knows."""

    def __init__(self, *harnesses: IHarness) -> None:
        self._harnesses = harnesses

    def named(self, name: str) -> IHarness:
        for harness in self._harnesses:
            if harness.name == name:
                return harness
        known = ", ".join(h.name for h in self._harnesses)
        raise LabError(f"unknown harness {name!r}; the driver knows {known}")

    def that_wrote(self, transcript: str) -> IHarness:
        for harness in self._harnesses:
            if harness.owns(transcript):
                return harness
        raise LabError("no harness the driver knows wrote this transcript")
