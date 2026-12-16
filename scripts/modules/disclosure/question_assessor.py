"""Judges a question trial as it ends."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from core.errors import LabError
from modules.disclosure.assessment import ArmView, QuestionAssessment
from modules.disclosure.assessment_codec import ASSESSMENT, QUESTION, to_json
from modules.disclosure.bank import Bank, Question
from modules.disclosure.doc_access import names
from modules.disclosure.evidence import ROOT, read_evidence
from modules.disclosure.grading import AnswerGrader
from modules.trials.assessment import Assessment, FinishedTrial, ITrialAssessor
from modules.trials.bench_files import IBenchFiles

logger = logging.getLogger(__name__)


class QuestionAssessor:
    """Reads a trial's evidence against the repo it had, and grades its answer."""

    def __init__(self, bank: Bank, grader: AnswerGrader, files: IBenchFiles) -> None:
        self._bank = bank
        self._grader = grader
        self._files = files

    def assess(self, trial: FinishedTrial) -> Assessment:
        if (subject := trial.task.subject) is None:
            raise LabError("a question trial was run without its question")
        judged: dict[str, Any]
        try:
            judged = to_json(self._judge(trial, self._bank.question(subject)))
        except Exception as e:  # the trial ran and was paid for: keep it, and let `verdict` judge it again
            logger.exception("judging %s failed", trial.task.files.record)
            judged = {"error": f"{type(e).__name__}: {e}"}
        return Assessment(extra={QUESTION: subject, ASSESSMENT: judged}, summary=_summary(subject, judged))

    def _judge(self, trial: FinishedTrial, question: Question) -> QuestionAssessment:
        repo = trial.env.repo
        target = question.resolve_target(lambda path: self._files.read(repo / path))
        root = self._files.read(repo / ROOT) or ""
        evidence = read_evidence(trial.calls, question, target, root, self._bank.indexes)
        view = ArmView(target, target is not None and names(root, target), evidence.method == "root-context")
        return QuestionAssessment(evidence, self._grader.grade(question, trial.reply), view, trial.repo_was_changed)


def _summary(subject: str, judged: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "question": subject,
        "outcome": judged.get("outcome"),
        "verdict": judged.get("answer", {}).get("verdict"),
        "method": judged.get("method"),
        "discovery": judged.get("discovery", {}).get("source"),
        "error": judged.get("error"),
    }


def _conforms_trial_assessor(x: QuestionAssessor) -> ITrialAssessor:
    return x
