"""`IClaudeSessionStore` over Claude Code's session files."""

from __future__ import annotations

from pathlib import Path

from core.values import json_objects
from modules.sessions.claude_session_store import IClaudeSessionStore


class FileClaudeSessionStore:
    """Reads session files under Claude Code's config directory."""

    def __init__(self, config_dir: Path) -> None:
        self._projects = config_dir / "projects"

    def latch(self, session_id: str) -> str | None:
        for path in self._projects.glob(f"*/{session_id}.jsonl"):
            events = json_objects(path.read_text(errors="ignore"))
            latches = {e.get("atis", "") for e in events if e.get("type") == "atis-latch"}
            return max(latches, key=len) if latches else None
        return None


def _conforms_claude_session_store(x: FileClaudeSessionStore) -> IClaudeSessionStore:
    return x
