"""`IWorkspaceFiles` over the disk."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from modules.arms.workspace_files import CONFIG, LOCK, IWorkspaceFiles, LocalBand

LOCAL = ".winter/config.local.toml"


class DiskWorkspaceFiles:
    """Reads and edits a checked-out workspace's `.winter/` files."""

    def exists(self, root: Path) -> bool:
        return root.exists()

    def read_config(self, root: Path) -> dict[str, Any]:
        return tomllib.loads((root / CONFIG).read_text())

    def read_lock(self, root: Path) -> dict[str, Any]:
        path = root / LOCK
        return tomllib.loads(path.read_text()) if path.exists() else {}

    def frozen_files(self, root: Path) -> list[str]:
        return [f for f in (CONFIG, LOCK) if (root / f).exists()]

    def replace_in_frozen(self, root: Path, changes: Sequence[tuple[str, str]]) -> None:
        for name in self.frozen_files(root):
            text = (root / name).read_text()
            for old, new in changes:
                text = text.replace(old, new)
            (root / name).write_text(text)

    def local_band(self, root: Path) -> LocalBand:
        local = tomllib.loads((root / LOCAL).read_text())
        return LocalBand(local.get("base_port"), local.get("service_prefix"))

    def agent_names(self, root: Path) -> list[str]:
        names = set()
        for path in [*root.glob(".winter/ext/*/agents/*.md"), *root.glob("agents/*.md")]:
            front = path.read_text().split("---")[1:2]
            found = re.search(r"(?m)^name:\s*[\"']?([\w-]+)", front[0]) if front else None
            names.add(found[1] if found else path.stem)
        return sorted(names)

    def bind_agents(self, root: Path, block: str) -> None:
        local = root / LOCAL
        text = local.read_text() if local.exists() else ""
        if "[agent_model_overrides" not in text:
            local.write_text(text + block)

    def repos(self, root: Path) -> tuple[list[Path], list[Path]]:
        return _checkouts(root / "projects"), _checkouts(root / ".winter" / "ext")


def _checkouts(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if (p / ".git").exists()) if folder.is_dir() else []


def _conforms_workspace_files(x: DiskWorkspaceFiles) -> IWorkspaceFiles:
    return x
