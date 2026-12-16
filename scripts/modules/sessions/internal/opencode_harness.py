"""`IHarness` for OpenCode."""

from __future__ import annotations

import json

from modules.experiment.model import SessionChoice
from modules.experiment.trial_repository import SavedSession
from modules.sessions import opencode_transcript
from modules.sessions.harness import IHarness, SessionSummary, ToolCall
from modules.sessions.opencode_store import IOpencodeStore
from modules.sessions.settings import OpencodeSettings


class OpencodeHarness:
    """Runs and reads headless OpenCode sessions."""

    name = "opencode"

    def __init__(self, settings: OpencodeSettings, store: IOpencodeStore) -> None:
        self._settings = settings
        self._store = store

    def command(self, choice: SessionChoice, prompt: str, *, isolated: bool = True) -> list[str]:
        # A private server, so the trial's environment reaches it; effort is OpenCode's model variant.
        model = choice.model + (f"#{choice.effort}" if choice.effort else "")
        return ["opencode", "run", "--standalone", "--auto", "--format", "json", "--model", model, prompt]

    def environment(self) -> dict[str, str]:
        config = self._settings.config
        return {"OPENCODE_CONFIG_CONTENT": json.dumps(config)} if config else {}

    def owns(self, transcript: str) -> bool:
        head = transcript[:4000]
        return '"sessionID"' in head and '"subtype":"init"' not in head

    def export(self, transcript: str) -> str | None:
        top = opencode_transcript.session_id(transcript)
        return self._store.export(top) if top else None

    def summarize(self, transcript: str) -> SessionSummary | None:
        top = opencode_transcript.session_id(transcript)
        tokens = self._store.tokens(top) if top else []
        return opencode_transcript.summarize(transcript, tokens, self._settings.prices)

    def tool_calls(self, session: SavedSession) -> list[ToolCall]:
        return opencode_transcript.tool_calls(session.transcript, session.export)

    def lead_spawns(self, session: SavedSession) -> list[str]:
        return opencode_transcript.lead_spawns(session.export)

    def latch(self, transcript: str) -> str | None:
        return None

    def markdown(self, session: SavedSession) -> str:
        return opencode_transcript.markdown(session.export)


def _conforms_harness(x: OpencodeHarness) -> IHarness:
    return x
