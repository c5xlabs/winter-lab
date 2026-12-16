"""Finds out which latch the server is giving new sessions."""

from __future__ import annotations

import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from modules.sessions.claude_session_store import IClaudeSessionStore
from modules.sessions.session_launcher import SessionLauncher


@dataclass(frozen=True)
class Latch:
    model: str
    value: str | None

    @property
    def state(self) -> str:
        return "unknown" if self.value is None else "set" if self.value else "empty"


class LatchService:
    """Starts one throwaway headless Claude session and reads the latch it was given."""

    def __init__(self, launcher: SessionLauncher, store: IClaudeSessionStore) -> None:
        self._launcher = launcher
        self._store = store

    def current(self, model: str) -> Latch:
        session = str(uuid.uuid4())
        argv = ["claude", "-p", "Say ok.", "--model", model, "--session-id", session]
        with tempfile.TemporaryDirectory() as scratch:
            self._launcher.launch(
                [*argv, "--output-format", "stream-json", "--verbose"], Path(scratch), env={}, timeout=120
            )
        return Latch(model, self._store.latch(session))
