"""Keeps the lab's checkout of the workspace under study there and current."""

from __future__ import annotations

from pathlib import Path

from core.git import IWriteGit
from core.winter import IWinter
from modules.arms.arm_layout import ArmLayout
from modules.arms.workspace_files import IWorkspaceFiles


class SourceService:
    """Brings the source checkout up to date with its remote, cloning it on first need."""

    def __init__(self, layout: ArmLayout, git: IWriteGit, winter: IWinter, files: IWorkspaceFiles) -> None:
        self._layout = layout
        self._git = git
        self._winter = winter
        self._files = files

    def refresh(self) -> Path:
        source = self._layout.source
        if not self._files.exists(source):
            self._winter.init(self._layout.lab)
        self._git.fetch(source)
        return source
