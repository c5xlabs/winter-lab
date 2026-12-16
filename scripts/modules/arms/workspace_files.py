"""The seam to a winter workspace's own files."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

CONFIG = ".winter/config.toml"
LOCK = ".winter/config.lock"


@dataclass(frozen=True)
class LocalBand:
    """The ports and names winter gave a workspace."""

    base_port: int | None
    service_prefix: str | None


class IWorkspaceFiles(Protocol):
    """Reads and edits one workspace on disk."""

    def exists(self, root: Path) -> bool: ...

    def read_config(self, root: Path) -> dict[str, Any]: ...

    def read_lock(self, root: Path) -> dict[str, Any]:
        """Empty for a workspace with no extensions, which gets no lock."""
        ...

    def frozen_files(self, root: Path) -> list[str]:
        """Which of the files a freeze writes are there."""
        ...

    def replace_in_frozen(self, root: Path, changes: Sequence[tuple[str, str]]) -> None: ...

    def local_band(self, root: Path) -> LocalBand: ...

    def agent_names(self, root: Path) -> list[str]:
        """Every agent the workspace and its extensions install, by the name each gives itself."""
        ...

    def bind_agents(self, root: Path, block: str) -> None:
        """Add a block of model overrides to the workspace's local config, once."""
        ...

    def repos(self, root: Path) -> tuple[list[Path], list[Path]]:
        """The workspace's project checkouts, and its extensions'."""
        ...
