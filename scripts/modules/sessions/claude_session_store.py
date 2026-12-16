"""The seam to the store Claude Code keeps its sessions in."""

from __future__ import annotations

from typing import Protocol


class IClaudeSessionStore(Protocol):
    def latch(self, session_id: str) -> str | None:
        """The latch recorded for a session: empty when the server gave none, `None` when the session is not there."""
        ...
