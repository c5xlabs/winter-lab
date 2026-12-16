"""Works out what an arm's workspace holds."""

from __future__ import annotations

from core.errors import LabError
from core.git import FileEdit, IWriteGit
from modules.arms.arm_layout import ArmLayout
from modules.arms.pins import IPinsRepository
from modules.arms.served_repo_service import PLAIN, Served, ServedRepoService
from modules.arms.settings import ArmSettings
from modules.arms.toml_block import set_toml_block
from modules.arms.workspace_files import CONFIG, LOCK


class ArmTreeService:
    """Builds an arm's tree: the base, the shared pins, the arm's patch, and each served repo pointed at the variant the
    arm takes of it."""

    def __init__(
        self,
        settings: ArmSettings,
        layout: ArmLayout,
        git: IWriteGit,
        pins: IPinsRepository,
        served: ServedRepoService,
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._git = git
        self._pins = pins
        self._served = served

    def build(self, arm: str) -> str:
        """The tree's sha, in the source checkout."""
        if (pins := self._pins.pins()) is None:
            raise LabError("run `lab.py pin` first: every arm must share one set of pins")
        plan = self._settings.plans[arm]
        edits = []
        for name, served in (self._served.build(pins) if self._settings.served else {}).items():
            variant = plan.variants.get(name, PLAIN)
            if variant not in served.variants:
                known = sorted(served.variants)
                raise LabError(f"arm {arm} asks for {name} variant {variant!r}; [[repo]] declares {known}")
            edits += _repoint(name, served, variant)
        patches = [self._pins.patch, *([self._settings.experiment_dir / plan.patch] if plan.patch else [])]
        # A workspace with nothing to freeze has an empty pins patch, which git refuses to apply.
        patches = [p for p in patches if p.read_text().strip()]
        return self._git.build_tree(self._layout.source, pins.base, patches, edits)


def _repoint(name: str, served: Served, variant: str) -> list[FileEdit]:
    """A standalone is pinned by `ref` and its lock entry. A project repo tracks its main branch, which the variant's
    bare repo holds at the variant's commit, so only its `url` moves."""
    chosen = served.variants[variant]
    if not served.is_standalone:
        return [_edit(CONFIG, "project_repository", name, {"url": chosen.url})]
    return [
        _edit(CONFIG, "standalone_repository", name, {"url": chosen.url, "ref": chosen.commit}),
        _edit(LOCK, "standalone", name, {"ref": chosen.commit, "commit": chosen.commit}),
    ]


def _edit(path: str, table: str, name: str, fields: dict[str, str]) -> FileEdit:
    return FileEdit(path, lambda text: set_toml_block(text, table, name, fields))
