"""The docs each arm has, read from its commit."""

from __future__ import annotations

from core.git import IReadGit
from modules.arms.arm_layout import ArmLayout
from modules.arms.served_repo_service import ServedRepoService
from modules.disclosure.assessment import ArmView
from modules.disclosure.bank import Bank, Question
from modules.disclosure.doc_access import names
from modules.disclosure.evidence import ROOT
from modules.disclosure.settings import DisclosureSettings


class ArmDocs:
    """Reads the bench repo an arm gets, with no arm or env needed."""

    def __init__(
        self, settings: DisclosureSettings, bank: Bank, layout: ArmLayout, served: ServedRepoService, git: IReadGit
    ) -> None:
        self._removed = {name: bank.removed_from(arm) for name, arm in settings.arms.items()}
        self._repo = layout.cache(settings.bench_repo)
        self._served = served
        self._git = git

    def read(self, arm: str, path: str) -> str | None:
        """A file as the arm's trials find it: `None` for one the arm goes without."""
        return None if path in self._removed[arm] else self.committed(arm, path)

    def committed(self, arm: str, path: str) -> str | None:
        """A file as the arm's commit has it, before the arm's removed files go."""
        return self._git.file_at(self._repo, self._served.bench_commit(arm), path)

    def files_containing(self, arm: str, phrase: str) -> list[str]:
        return self._git.files_containing(self._repo, self._served.bench_commit(arm), phrase)

    def view(self, arm: str, question: Question) -> ArmView:
        root, target = self.read(arm, ROOT) or "", question.resolve_target(lambda path: self.read(arm, path))
        return ArmView(target, target is not None and names(root, target), question.is_shown_in(root))
