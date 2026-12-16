"""`IBenchFiles` over the disk."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from modules.trials.bench_files import IBenchFiles


class DiskBenchFiles:
    """Arranges trial envs on disk."""

    def is_dir(self, path: Path) -> bool:
        return path.is_dir()

    def read(self, path: Path) -> str | None:
        return path.read_text() if path.is_file() else None

    def present(self, root: Path, paths: Sequence[str]) -> list[str]:
        return [p for p in paths if (root / p).exists()]

    def set_link_aside(self, repo: Path, aside: Path) -> None:
        link = repo / ".git"
        aside.parent.mkdir(parents=True, exist_ok=True)
        aside.write_text(link.read_text())
        link.unlink()

    def put_link_back(self, repo: Path, aside: Path) -> None:
        link = repo / ".git"
        if aside.exists() and link.is_dir():
            shutil.rmtree(link)
            link.write_text(aside.read_text())
            aside.unlink()

    def scratch(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="t-", dir="/tmp"))

    def lay_over(self, source: Path, dest: Path) -> None:
        for path in source.rglob("*"):
            if path.is_file():
                target = dest / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())


def _conforms_bench_files(x: DiskBenchFiles) -> IBenchFiles:
    return x
