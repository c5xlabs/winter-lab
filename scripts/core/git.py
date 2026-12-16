"""The seam to git, in the driver's terms: which commit, which tree, whose history."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from core.errors import LabError


@dataclass(frozen=True)
class Identity:
    """Who a commit says made it, and when; without `when`, now."""

    name: str
    email: str
    when: str | None = None

    @classmethod
    def parse(cls, text: str, when: str | None = None) -> Identity:
        """`Name <email>`, as an experiment writes it."""
        if not (found := re.fullmatch(r"(.+?)\s*<(.+)>", text)):
            raise LabError(f"{text!r} is not an author; write `Name <email>`")
        return cls(found[1], found[2], when)


@dataclass(frozen=True)
class FileEdit:
    """A change to one file's text."""

    path: str
    rewrite: Callable[[str], str]


class IReadGit(Protocol):
    """Reads a repo, checked out or bare."""

    def resolve(self, repo: Path, revision: str) -> str:
        """The commit a revision names."""
        ...

    def has_commit(self, repo: Path, revision: str) -> bool: ...

    def tree(self, repo: Path) -> str:
        """The tree of the commit checked out."""
        ...

    def file_at(self, repo: Path, commit: str, path: str) -> str | None: ...

    def files_containing(self, repo: Path, commit: str, phrase: str) -> list[str]:
        """The files a phrase is in, whatever its case."""
        ...

    def mainline_at(self, repo: Path, instant: str) -> str | None:
        """The commit the mainline stood at: first parents only, so a branch merged later, whose commits carry earlier
        dates, does not count."""
        ...

    def commit_date(self, repo: Path, commit: str) -> str: ...

    def count_since(self, repo: Path, instant: str) -> int:
        """How many reachable commits are dated after an instant."""
        ...

    def count_after(self, repo: Path, base: str) -> int:
        """How many commits the checkout has on top of `base`."""
        ...

    def untracked(self, repo: Path) -> set[str]:
        """Untracked paths, a new directory as one entry."""
        ...

    def is_changed(self, repo: Path) -> bool: ...


class IWriteGit(IReadGit, Protocol):
    """Changes a repo."""

    def fetch(self, repo: Path) -> None: ...

    def mirror(self, url: str, dest: Path) -> None:
        """A bare copy of a remote."""
        ...

    def refresh_mirror(self, repo: Path) -> None: ...

    def build_tree(self, repo: Path, base: str, patches: Sequence[Path], edits: Sequence[FileEdit] = ()) -> str:
        """The tree of `base` with each patch, then each edit, applied. Nothing is checked out."""
        ...

    def commit_tree(self, repo: Path, tree: str, message: str, who: Identity, parent: str | None = None) -> str: ...

    def set_branch(self, repo: Path, name: str, commit: str) -> None: ...

    def delete_branch(self, repo: Path, name: str) -> None: ...

    def serve(self, bare: Path, branch: str, commit: str, objects_of: Path) -> None:
        """Make `bare` a repo whose one branch is at `commit`, borrowing its objects from another repo on disk."""
        ...

    def stage(self, repo: Path, paths: Sequence[str] | None = None) -> None:
        """Stage the given paths, or everything."""
        ...

    def unstage(self, repo: Path) -> None: ...

    def staged_diff(self, repo: Path, base: str | None = None, paths: Sequence[str] = ()) -> str: ...

    def check_out(self, repo: Path, commit: str) -> None:
        """Detach at `commit`, dropping any change to a tracked file."""
        ...

    def apply_staged(self, repo: Path, patch: Path) -> None: ...

    def remove(self, repo: Path, paths: Sequence[str]) -> None: ...

    def commit(self, repo: Path, message: str, who: Identity) -> None: ...

    def start_over(self, repo: Path, branch: str, message: str, who: Identity) -> None:
        """A new repo in the same directory, its one commit the files there now."""
        ...

    def discard_changes(self, repo: Path) -> None:
        """Put the checkout back at its commit, untracked files gone."""
        ...

    def forget_after(self, repo: Path, cut: str, origin: Path) -> None:
        """Leave `repo` holding only `cut` and its ancestors, and `origin` a bare repo carrying the same, so neither
        `git log --all` nor a fetch reaches anything later."""
        ...
