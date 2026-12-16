"""Judges every trial of a disclosure check."""

from __future__ import annotations

import dataclasses
import logging
from collections import Counter

from core.errors import LabError
from modules.disclosure.arm_docs import ArmDocs
from modules.disclosure.assessment import JudgedTrial, QuestionAssessment
from modules.disclosure.assessment_codec import (
    ASSESSMENT,
    answer_from,
    judged_trial,
    rejudged_json,
    stored_assessment,
    view_from,
)
from modules.disclosure.bank import Bank, Question
from modules.disclosure.evidence import FROM_ROOT, read_evidence
from modules.disclosure.grading import Answer, AnswerGrader
from modules.disclosure.margin import compare
from modules.disclosure.scorecard import Scorecard, render
from modules.disclosure.settings import DisclosureSettings
from modules.experiment.model import Cell, Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IWriteTrialRepository, SavedTrial
from modules.sessions.harness import Harnesses

logger = logging.getLogger(__name__)


class DisclosureJudge:
    """Reads every valid trial's evidence again from its transcript, so a corrected bank applies to trials already run,
    grades the answers that have no grade, and writes the scorecard."""

    def __init__(
        self,
        experiment: Experiment,
        settings: DisclosureSettings,
        bank: Bank,
        layout: ResultsLayout,
        docs: ArmDocs,
        grader: AnswerGrader,
        trials: IWriteTrialRepository,
        harnesses: Harnesses,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._bank = bank
        self._layout = layout
        self._docs = docs
        self._grader = grader
        self._trials = trials
        self._harnesses = harnesses

    def verdict(self, *, regrade: bool) -> str:
        """The scorecard. `regrade` grades every answer again, so a changed grader applies too."""
        judged: dict[str, dict[str, list[JudgedTrial]]] = {}
        left_out: Counter[str] = Counter()
        for arm in self._experiment.arms:
            judged[arm.name] = {q.id: [] for q in self._bank.questions}
            for question in self._bank.questions:
                for cell in self._experiment.cells(arm):
                    for saved in self._trials.in_folder(self._layout.folder(cell, question.id)):
                        if counts(saved.record):
                            trial = self._rejudge(saved, cell, question, regrade)
                            judged[arm.name][question.id].append(trial)
                        else:
                            left_out[arm.name] += 1
        agents, rule = [a.name for a in self._experiment.agents], self._settings.comparison
        return render(
            Scorecard(
                experiment=self._experiment.name,
                hypothesis=self._experiment.hypothesis,
                arms=self._experiment.arms,
                agents=agents,
                questions=[q.id for q in self._bank.questions],
                judged=judged,
                dark_arm=self._settings.dark_arm,
                rule=rule,
                comparison=compare(judged, agents, rule, len(self._bank.questions)) if rule else (),
                left_out=left_out,
            )
        )

    def _rejudge(self, saved: SavedTrial, cell: Cell, question: Question, regrade: bool) -> JudgedTrial:
        if (session := self._trials.session(saved.files)) is None:
            raise LabError(f"{saved.files.transcript} is gone, so its trial cannot be judged")
        stored = stored_assessment(saved.record)
        # When judging failed as the trial ended, the arm's commit says what it could have seen.
        view = self._docs.view(cell.arm.name, question) if "error" in stored else view_from(stored)
        # The root's text is not kept. Whether it had the passage and whether it named the target are.
        root = " ".join(question.evidence) if view.root_has_evidence else ""
        calls = self._harnesses.named(cell.choice.harness).tool_calls(session)
        evidence = read_evidence(calls, question, view.target, root, self._bank.indexes)
        if view.root_names_target and evidence.discovery.source == "unknown":
            evidence = dataclasses.replace(evidence, discovery=FROM_ROOT)
        answer = None if regrade or not stored.get("answer") else answer_from(stored["answer"])
        assessment = QuestionAssessment(evidence, self._graded(answer, question, saved.record), view)
        self._trials.save_extra(saved.files, {ASSESSMENT: rejudged_json(stored, assessment)})
        return judged_trial(saved.record, assessment)

    def _graded(self, answer: Answer | None, question: Question, record: TrialRecord) -> Answer:
        if answer is not None and answer.verdict is not None:
            return answer
        logger.info("grading %s, %s r%d", question.id, record.arm, record.replicate)
        return self._grader.grade(question, record.result)


def counts(record: TrialRecord) -> bool:
    """Whether a question trial is scored. One that never answered is run again; one that answered never is, whatever it
    scored."""
    return not record.is_void and record.replied
