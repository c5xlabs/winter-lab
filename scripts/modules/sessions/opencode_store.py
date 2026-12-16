"""The seam to the store OpenCode keeps its sessions in."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SessionTokens:
    """One session's tokens, by kind: input, output, reasoning, cache_read, cache_write."""

    model: str
    tokens: Mapping[str, int]


class IOpencodeStore(Protocol):
    """Reads a session and every one it spawned."""

    def tokens(self, session_id: str) -> list[SessionTokens]: ...

    def export(self, session_id: str) -> str:
        """The whole session tree as JSON lines, row for row. OpenCode prunes its store, so a trial keeps this copy."""
        ...
