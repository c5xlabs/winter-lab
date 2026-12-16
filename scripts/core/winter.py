"""The seam to the `winter` CLI of another workspace."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class Fingerprint:
    """winter's digest of a workspace: its tree and every extension's tracked content, uncommitted changes included, so
    two arms with one definition match and an arm edited mid-trial does not."""

    digest: str
    workspace: Any
    standalones: Any


class IWinter(Protocol):
    """Runs the workspace commands the driver needs, each from the target workspace's root."""

    def init(self, root: Path) -> None:
        """Bring the workspace up to its config."""
        ...

    def init_env(self, root: Path, env: str) -> None: ...

    def destroy_env(self, root: Path, env: str) -> None: ...

    def freeze(self, root: Path) -> None:
        """Pin every extension at the commit it is on, in `config.toml` and `config.lock`."""
        ...

    def fingerprint(self, root: Path) -> Fingerprint: ...
