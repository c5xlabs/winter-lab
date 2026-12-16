"""What a question trial comes to: what it saw, whether it was right, and the two together. Pure."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from modules.disclosure.evidence import Evidence
from modules.disclosure.grading import Answer

FOUND, WORKED_OUT, SAW_BUT_WRONG, MISSED = OUTCOMES = ("found", "worked-out", "saw-but-wrong", "missed")

# How an answer was reached, in the ways a reader asks about.
ROUTES: Mapping[str, tuple[str, ...]] = {
    "read": ("read-tool", "bash-file"),
    "grep": ("bash-grep", "search-tool"),
    "in context": ("root-context", "nested-context"),
    "other tool": ("bash-other", "other-tool"),
}
ELSEWHERE = "elsewhere"


@dataclass(frozen=True)
class ArmView:
    """What an arm gives a question's trials before they look: the path its target has there, if any, and what the root
    file every session loads gives away."""

    target: str | None
    root_names_target: bool = False
    root_has_evidence: bool = False


@dataclass(frozen=True)
class QuestionAssessment:
    """A trial judged on two axes that are never merged: whether its answer is right, and whether the passage reached
    it. `repo_dirty` is whether the trial changed the repo it was only to read."""

    evidence: Evidence
    answer: Answer
    view: ArmView
    repo_dirty: bool = False

    @property
    def outcome(self) -> str | None:
        """`found`: right, and the passage reached it. `worked-out`: right without it, from the code or other docs.
        `saw-but-wrong`: the passage reached it, and the answer is still not right. `missed`: neither."""
        if self.answer.verdict is None:
            return None
        if self.answer.is_correct:
            return FOUND if self.evidence.exposed else WORKED_OUT
        return SAW_BUT_WRONG if self.evidence.exposed else MISSED

    @property
    def route(self) -> str:
        if not self.evidence.exposed:
            return ELSEWHERE
        return next((route for route, methods in ROUTES.items() if self.evidence.method in methods), "other tool")

    @property
    def met_target(self) -> bool:
        return self.evidence.exposed or self.evidence.opened_target

    @property
    def discovery_label(self) -> str:
        """Where the path came from, an index told apart from other docs."""
        found = self.evidence.discovery
        return "index" if found.source == "doc" and found.is_index else found.source


@dataclass(frozen=True)
class JudgedTrial:
    """A valid question trial, as results are counted."""

    agent: str | None
    replicate: int
    turns: int | None
    cost_usd: float | None
    assessment: QuestionAssessment

    @property
    def is_correct(self) -> bool:
        return self.assessment.answer.is_correct

    @property
    def is_found(self) -> bool:
        return self.assessment.outcome == FOUND


# Every valid trial, by arm and then question.
Judged = Mapping[str, Mapping[str, list[JudgedTrial]]]


def is_derivable(dark: list[JudgedTrial]) -> bool:
    """Whether a question can be answered without its doc: agents without any target doc mostly got it right."""
    return 2 * sum(t.is_correct for t in dark) > len(dark)
