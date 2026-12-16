"""One question followed through every arm, as a reader would retell it."""

from __future__ import annotations

import re
from collections.abc import Sequence

from core.errors import LabError
from modules.disclosure.assessment_codec import question_of, stored_assessment
from modules.disclosure.disclosure_judge import counts
from modules.disclosure.settings import ExampleChoice
from modules.experiment.trial_repository import IReadTrialRepository, SavedTrial
from modules.report.content import Data
from modules.sessions.harness import Harnesses, ToolCall


class ExampleTeller:
    """Tells what one agent's first try in each arm did, so nobody picks a flattering one."""

    def __init__(
        self, choice: ExampleChoice, bench_repo: str, trials: IReadTrialRepository, harnesses: Harnesses
    ) -> None:
        self._choice = choice
        self._bench_repo = bench_repo
        self._trials = trials
        self._harnesses = harnesses

    def tell(self, data: Data, trials: Sequence[SavedTrial]) -> Data | None:
        """The chosen question and agent, or the first question that needs its doc and the first agent."""
        questions = {q["id"]: q for q in data["questions"]}
        needs = [qid for qid, q in questions.items() if q["class"] == "doc-only"] or list(questions)
        if not needs:
            return None
        qid = self._choice.question or needs[0]
        if qid not in questions:
            raise LabError(f"[report].example names {qid!r}, which no trial asked")
        agent = self._choice.agent or (data["agents"][0]["name"] if data["agents"] else None)
        tries = [t for t in trials if question_of(t.record) == qid and t.record.agent == agent and counts(t.record)]
        arms = []
        for arm in data["arms"]:
            if mine := [t for t in tries if t.record.arm == arm["name"]]:
                arms.append(self._try(min(mine, key=lambda t: t.record.replicate), questions[qid]["docs"]))
        return {"question": qid, "agent": agent, "arms": arms}

    def _try(self, trial: SavedTrial, docs: Sequence[str]) -> Data:
        record, judged = trial.record, stored_assessment(trial.record)
        if (session := self._trials.session(trial.files)) is None:
            raise LabError(f"{trial.files.transcript} is gone, so the report's example cannot be told from it")
        calls = self._harnesses.that_wrote(session.transcript).tool_calls(session)
        return {
            "arm": record.arm,
            "replicate": record.replicate,
            "steps": self._steps(calls, docs, is_deleted=judged["target"] is None),
            "target": judged["target"],
            "outcome": judged["outcome"],
            "turns": record.num_turns,
            "cost": record.cost_usd,
            "seconds": record.duration_s,
            "reply": record.result,
        }

    def _steps(self, calls: Sequence[ToolCall], docs: Sequence[str], *, is_deleted: bool) -> list[list[str]]:
        kept: list[list[str]] = []
        for verb, what in (said for call in calls for said in said_steps(call)):
            if verb == "opened":
                what = re.sub(rf"^.*?/{re.escape(self._bench_repo)}/|^\./", "", what)
                verb = "tried to open the deleted" if is_deleted and what in docs else verb
            if [verb, what] not in kept:
                kept.append([verb, what])
        return kept


def said_steps(call: ToolCall) -> list[tuple[str, str]]:
    """What one tool call did, as a reader says it: the files it opened, the words it searched for, or the command."""
    name, args = call.tool, call.input
    if name == "Read":
        return [("opened", args.get("file_path", ""))]
    if name in ("Grep", "Glob"):
        return [("searched for", args.get("pattern", ""))]
    if name != "Bash":
        return [("used", name)]
    said = []
    for part in re.split(r"\s*(?:&&|\|\||;|\n)\s*", args.get("command", "")):
        words = part.split("|")[0].strip()
        verb = words.split(" ")[0]
        if verb in ("cat", "sed", "head", "tail", "less"):
            files = [w for w in words.split()[1:] if "/" in w or re.search(r"\.\w+$", w)]
            said += [("opened", f) for f in files if not f.startswith(("2>", "/dev/"))]
        elif verb in ("grep", "rg", "egrep", "ugrep"):
            quoted = re.search(r"""(["'])(.+?)\1""", part)
            said.append(("searched for", quoted[2] if quoted else words))
        elif verb in ("find", "ls", "tree"):
            said.append(("listed files", ""))
        elif verb and verb not in ("cd", "echo", "true", "pwd"):
            said.append(("ran", words[:80]))
    return said
