"""Wires the disclosure type."""

from __future__ import annotations

from functools import cached_property

from composition.container import ExperimentContainer
from composition.wiring import ITypeWiring
from config.disclosure_config import asked_questions, bank_file, disclosure_settings, example_choice
from modules.disclosure.arm_docs import ArmDocs
from modules.disclosure.bank import Bank
from modules.disclosure.bank_check import BankCheck
from modules.disclosure.disclosure_judge import DisclosureJudge
from modules.disclosure.disclosure_type import DisclosureType
from modules.disclosure.example import ExampleTeller
from modules.disclosure.grading import AnswerGrader
from modules.disclosure.internal.claude_voter import ClaudeVoter
from modules.disclosure.internal.yaml_bank_repository import YamlBankRepository
from modules.disclosure.question_assessor import QuestionAssessor
from modules.disclosure.report_content import DisclosureContent
from modules.disclosure.settings import READ_ONLY_DENY, DisclosureSettings
from modules.experiment.experiment_type import BenchTraits


class DisclosureWiring:
    """Builds a disclosure check's services around its question bank."""

    def __init__(self, container: ExperimentContainer) -> None:
        self._c = container

    @cached_property
    def traits(self) -> BenchTraits:
        return BenchTraits(
            squash_by_default=True,  # an earlier version of a doc is an answer the arm never gave
            removed_files={name: self._bank.removed_from(arm) for name, arm in self._settings.arms.items()},
            denied_tools=READ_ONLY_DENY,
        )

    @cached_property
    def assessor(self) -> QuestionAssessor:
        return QuestionAssessor(self._bank, self._grader, self._c.bench_files)

    @cached_property
    def experiment_type(self) -> DisclosureType:
        c = self._c
        judge = DisclosureJudge(
            c.experiment,
            self._settings,
            self._bank,
            c.results,
            self._docs,
            self._grader,
            c.shared.trials,
            c.harnesses,
        )
        return DisclosureType(
            c.experiment,
            self._settings,
            self._bank,
            c.results,
            c.arms,
            c.trial_envs,
            c.trial_runner,
            judge,
            c.shared.trials,
            c.shared.progress,
        )

    @cached_property
    def report_content(self) -> DisclosureContent:
        c, choice = self._c, example_choice(self._c.config)
        example = ExampleTeller(choice, self._settings.bench_repo, c.shared.trials, c.harnesses)
        return DisclosureContent(c.experiment, self._settings, self._bank, self._docs, c.shared.trials, example)

    @cached_property
    def bank_check(self) -> BankCheck:
        return BankCheck(self._settings, self._bank, self._docs, self._c.served_repos, self._grader)

    @cached_property
    def _settings(self) -> DisclosureSettings:
        return disclosure_settings(self._c.config)

    @cached_property
    def _bank(self) -> Bank:
        bank, asked = YamlBankRepository().load(bank_file(self._c.config)), asked_questions(self._c.config)
        return bank.only(asked) if asked else bank

    @cached_property
    def _docs(self) -> ArmDocs:
        return ArmDocs(self._settings, self._bank, self._c.arm_layout, self._c.served_repos, self._c.shared.git)

    @cached_property
    def _grader(self) -> AnswerGrader:
        # A grader reads an answer and acts on nothing, so it never gets the account's connectors.
        return AnswerGrader(self._settings.grader, ClaudeVoter(self._c.shared.launcher(), self._settings.grader.model))


def _conforms_type_wiring(x: DisclosureWiring) -> ITypeWiring:
    return x
