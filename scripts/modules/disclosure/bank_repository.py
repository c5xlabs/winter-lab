"""The seam to question banks."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from modules.disclosure.bank import Bank


class IBankRepository(Protocol):
    def load(self, path: Path) -> Bank: ...
