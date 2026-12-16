"""What each harness needs to be told about an experiment's sessions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ClaudeSettings:
    """How Claude Code sessions run. The defaults are the posture a fleet's own workers run under, so a bench measures
    the node as it really runs; the tamper check, not a permission prompt, is what guards the arm."""

    permission_mode: str = "bypassPermissions"
    # User-level settings carry plugins and hooks that would prime every arm alike but belong to none.
    setting_sources: str = "project,local"
    # Claude Code puts a budget in the model's context, and a session that sees one declines to delegate.
    budget_usd: float | None = None
    denied_tools: tuple[str, ...] = ()
    allowed_tools: tuple[str, ...] = ()
    # Instruction files above every arm, the lab's own, kept out of its sessions.
    excluded_context: tuple[Path, ...] = ()
    prompt_cache_ttl: str | None = None


@dataclass(frozen=True)
class OpencodeSettings:
    """How OpenCode sessions run. `prices` is per model and per million tokens: OpenCode reports no cost on a
    subscription."""

    config: Mapping[str, Any] | None = None
    prices: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
