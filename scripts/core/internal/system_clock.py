"""`IClock` over the system's clock."""

from __future__ import annotations

import datetime
import time

from core.clock import IClock


class SystemClock:
    """Tells the real time."""

    def seconds(self) -> float:
        return time.monotonic()

    def today(self) -> str:
        return datetime.date.today().isoformat()


def _conforms_clock(x: SystemClock) -> IClock:
    return x
