"""Cuts an arm's repos off at an instant, for a bench that replays real past work."""

from __future__ import annotations

from core.errors import LabError
from core.git import IWriteGit
from core.progress import IProgress
from modules.arms.arm_layout import ArmLayout
from modules.arms.served_repo_service import ServedRepoService
from modules.arms.settings import ArmSettings
from modules.arms.workspace_files import IWorkspaceFiles


class SealService:
    """Leaves every repo in an arm with nothing later than the replayed work began, since a trial could otherwise read
    the real fix one `git log --all` away. The bench repo is cut at its bench commit, a repo the lab serves at its
    variant, any other project repo at its mainline as of then, and every extension at its pin."""

    def __init__(
        self,
        settings: ArmSettings,
        layout: ArmLayout,
        git: IWriteGit,
        files: IWorkspaceFiles,
        served: ServedRepoService,
        progress: IProgress,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._git = git
        self._files = files
        self._served = served
        self._progress = progress

    def seal(self, arm: str, as_of: str) -> None:
        root = self._layout.root(arm)
        projects, extensions = self._files.repos(root)
        for repo in [*projects, *extensions]:
            if repo in extensions or (repo.name != self._settings.bench_repo and self._served.variant(arm, repo.name)):
                cut = "HEAD"
            elif repo.name == self._settings.bench_repo:
                cut = self._served.bench_commit(arm)
            elif (cut := self._git.mainline_at(repo, as_of)) is None:
                raise LabError(f"{repo.name} has no commit before {as_of}, so it cannot be sealed there")
            commit = self._git.resolve(repo, cut)
            self._git.forget_after(repo, commit, self._layout.sealed(arm) / f"{repo.parent.name}-{repo.name}.git")
            later = self._git.count_since(repo, as_of)
            note = f" — {later} commits dated after as_of remain reachable" if later else ""
            self._progress.say(f"  sealed {repo.relative_to(root)} at {commit[:10]}{note}")
