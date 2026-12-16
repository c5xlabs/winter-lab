#!/usr/bin/env python3
"""winter-lab driver: materialize an experiment's arms, run its trials, and judge them. Run it from inside the lab."""

from cli.main import run_lab
from experiment_types import TYPES

if __name__ == "__main__":
    run_lab(__doc__ or "", TYPES)
