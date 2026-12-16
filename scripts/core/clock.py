"""The seam to the clock."""

from __future__ import annotations

from typing import Protocol


class IClock(Protocol):
    def seconds(self) -> float:
        """Seconds, for measuring how long something took."""
        ...

    def today(self) -> str:
        """The date, as YYYY-MM-DD."""
        ...
