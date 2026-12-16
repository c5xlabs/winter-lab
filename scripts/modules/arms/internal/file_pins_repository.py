"""`IPinsRepository` over the experiment's folder."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from modules.arms.pins import IPinsRepository, Pins


class FilePinsRepository:
    """Keeps `pins.json`, `pins.patch`, and `repos.json` in the experiment's folder."""

    def __init__(self, experiment_dir: Path) -> None:
        self._dir = experiment_dir

    @property
    def patch(self) -> Path:
        return self._dir / "pins.patch"

    def pins(self) -> Pins | None:
        path = self._dir / "pins.json"
        if not path.exists() or not self.patch.exists():
            return None
        data = json.loads(path.read_text())
        return Pins(data["base"], data["extensions"])

    def save_pins(self, pins: Pins, patch: str) -> None:
        self.patch.write_text(patch)
        _write(self._dir / "pins.json", {"base": pins.base, "extensions": pins.extensions})

    def served(self) -> dict[str, dict[str, str]]:
        path = self._dir / "repos.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def save_served(self, shas: Mapping[str, Mapping[str, str]]) -> None:
        _write(self._dir / "repos.json", shas)

    def save_arm(self, path: Path, described: Mapping[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, described)


def _write(path: Path, data: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n")


def _conforms_pins_repository(x: FilePinsRepository) -> IPinsRepository:
    return x
