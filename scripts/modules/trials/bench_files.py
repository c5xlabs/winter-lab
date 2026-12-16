"""The seam to the files around a trial."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol


class IBenchFiles(Protocol):
    """Reads and arranges a trial env's files."""

    def is_dir(self, path: Path) -> bool: ...

    def read(self, path: Path) -> str | None: ...

    def present(self, root: Path, paths: Sequence[str]) -> list[str]:
        """Which of the paths are there."""
        ...

    def set_link_aside(self, repo: Path, aside: Path) -> None:
        """Take away the file that ties a worktree to its repo, keeping it at `aside`."""
        ...

    def put_link_back(self, repo: Path, aside: Path) -> None:
        """Undo `set_link_aside`, dropping the history made since. Nothing to do when nothing is aside."""
        ...

    def scratch(self) -> Path:
        """A new scratch directory of a trial's own."""
        ...

    def lay_over(self, source: Path, dest: Path) -> None:
        """Copy a tree of files over another."""
        ...
