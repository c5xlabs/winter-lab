"""What every arm of an experiment shares, and the seam to where it is kept."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class Pins:
    """The workspace commit every arm is cut from, and the commit each extension is held at."""

    base: str
    extensions: Mapping[str, str]


class IPinsRepository(Protocol):
    """Keeps an experiment's pins, the shas of the repos the lab serves it, and what each arm turned out to be."""

    @property
    def patch(self) -> Path:
        """The diff that writes the pins into the workspace."""
        ...

    def pins(self) -> Pins | None: ...

    def save_pins(self, pins: Pins, patch: str) -> None: ...

    def served(self) -> dict[str, dict[str, str]]:
        """The recorded sha of each served repo's variants."""
        ...

    def save_served(self, shas: Mapping[str, Mapping[str, str]]) -> None: ...

    def save_arm(self, path: Path, described: Mapping[str, Any]) -> None: ...
