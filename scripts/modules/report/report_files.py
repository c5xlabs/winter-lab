"""The seam to a report's files."""

from __future__ import annotations

from typing import Protocol

from modules.report.content import Data


class IReportFiles(Protocol):
    """Reads what a report is made from, and keeps the report."""

    @property
    def page_name(self) -> str:
        """Where the page is, as the person would name it."""
        ...

    def verdict(self) -> str | None: ...

    def fingerprints(self) -> dict[str, str | None]:
        """Each materialized arm's fingerprint."""
        ...

    def template(self) -> str: ...

    def page(self) -> str | None:
        """The report as it was last written, prose included."""
        ...

    def drawn(self, figure: str) -> str | None:
        """A figure someone drew, which takes the place of the one built from data."""
        ...

    def save_data(self, data: Data) -> None: ...

    def save_page(self, text: str) -> None: ...
