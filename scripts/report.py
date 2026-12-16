#!/usr/bin/env python3
"""Build a lab report: gather an experiment's numbers into `data.json` and fill the figures of `report.html`. The first
run lays the page out; later runs refresh only the figures, so the prose survives a rerun of the experiment."""

from cli.main import run_report
from experiment_types import TYPES

if __name__ == "__main__":
    run_report(__doc__ or "", TYPES)
