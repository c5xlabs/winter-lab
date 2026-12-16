"""`IHarness` for Claude Code."""

from __future__ import annotations

import json

from modules.experiment.model import SessionChoice
from modules.experiment.trial_repository import SavedSession
from modules.sessions import claude_transcript
from modules.sessions.claude_session_store import IClaudeSessionStore
from modules.sessions.harness import IHarness, SessionSummary, ToolCall
from modules.sessions.settings import ClaudeSettings


class ClaudeHarness:
    """Runs and reads headless Claude Code sessions."""

    name = "claude"

    def __init__(self, settings: ClaudeSettings, store: IClaudeSessionStore) -> None:
        self._settings = settings
        self._store = store

    def command(self, choice: SessionChoice, prompt: str, *, isolated: bool = True) -> list[str]:
        s = self._settings
        # The whole session, one event a line: every tool call a trial made is kept beside its record. Sessions persist,
        # as a fleet worker's do, so usage tooling that reads the session store counts what trials spend.
        argv = ["claude", "-p", prompt, "--model", choice.model, "--output-format", "stream-json", "--verbose"]
        argv += ["--permission-mode", s.permission_mode, "--setting-sources", s.setting_sources]
        if s.budget_usd:
            argv += ["--max-budget-usd", str(s.budget_usd)]
        if choice.effort:
            argv += ["--effort", choice.effort]
        if s.denied_tools:
            argv += ["--disallowedTools", ",".join(s.denied_tools)]
        if s.allowed_tools:
            argv += ["--allowedTools", ",".join(s.allowed_tools)]
        # Thinking arrives empty unless summaries are on; they are display-only and leave the model's turn as it was.
        settings: dict = {"showThinkingSummaries": True}
        if isolated and s.excluded_context:
            settings["claudeMdExcludes"] = [str(p) for p in s.excluded_context]
        return [*argv, "--settings", json.dumps(settings)]

    def environment(self) -> dict[str, str]:
        ttl = self._settings.prompt_cache_ttl
        return {"CLAUDE_CODE_PROMPT_CACHE_TTL": ttl} if ttl else {}

    def owns(self, transcript: str) -> bool:
        head = transcript[:4000]
        return '"subtype":"init"' in head or '"sessionID"' not in head

    def export(self, transcript: str) -> str | None:
        return None

    def summarize(self, transcript: str) -> SessionSummary | None:
        return claude_transcript.summarize(transcript)

    def tool_calls(self, session: SavedSession) -> list[ToolCall]:
        return claude_transcript.tool_calls(session.transcript)

    def lead_spawns(self, session: SavedSession) -> list[str]:
        return claude_transcript.lead_spawns(session.transcript)

    def latch(self, transcript: str) -> str | None:
        session = claude_transcript.session_id(transcript)
        return self._store.latch(session) if session else None

    def markdown(self, session: SavedSession) -> str:
        return claude_transcript.markdown(session.transcript)


def _conforms_harness(x: ClaudeHarness) -> IHarness:
    return x
