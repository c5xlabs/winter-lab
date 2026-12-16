"""`IVoter` over a headless Claude call."""

from __future__ import annotations

import dataclasses
import logging
import tempfile
from pathlib import Path

from core.values import json_object
from modules.disclosure.bank import Question
from modules.disclosure.grading import GRADER_INSTRUCTIONS, Answer, IVoter, grading_prompt, read_vote
from modules.sessions.session_launcher import SessionLauncher

logger = logging.getLogger(__name__)
TRIES = 2  # a failed call is not a judgment


class ClaudeVoter:
    """Asks a Claude model for one vote, with no tools and nothing of the lab in its context."""

    def __init__(self, launcher: SessionLauncher, model: str) -> None:
        self._launcher = launcher
        self._model = model

    def vote(self, question: Question, reply: str) -> Answer:
        argv = ["claude", "-p", grading_prompt(question, reply), "--model", self._model, "--output-format", "json"]
        argv += ["--tools", "", "--system-prompt", GRADER_INSTRUCTIONS]
        argv += ["--setting-sources", "project", "--no-session-persistence"]
        said = ""
        for _ in range(TRIES):
            with tempfile.TemporaryDirectory(prefix="grade-") as scratch:
                done = self._launcher.launch(argv, Path(scratch), env={}, timeout=300)
            payload = json_object(done.stdout) or {}
            if vote := read_vote(payload.get("result") or ""):
                return dataclasses.replace(vote, cost_usd=payload.get("total_cost_usd"))
            said = f"{done.stdout[-300:]}{done.stderr[-300:]}"
        logger.error("no vote on %s: %s", question.id, said)
        return Answer(None, "llm", f"grader failed: {said}")


def _conforms_voter(x: ClaudeVoter) -> IVoter:
    return x
