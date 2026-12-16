"""A disclosure check's part of a report."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict

from core.errors import LabError
from core.values import mean
from modules.disclosure.arm_docs import ArmDocs
from modules.disclosure.assessment import ELSEWHERE, FOUND, OUTCOMES, ROUTES, WORKED_OUT, JudgedTrial, is_derivable
from modules.disclosure.assessment_codec import from_json, judged_trial, question_of, stored_assessment
from modules.disclosure.bank import Bank
from modules.disclosure.disclosure_judge import counts
from modules.disclosure.evidence import ROOT
from modules.disclosure.example import ExampleTeller
from modules.disclosure.margin import ComparisonRow, compare
from modules.disclosure.report_figures import (
    fig_agents,
    fig_classes,
    fig_comparison,
    fig_example,
    fig_matrix,
    fig_outcomes,
    fig_outcomes_doc_only,
    fig_pairs,
    fig_questions,
    fig_reached,
    fig_tradeoff,
    link_questions,
    mix,
)
from modules.disclosure.settings import DisclosureSettings
from modules.experiment.model import Arm, Experiment
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IReadTrialRepository, SavedTrial
from modules.report.content import Data, IReportContent, ReportLayout, SetApart, Slot

EXAMPLE = """<section id="example-section">
<h2>One question, start to finish</h2>
<p>[[What this example shows about the arms, in two sentences.]]</p>
<figure id="example">
<!-- figure:example --><!-- /figure:example -->
</figure>
</section>"""
QUESTIONS = """<section id="questions" class="appendix">
<h2>Appendix: the questions</h2>
<p>Each question as the agents were asked it, with nothing added, and the answer it was graded against.</p>
<!-- figure:questions --><!-- /figure:questions -->
</section>"""
LAYOUT = ReportLayout(
    title="Progressive-disclosure check",
    main=(
        Slot("outcomes", "Did agents find the answer?"),
        Slot("comparison", "Is the change worse?"),
        Slot("reached", "How right answers were reached"),
        Slot("tradeoff", "What each version costs"),
    ),
    appendix=(
        Slot("outcomes-doc-only", "Only the questions that need the doc"),
        Slot("agents", "Each agent on its own"),
        Slot("reached-agents", "How each agent reached its right answers"),
        Slot("discovery", "How the agent found the doc"),
        Slot("method", "How the agent saw the passage"),
        Slot("classes", "What the docs save"),
        Slot("pairs", "Questions each arm got right more or less often than the control"),
        Slot("cost", "Cost, turns, and time per trial"),
        Slot("matrix", "Every question"),
    ),
    figures={
        "outcomes": fig_outcomes,
        "outcomes-doc-only": fig_outcomes_doc_only,
        "comparison": fig_comparison,
        "reached": fig_reached,
        "reached-agents": lambda d: fig_reached(d, by_agent=True),
        "agents": fig_agents,
        "tradeoff": fig_tradeoff,
        "example": fig_example,
        "classes": fig_classes,
        "pairs": fig_pairs,
        "method": lambda d: mix(d, "method"),
        "discovery": lambda d: mix(d, "discovery"),
        "matrix": fig_matrix,
        "questions": fig_questions,
    },
    sections={"example": EXAMPLE, "questions": QUESTIONS},
)
DARK = SetApart(role="dark", label="no docs")


class DisclosureContent:
    """Reports what each arm's agents answered right and how they got there, per question, per agent, and per class of
    question, by the scorecard's own rules."""

    def __init__(
        self,
        experiment: Experiment,
        settings: DisclosureSettings,
        bank: Bank,
        docs: ArmDocs,
        trials: IReadTrialRepository,
        example: ExampleTeller,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._bank = bank
        self._docs = docs
        self._trials = trials
        self._example = example

    @property
    def layout(self) -> ReportLayout:
        return LAYOUT

    def set_apart(self, arm: Arm) -> SetApart | None:
        return DARK if self._settings.arms[arm.name].is_dark else None

    def counts(self, record: TrialRecord) -> bool:
        return counts(record)

    def order(self, record: TrialRecord) -> tuple[str, int]:
        return question_of(record), record.replicate

    def arm_data(self, arm: Arm, trials: Sequence[TrialRecord], row: Mapping[str, str]) -> Data:
        valid = [r for r in trials if counts(r)]
        judged = [self._judged(r) for r in valid]
        seen = [t.assessment for t in judged]
        return {
            "outcomes": _outcomes(judged),
            "method": dict(Counter(a.evidence.method for a in seen if a.evidence.exposed).most_common()),
            "discovery": dict(Counter(a.discovery_label for a in seen if a.met_target).most_common()),
            "headline": {"label": "right", "n": sum(t.is_correct for t in judged), "of": len(judged)},
            "split_votes": [
                question_of(r) for r, a in zip(valid, seen, strict=True) if len(set(a.answer.votes or ())) > 1
            ],
        }

    def agrees(self, arm: Data) -> bool:
        said = arm["verdict"].get("Found", "").split(" ")[0]
        return said == f"{arm['outcomes'][FOUND]}/{arm['valid']}" or (said in ("", "—") and not arm["valid"])

    def complete(self, data: Data, trials: Sequence[SavedTrial]) -> None:
        asked = len(self._bank.questions)
        control = next(a["name"] for a in data["arms"] if a["role"] == "control")
        by_question = self._by_question(trials)
        data["questions"] = [self._question(qid, by_arm, trials) for qid, by_arm in sorted(by_question.items())]
        judged = {
            arm["name"]: {q["id"]: by_question[q["id"]].get(arm["name"], []) for q in data["questions"]}
            for arm in data["arms"]
        }
        agents, rule = [a.name for a in self._experiment.agents], self._settings.comparison
        rows = compare(judged, agents, rule, asked) if rule else ()
        data |= {
            "asked": asked,
            "bench": self._settings.bench_repo,
            "comparison": rule and {**asdict(rule), "rows": [_row_data(row) for row in rows]},
            # Trials per arm, once the run is finished.
            "planned": asked * sum(cell.replicates for cell in self._experiment.cells(self._experiment.arm(control))),
            "agents": [
                {k: a.definition.get(k) for k in ("name", "model", "effort", "replicates")}
                for a in self._experiment.agents
            ],
        }
        for arm in data["arms"]:
            every = [t for trials in judged[arm["name"]].values() for t in trials]
            arm |= {
                "reached": _routes(every, all_routes=True),
                "root_chars": len(self._docs.read(arm["name"], ROOT) or ""),
                "agents": {agent: _agent_data([t for t in every if t.agent == agent]) for agent in agents},
            }
            arm["classes"] = {name: _class_data(data, arm["name"], name) for name in ("doc-only", "derivable")}
            if arm["role"] not in ("control", DARK.role):
                doc_only = [q for q in data["questions"] if q["class"] == "doc-only"]
                scopes = {"all": data["questions"], "doc-only": doc_only}
                arm["pairs"] = {scope: _pairs(qs, arm["name"], control) for scope, qs in scopes.items()}
        data["matched"] = [_matched(data, arm, control) for arm in data["arms"] if arm["name"] != control]
        data["example"] = self._example.tell(data, trials)

    def finish(self, page: str, data: Data) -> str:
        return link_questions(page, data)

    def _judged(self, record: TrialRecord) -> JudgedTrial:
        stored = stored_assessment(record)
        if "error" in stored:
            raise LabError(
                f"{question_of(record)}, {record.arm} {record.replicate} is not judged; run "
                f"`lab.py verdict {self._experiment.name}`"
            )
        return judged_trial(record, from_json(stored))

    def _by_question(self, trials: Sequence[SavedTrial]) -> dict[str, dict[str, list[JudgedTrial]]]:
        """Every valid trial, by question and then arm."""
        out: dict[str, dict[str, list[JudgedTrial]]] = defaultdict(lambda: defaultdict(list))
        for record in (t.record for t in trials):
            if counts(record):
                out[question_of(record)][record.arm].append(self._judged(record))
        return out

    def _question(self, qid: str, by_arm: Mapping[str, list[JudgedTrial]], trials: Sequence[SavedTrial]) -> Data:
        """A question as its trials were asked it, with each arm's tries; its answer and docs are the bank's."""
        source = self._bank.question(qid)
        prompts = (self._trials.prompt(t.files) for t in trials if question_of(t.record) == qid)
        asked = {prompt.strip() for prompt in prompts if prompt is not None}
        if len(asked) > 1:
            raise LabError(f"question {qid} was asked in {len(asked)} different wordings; its trials cannot be pooled")
        dark = by_arm.get(self._settings.dark_arm or "")
        names = [arm.name for arm in self._experiment.arms if arm.name in by_arm]
        return {
            "id": qid,
            "class": ("derivable" if is_derivable(dark) else "doc-only") if dark else None,
            "cells": {name: [_try_data(t) for t in sorted(by_arm[name], key=lambda t: t.replicate)] for name in names},
            "prompt": asked.pop() if asked else source.prompt,
            "answer": source.answer,
            "docs": list(source.targets),
        }


def is_right(outcome: str | None) -> bool:
    return outcome in (FOUND, WORKED_OUT)


def _try_data(trial: JudgedTrial) -> Data:
    seen = trial.assessment
    return {
        "agent": trial.agent,
        "replicate": trial.replicate,
        "outcome": seen.outcome,
        "answer": seen.answer.verdict,
        "method": seen.evidence.method,
        "discovery": seen.discovery_label,
        "cost": trial.cost_usd,
        "turns": trial.turns,
    }


def _row_data(row: ComparisonRow) -> Data:
    d = row.difference
    out: Data = {"measure": row.measure, "agent": row.agent or "all", "questions": d.questions}
    if not d.is_known:
        return out | {"diff": None, "call": d.call}
    bounds = {"low": d.interval.low, "high": d.interval.high, "wide": [d.wide.low, d.wide.high]}
    return out | {"diff": d.diff, **bounds, "call": d.call}


def _outcomes(trials: Iterable[JudgedTrial]) -> dict[str, int]:
    counted = Counter(t.assessment.outcome for t in trials)
    return {outcome: counted[outcome] for outcome in OUTCOMES}


def _routes(trials: Iterable[JudgedTrial], *, all_routes: bool = False) -> dict[str, int]:
    """How the right answers were reached."""
    counted = Counter(t.assessment.route for t in trials if t.is_correct)
    return {route: counted[route] for route in (*ROUTES, ELSEWHERE)} if all_routes else dict(counted)


def _agent_data(trials: Sequence[JudgedTrial]) -> Data:
    right = sum(t.is_correct for t in trials)
    return {
        "trials": len(trials),
        "correct": right,
        "found": sum(t.is_found for t in trials),
        "reached": _routes(trials),
        "outcomes": _outcomes(trials),
        "turns": mean(t.turns for t in trials),
        "cost": mean(t.cost_usd for t in trials),
        "cost_per_correct": sum(t.cost_usd or 0 for t in trials) / right if right else None,
    }


def _class_data(data: Data, arm: str, name: str) -> Data:
    """An arm's results over one class of question."""
    tries = [c for q in data["questions"] if q["class"] == name for c in q["cells"].get(arm, [])]
    right = sum(c["answer"] == "correct" for c in tries)
    return {
        "trials": len(tries),
        "correct": right,
        "outcomes": {o: sum(c["outcome"] == o for c in tries) for o in OUTCOMES},
        "turns": mean(c["turns"] for c in tries),
        "cost_per_correct": sum(c["cost"] or 0 for c in tries) / right if right else None,
    }


def _pairs(questions: Iterable[Data], arm: str, control: str) -> Data:
    """The questions an arm got right more often than the control, and less often."""
    won, lost, same = [], [], 0
    for q in questions:
        mine, theirs = (mean(is_right(c["outcome"]) for c in q["cells"].get(name, [])) for name in (arm, control))
        if mine is None or theirs is None:
            continue
        if mine == theirs:
            same += 1
        else:
            (won if mine > theirs else lost).append(q["id"])
    return {"won": won, "lost": lost, "same": same}


def _matched(data: Data, arm: Data, control: str) -> Data:
    """An arm beside the control on only the tries both have: same question, agent, and replicate. Until a run is
    finished, this is the fair comparison, since what is missing differs from arm to arm."""
    pairs = []
    for q in data["questions"]:
        mine, theirs = (
            {(c["agent"], c["replicate"]): is_right(c["outcome"]) for c in q["cells"].get(name, [])}
            for name in (arm["name"], control)
        )
        pairs += [(mine[k], theirs[k], q["id"]) for k in mine.keys() & theirs.keys()]
    return {
        "arm": arm["name"],
        "label": arm["label"],
        "pairs": len(pairs),
        "questions": len({qid for _, _, qid in pairs}),
        "right": sum(a for a, _, _ in pairs),
        "control": sum(c for _, c, _ in pairs),
        "only_control": sum(c and not a for a, c, _ in pairs),
        "only_arm": sum(a and not c for a, c, _ in pairs),
    }


def _conforms_report_content(x: DisclosureContent) -> IReportContent:
    return x
