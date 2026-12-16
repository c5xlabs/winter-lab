"""A question trial's assessment as its record keeps it, under `question` and `pdc`. Pure."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from modules.disclosure.assessment import ArmView, JudgedTrial, QuestionAssessment
from modules.disclosure.evidence import Discovery, Evidence
from modules.disclosure.grading import Answer
from modules.experiment.trial_record import TrialRecord

QUESTION, ASSESSMENT = "question", "pdc"


def to_json(assessment: QuestionAssessment) -> dict[str, Any]:
    return {**judgment_json(assessment), **view_json(assessment.view), "repo_dirty": assessment.repo_dirty}


def rejudged_json(stored: Mapping[str, Any], assessment: QuestionAssessment) -> dict[str, Any]:
    """What a record keeps once its trial is judged again: what only the run could see stays as stored."""
    kept = view_json(assessment.view) if "error" in stored else stored
    return {**kept, **judgment_json(assessment)}


def view_json(view: ArmView) -> dict[str, Any]:
    return {
        "target": view.target,
        "root_names_target": view.root_names_target,
        "root_has_evidence": view.root_has_evidence,
    }


def judgment_json(assessment: QuestionAssessment) -> dict[str, Any]:
    """What judging a trial comes to: its evidence, its grade, and the two together."""
    seen, answer = assessment.evidence, assessment.answer
    graded: dict[str, Any] = {"verdict": answer.verdict, "grader": answer.grader, "reason": answer.reason}
    if answer.grader != "markers" and answer.verdict is not None:
        graded["cost_usd"] = answer.cost_usd
    if answer.votes is not None:
        graded["votes"] = list(answer.votes)
    return {
        "target": seen.target,
        "exposed": seen.exposed,
        "exposure_call": seen.exposure_call,
        "exposure_subagent": seen.exposure_subagent,
        "method": seen.method,
        "partial": seen.partial,
        "command": seen.command,
        "opened_target": seen.opened_target,
        "discovery": {"source": seen.discovery.source, "via": seen.discovery.via, "index": seen.discovery.is_index},
        "docs_opened": list(seen.docs_opened),
        "calls_before_exposure": seen.calls_before_exposure,
        "calls": seen.calls,
        "answer": graded,
        "outcome": assessment.outcome,
    }


def from_json(data: Mapping[str, Any]) -> QuestionAssessment:
    found = data["discovery"]
    evidence = Evidence(
        target=data["target"],
        exposed=data["exposed"],
        calls=data["calls"],
        discovery=Discovery(found["source"], found["via"], found["index"]),
        exposure_call=data["exposure_call"],
        exposure_subagent=data["exposure_subagent"],
        method=data["method"],
        partial=data["partial"],
        command=data["command"],
        opened_target=data["opened_target"],
        docs_opened=tuple(data["docs_opened"]),
        calls_before_exposure=data["calls_before_exposure"],
    )
    return QuestionAssessment(evidence, answer_from(data["answer"]), view_from(data), bool(data.get("repo_dirty")))


def answer_from(data: Mapping[str, Any]) -> Answer:
    votes = data.get("votes")
    return Answer(
        data["verdict"], data["grader"], data["reason"], data.get("cost_usd"), None if votes is None else tuple(votes)
    )


def view_from(data: Mapping[str, Any]) -> ArmView:
    return ArmView(data["target"], bool(data.get("root_names_target")), bool(data.get("root_has_evidence")))


def question_of(record: TrialRecord) -> str:
    return record.extra[QUESTION]


def stored_assessment(record: TrialRecord) -> Mapping[str, Any]:
    """As the record has it: `{"error": …}` when the assessment failed as the trial ended."""
    return record.extra.get(ASSESSMENT) or {"error": "none kept"}


def judged_trial(record: TrialRecord, assessment: QuestionAssessment) -> JudgedTrial:
    return JudgedTrial(record.agent, record.replicate, record.num_turns, record.cost_usd, assessment)
