"""The lab workspace's own configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from config.toml_file import read_toml
from core.errors import LabError


@dataclass(frozen=True)
class LabConfig:
    """Where the lab is, and what it declares about the workspaces under study."""

    root: Path

    @classmethod
    def find(cls, start: Path) -> LabConfig:
        """The lab `start` is in."""
        for path in (start, *start.parents):
            if (path / ".winter" / "config.toml").exists() and (path / "experiments").is_dir():
                return cls(path)
        raise LabError("not inside a lab workspace (no .winter/config.toml beside experiments/)")

    @property
    def context_files(self) -> tuple[Path, ...]:
        """The lab's own instructions, which sit above every arm."""
        return self.root / "CLAUDE.md", self.root / "AGENTS.md"

    def envs_for(self, workspace: str) -> int | None:
        """How many trial envs the lab gives each arm of a workspace; `None` for no limit."""
        for name in ("config.toml", "config.local.toml"):
            path = self.root / ".winter" / name
            repos = read_toml(path).get("project_repository", []) if path.exists() else []
            for repo in repos:
                if repo.get("name") == workspace:
                    if not repo.get("nested"):
                        raise LabError(f"the lab declares {workspace} without `nested = true`")
                    return repo.get("envs")
        raise LabError(f"the lab declares no [[project_repository]] named {workspace}; add it with `nested = true`")
