"""The seam a service tells its progress through. A service never prints."""

from __future__ import annotations

from typing import Protocol


class IProgress(Protocol):
    def say(self, text: str) -> None:
        """One line for the person waiting."""
        ...
