"""`IReportFiles` over the results folder and the report folder."""

from __future__ import annotations

import json
from pathlib import Path

from modules.experiment.results_layout import ResultsLayout
from modules.report.content import Data
from modules.report.report_files import IReportFiles

TEMPLATE = Path(__file__).resolve().parent.parent / "report-template.html"


class DiskReportFiles:
    """Keeps a report as `report.html` and `data.json` in one folder, with drawn figures in `figures/`."""

    def __init__(self, layout: ResultsLayout, out: Path) -> None:
        self._layout = layout
        self._out = out

    @property
    def page_name(self) -> str:
        return str(self._out / "report.html")

    def verdict(self) -> str | None:
        return _read(self._layout.verdict)

    def fingerprints(self) -> dict[str, str | None]:
        paths = self._layout.results.glob("arm-*.json")
        return {p.stem.removeprefix("arm-"): json.loads(p.read_text()).get("fingerprint") for p in paths}

    def template(self) -> str:
        return TEMPLATE.read_text()

    def page(self) -> str | None:
        return _read(self._out / "report.html")

    def drawn(self, figure: str) -> str | None:
        return _read(self._out / "figures" / f"{figure}.svg")

    def save_data(self, data: Data) -> None:
        self._out.mkdir(parents=True, exist_ok=True)
        (self._out / "data.json").write_text(json.dumps(data, indent=2) + "\n")

    def save_page(self, text: str) -> None:
        self._out.mkdir(parents=True, exist_ok=True)
        (self._out / "report.html").write_text(text)


def _read(path: Path) -> str | None:
    return path.read_text() if path.exists() else None


def _conforms_report_files(x: DiskReportFiles) -> IReportFiles:
    return x
