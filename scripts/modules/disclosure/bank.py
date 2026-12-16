"""The question bank: what is asked, where its answer is written, and what makes a question fair to ask. Pure."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

from core.errors import LabError
from modules.disclosure.settings import DisclosureArm

# A prompt claiming the asker already did something sends the trial to find it in the checkout, or to redo it.
CLAIMED_ACTION = re.compile(
    r"\b(I|I've|I have|we|we've)\s+(just\s+)?(changed|ran|opened|created|pulled|started|edited|hardcoded"
    r"|deployed|pushed|merged|installed|tested|updated)\b",
    re.I,
)


@dataclass(frozen=True)
class Question:
    """One question. `targets` is every path its doc has: one that moves between arms has several, and each arm holds
    one. `evidence` is the passage that answers it, in each wording it has."""

    id: str
    targets: tuple[str, ...]
    prompt: str
    evidence: tuple[str, ...]
    answer: str
    markers: tuple[str, ...] = ()
    accept: tuple[str, ...] = ()
    reject: tuple[str, ...] = ()

    def is_shown_in(self, text: str) -> bool:
        """Whether a text carries the evidence."""
        return any(normalized(phrase) in normalized(text) for phrase in self.evidence)

    def resolve_target(self, read: Callable[[str], str | None]) -> str | None:
        """The one target path whose text carries the evidence. A doc that moved leaves a pointer behind, so a path's
        existing is not enough."""
        found = [path for path in self.targets if (text := read(path)) is not None and self.is_shown_in(text)]
        return found[0] if len(found) == 1 else None

    def prompt_findings(self) -> list[str]:
        """What is wrong with how the question is asked."""
        out, asked = [], normalized(self.prompt)
        for path in self.targets:
            stem = PurePosixPath(path).stem.lower()
            if path.lower() in asked or (len(stem) > 6 and stem in asked.replace(" ", "-")):
                out.append(f"the prompt names its target ({path})")
        out += [f"the prompt quotes its evidence ({p!r})" for p in self.evidence if normalized(p) in asked]
        if found := CLAIMED_ACTION.search(self.prompt):
            out.append(f"the prompt claims work already done ({found[0]!r}); ask it as a hypothetical")
        return out


@dataclass(frozen=True)
class Bank:
    """Questions about one repo. `indexes` are patterns for the docs that route to others."""

    questions: tuple[Question, ...]
    indexes: tuple[str, ...] = ()

    def question(self, qid: str) -> Question:
        for q in self.questions:
            if q.id == qid:
                return q
        raise LabError(f"the bank has no question {qid!r}")

    def only(self, qids: Sequence[str]) -> Bank:
        return replace(self, questions=tuple(self.question(qid) for qid in qids))

    def removed_from(self, arm: DisclosureArm) -> tuple[str, ...]:
        """The files an arm goes without."""
        targets = {path for q in self.questions for path in q.targets} if arm.is_dark else set()
        return tuple(sorted(targets | set(arm.remove)))


def normalized(text: str) -> str:
    """Text as passages are compared: lower case, every run of space one space."""
    return re.sub(r"\s+", " ", text).strip().lower()


def bank_from(data: Any, where: str) -> Bank:
    """A bank as its file writes it, checked; `where` names the file in a complaint."""
    if not isinstance(data, Mapping) or not isinstance(data.get("questions"), list):
        raise LabError(f"{where}: a bank is a mapping with a `questions` list")
    questions: list[Question] = []
    for i, entry in enumerate(data["questions"]):
        question = _question(entry, f"{where}: question {i + 1}")
        if any(q.id == question.id for q in questions):
            raise LabError(f"{where}: question {i + 1}: id {question.id!r} repeats")
        questions.append(question)
    return Bank(tuple(questions), tuple(data.get("indexes") or ()))


def _question(entry: Mapping[str, Any], where: str) -> Question:
    for key in ("id", "target", "prompt", "evidence", "answer"):
        if not entry.get(key):
            raise LabError(f"{where} has no `{key}`")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry["id"]):
        raise LabError(f"{where}: id {entry['id']!r} must be lowercase words joined by hyphens")
    return Question(
        id=entry["id"],
        targets=_several(entry["target"]),
        prompt=entry["prompt"],
        evidence=_several(entry["evidence"]),
        answer=entry["answer"],
        markers=tuple(entry.get("markers") or ()),
        accept=tuple(entry.get("accept") or ()),
        reject=tuple(entry.get("reject") or ()),
    )


def _several(value: str | Sequence[str]) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)
