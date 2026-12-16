"""Builds a report."""

from __future__ import annotations

from dataclasses import dataclass

from core.errors import LabError
from modules.report.content import Data, IReportContent
from modules.report.figures import SHARED
from modules.report.page import fill, inline_svg, lay_out
from modules.report.report_data import ReportData
from modules.report.report_files import IReportFiles


@dataclass(frozen=True)
class BuiltReport:
    """A written report, and how many placeholders still wait for prose."""

    page: str
    placeholders: int


class ReportService:
    """Writes the data and fills the page's figures from it. The first build lays the page out; a later one touches only
    the figures, so the prose survives a rerun of the experiment."""

    def __init__(self, content: IReportContent, data: ReportData, files: IReportFiles) -> None:
        self._content = content
        self._data = data
        self._files = files

    def build(self) -> BuiltReport:
        data, layout = self._data.collect(), self._content.layout
        self._files.save_data(data)
        page = self._files.page() or lay_out(self._files.template(), data, layout)
        page = self._content.finish(fill(page, lambda figure: self._draw(figure, data)), data)
        self._files.save_page(page)
        return BuiltReport(self._files.page_name, page.count("[["))

    def _draw(self, figure: str, data: Data) -> str:
        if (svg := self._files.drawn(figure)) is not None:
            return inline_svg(svg)
        if draw := {**SHARED, **self._content.layout.figures}.get(figure):
            return draw(data)
        raise LabError(f"figure {figure!r} has no drawn figures/{figure}.svg and is not one this kind of report builds")
