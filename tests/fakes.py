"""Stand-ins for the driver's seams, shared by the tests."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from core.git import IReadGit
from core.process_runner import ProcessResult
from core.winter import Fingerprint
from modules.experiment.model import SessionChoice
from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import SavedSession, SavedTrial
from modules.sessions.harness import SessionSummary, ToolCall


def record(**given: Any) -> TrialRecord:
    """A trial that went well, but for what is given."""
    usual: dict[str, Any] = {
        "experiment": "exp",
        "arm": "a",
        "agent": None,
        "effort": None,
        "replicate": 1,
        "end_state": {"verdict": "pass"},
        "result": "Done.",
        "is_error": False,
        "cost_usd": 0.5,
        "unpriced_models": [],
        "num_turns": 4,
        "segments": 1,
        "permission_denials": 0,
        "duration_s": 9.0,
        "usage": None,
        "transcript": "1.transcript.jsonl",
        "model_usage": None,
        "subagents": 0,
        "models": [],
        "fingerprint_before": "f",
        "fingerprint_after": "f",
        "strays": [],
        "tampered": False,
        "leaks": [],
        "reached": [],
        "graded": None,
        "atis_latch": "",
    }
    return TrialRecord(**usual | given)


def call(tool: str, result: str = "", index: int = 0, **given: Any) -> ToolCall:
    return ToolCall(index, tool, given, result)


def calls(*made: ToolCall) -> list[ToolCall]:
    """Tool calls numbered in the order given."""
    return [ToolCall(i, c.tool, c.input, c.result, c.by_subagent) for i, c in enumerate(made)]


class FakeTrials:
    """Trials kept in memory, by the record's path."""

    def __init__(self) -> None:
        self.records: dict[Path, TrialRecord] = {}
        self.sessions: dict[Path, SavedSession] = {}

    def find(self, files: TrialFiles) -> TrialRecord | None:
        return self.records.get(files.record)

    def in_folder(self, folder: Path) -> list[SavedTrial]:
        return [SavedTrial(TrialFiles.beside(p), r) for p, r in self.records.items() if p.parent == folder]

    def under(self, results: Path) -> list[SavedTrial]:
        return [SavedTrial(TrialFiles.beside(p), r) for p, r in self.records.items()]

    def session(self, files: TrialFiles) -> SavedSession | None:
        return self.sessions.get(files.record)

    def save(self, files: TrialFiles, record: TrialRecord) -> None:
        self.records[files.record] = record

    def save_session(self, files: TrialFiles, session: SavedSession, prompt: str) -> None:
        self.sessions[files.record] = session


class FakeGit(IReadGit):
    """A repo whose untracked files change between one look and the next."""

    def __init__(self, *untracked: set[str]) -> None:
        self._untracked = list(untracked)

    def untracked(self, repo: Path) -> set[str]:
        return self._untracked.pop(0) if self._untracked else set()


class FakeWinter:
    """Workspaces whose fingerprints are given in the order they are asked for."""

    def __init__(self, *digests: str) -> None:
        self._digests = list(digests)

    def fingerprint(self, root: Path) -> Fingerprint:
        return Fingerprint(self._digests.pop(0), None, None)


class FakeHarness:
    """A harness whose transcript is a JSON object: its `reply`, or nothing for a session that never closed."""

    name = "claude"

    def command(self, choice: SessionChoice, prompt: str, *, isolated: bool = True) -> list[str]:
        return ["fake", choice.model, prompt]

    def environment(self) -> dict[str, str]:
        return {"FROM_HARNESS": "1"}

    def owns(self, transcript: str) -> bool:
        return True

    def export(self, transcript: str) -> str | None:
        return None

    def summarize(self, transcript: str) -> SessionSummary | None:
        return SessionSummary(json.loads(transcript)["reply"], False, cost_usd=1.0) if transcript else None

    def tool_calls(self, session: SavedSession) -> list[ToolCall]:
        return []

    def lead_spawns(self, session: SavedSession) -> list[str]:
        return []

    def latch(self, transcript: str) -> str | None:
        return None

    def markdown(self, session: SavedSession) -> str:
        return session.transcript


class FakeRunner:
    """Gives every command one answer, and keeps what it was asked to run."""

    def __init__(self, stdout: str = "", exit_code: int = 0) -> None:
        self._stdout = stdout
        self._exit_code = exit_code
        self.ran: list[tuple[list[str], Path | None, dict[str, str]]] = []

    def run(
        self,
        argv: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        self.ran.append((list(argv), cwd, dict(env or {})))
        return ProcessResult(tuple(argv), self._exit_code, self._stdout, "")
