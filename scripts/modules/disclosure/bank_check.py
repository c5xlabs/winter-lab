"""Checks a question bank before anyone pays for a trial."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from core.errors import LabError
from modules.arms.served_repo_service import ServedRepoService
from modules.disclosure.arm_docs import ArmDocs
from modules.disclosure.bank import Bank, Question, normalized
from modules.disclosure.grading import AnswerGrader
from modules.disclosure.settings import DisclosureSettings


@dataclass(frozen=True)
class BankReport:
    """What is wrong, by question, for those with anything wrong."""

    questions: int
    findings: dict[str, list[str]]


class BankCheck:
    """Checks every question against every arm that has its docs, by reading git: its target resolves to one path, its
    evidence is on one line there and in no other file, and its prompt gives nothing away. It can also check that the
    grader agrees with each question's example answers."""

    def __init__(
        self, settings: DisclosureSettings, bank: Bank, docs: ArmDocs, served: ServedRepoService, grader: AnswerGrader
    ) -> None:
        self._settings = settings
        self._bank = bank
        self._docs = docs
        self._served = served
        self._grader = grader

    def check(self, *, with_grader: bool) -> BankReport:
        repo = self._settings.bench_repo
        if not all(self._served.variant(arm, repo) for arm in self._settings.arms):
            raise LabError(f"serve the bench repo {repo} as a [[repo]] so its commits are in the lab's cache")
        self._served.rebuild()
        found = [
            (question.id, f"[{arm}] {finding}")
            for arm, spec in self._settings.arms.items()
            if not spec.is_dark
            for question in self._bank.questions
            for finding in self._against(arm, question)
        ]
        found += self._grader_findings() if with_grader else []
        findings: dict[str, list[str]] = {}
        for qid, finding in dict.fromkeys(found):
            findings.setdefault(qid, []).append(finding)
        return BankReport(len(self._bank.questions), findings)

    def _against(self, arm: str, question: Question) -> list[str]:
        target = question.resolve_target(lambda path: self._docs.committed(arm, path))
        if target is None:
            return [f"no single one of {list(question.targets)} carries the evidence"]
        out = []
        lines = [normalized(line) for line in (self._docs.committed(arm, target) or "").splitlines()]
        # A grep shows one line, so one wording has to be whole on one; and no wording may be in any other file.
        if not any(normalized(phrase) in line for phrase in question.evidence for line in lines):
            out.append(f"no evidence phrase is on one line of {target}")
        for phrase in question.evidence:
            if others := sorted(set(self._docs.files_containing(arm, phrase)) - {target}):
                out.append(f"evidence {phrase!r} also appears in {', '.join(others[:5])}")
        return out + question.prompt_findings()

    def _grader_findings(self) -> list[tuple[str, str]]:
        cases = [
            (question, should_pass, example)
            for question in self._bank.questions
            for should_pass, examples in ((True, question.accept), (False, question.reject))
            for example in examples
        ]
        with ThreadPoolExecutor(max_workers=8) as pool:
            grades = list(pool.map(lambda case: self._grader.grade(case[0], case[2]), cases))
        return [
            (question.id, f"grader called {example[:60]!r} {grade.verdict}")
            for (question, should_pass, example), grade in zip(cases, grades, strict=True)
            if grade.is_correct != should_pass
        ]
