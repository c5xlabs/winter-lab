"""What one finished trial recorded, and the rules every type shares about which trials count."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TrialRecord:
    """One trial's outcome. `extra` holds what its experiment's type adds, which only that type reads."""

    experiment: str
    arm: str
    agent: str | None
    effort: str | None
    replicate: int
    end_state: Mapping[str, Any] | None
    result: str
    is_error: bool
    cost_usd: float | None
    # Models the experiment gives no price: when any are listed, `cost_usd` covers only the rest.
    unpriced_models: list[str]
    num_turns: int | None
    segments: int | None
    permission_denials: int | None
    duration_s: float
    usage: Any
    transcript: str
    # The model that answered, not the one asked for: an alias resolves at run time, and an ID the harness does not
    # know is passed through unchecked.
    model_usage: Mapping[str, Any] | None
    subagents: int | None
    models: list[str]
    fingerprint_before: str | None
    fingerprint_after: str | None
    # The fingerprint covers tracked content only; a write outside the trial env shows up as a new untracked path, and
    # every later trial in the arm can see it.
    strays: list[str]
    tampered: bool
    leaks: list[str] | None
    reached: list[str] | None
    graded: Mapping[str, Any] | None
    # Assigned by the server per session, shifting day to day; behavior differs by it, so every comparison splits on it.
    atis_latch: str | None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_void(self) -> bool:
        """It measured nothing: its session failed, its arm changed under it, or it read past its arm."""
        return bool(self.is_error or self.tampered or self.leaks)

    @property
    def replied(self) -> bool:
        return bool((self.result or "").strip())
