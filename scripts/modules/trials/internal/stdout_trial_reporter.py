"""`ITrialReporter` on standard output."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from modules.experiment.trial_record import TrialRecord
from modules.trials.assessment import ITrialReporter


class StdoutTrialReporter:
    """Prints one JSON line per trial."""

    def finished(self, record: TrialRecord, summary: Mapping[str, Any]) -> None:
        line = {
            "arm": record.arm,
            "agent": record.agent,
            "replicate": record.replicate,
            "is_error": record.is_error,
            "cost_usd": record.cost_usd,
            "num_turns": record.num_turns,
            "permission_denials": record.permission_denials,
            "duration_s": record.duration_s,
            "tampered": record.tampered,
            "leaks": record.leaks,
            "graded": {k: v for k, v in (record.graded or {}).items() if k != "failed"},
        }
        print(json.dumps({**line, **summary}))


def _conforms_trial_reporter(x: StdoutTrialReporter) -> ITrialReporter:
    return x
