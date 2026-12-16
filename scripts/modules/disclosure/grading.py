"""Deciding whether an answer is right. Pure, but for the voter it is given."""

from __future__ import annotations

import dataclasses
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from modules.disclosure.bank import Question
from modules.disclosure.settings import GraderSettings

VERDICTS = ("correct", "partial", "wrong", "none")  # from most to least favorable


@dataclass(frozen=True)
class Answer:
    """A grade. `verdict` is `None` when the grader failed. `votes` is every vote behind it, so a split shows."""

    verdict: str | None
    grader: str
    reason: str
    cost_usd: float | None = None
    votes: tuple[str | None, ...] | None = None

    @property
    def is_correct(self) -> bool:
        return self.verdict == "correct"


class IVoter(Protocol):
    """Reads one answer beside the reference and says what it is worth."""

    def vote(self, question: Question, reply: str) -> Answer: ...


class AnswerGrader:
    """Grades by the question's markers when every one matches, and otherwise by the majority of several votes."""

    def __init__(self, settings: GraderSettings, voter: IVoter) -> None:
        self._settings = settings
        self._voter = voter

    def grade(self, question: Question, reply: str) -> Answer:
        if question.markers and all(re.search(m, reply, re.I | re.S) for m in question.markers):
            return Answer("correct", "markers", "every marker matched")
        if not self._settings.uses_model:
            return Answer("wrong" if reply.strip() else "none", "markers", "a marker missed")
        return majority([self._voter.vote(question, reply) for _ in range(self._settings.votes)])


def majority(votes: Sequence[Answer]) -> Answer:
    """What most votes say, a tie going to the less favorable."""
    said = tuple(v.verdict for v in votes)
    counts = Counter(verdict for verdict in said if verdict)
    if not counts:
        return dataclasses.replace(votes[0], votes=said)
    pick = max(counts, key=lambda verdict: (counts[verdict], VERDICTS.index(verdict)))
    first = next(v for v in votes if v.verdict == pick)
    return dataclasses.replace(first, votes=said, cost_usd=sum(v.cost_usd or 0 for v in votes))


GRADER_INSTRUCTIONS = (
    "You grade one answer to one question about a software repository against a reference answer. The reference is "
    "true. Work in this order.\n"
    "1. Find the reference's central claim: the direct answer to the question, with the condition or reason it rests "
    "on. Identifiers, file names, full lists and side details in the reference are not part of it.\n"
    "2. Look through the whole answer for each part of that claim, in any words and in any place, a list item or a "
    "late sentence included. A part is missing only when the answer never says it. A part is contradicted only when "
    "the answer asserts the opposite.\n"
    "3. Nothing else counts against an answer: hedging (`probably`), citing a doc, extra conditions, caveats, advice, "
    "other true reasons, length, order, or saying what it could not check.\n"
    "Reply with only a JSON object, its keys in this order: "
    '{"claim": "<the central claim, short>", "missing": "<the part the answer never says, or empty>", '
    '"contradicted": "<the part it asserts the opposite of, or empty>", '
    '"verdict": "correct" | "partial" | "wrong" | "none"}. '
    '"correct": nothing missing and nothing contradicted. "partial": the direct answer is right, and its condition or '
    'reason is missing or contradicted. "wrong": the direct answer is missing or contradicted. "none": the answer '
    "declines or does not answer."
)


def grading_prompt(question: Question, reply: str) -> str:
    return (
        f"Question:\n{question.prompt.strip()}\n\nReference answer:\n{question.answer.strip()}\n\n"
        f"Answer to grade:\n{reply.strip() or '(empty)'}\n"
    )


def read_vote(text: str) -> Answer | None:
    """The vote in a model's reply; `None` when it gives none. Its verdict alone is taken when the JSON around it does
    not parse, as an unescaped quote leaves it."""
    found = re.search(r"\{.*\}", text, re.S)
    try:
        said = json.loads(found[0]) if found else {}
    except json.JSONDecodeError:
        said = {}
    if not said and (verdicts := re.findall(r'"verdict"\s*:\s*"(\w+)"', text)):
        unread = "" if verdicts[-1] == "correct" else "(the grader's JSON did not parse)"
        said = {"verdict": verdicts[-1], "missing": unread}
    if said.get("verdict") not in VERDICTS:
        return None
    faults = "; ".join(f"{fault}: {said[fault]}" for fault in ("missing", "contradicted") if said.get(fault))
    return Answer(said["verdict"], "llm", faults)
