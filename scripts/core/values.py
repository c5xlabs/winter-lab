"""Small pure helpers for numbers and JSON text."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator


def mean(values: Iterable[float | None]) -> float | None:
    """The mean of the values that are there; `None` when none is."""
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def shown(value: float | None, spec: str = ".2f") -> str:
    """A number as a table shows it, a dash when there is none."""
    return "—" if value is None else format(value, spec)


def json_object(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def json_objects(text: str) -> Iterator[dict]:
    """The objects in a JSON-lines text, any other line skipped."""
    for line in text.splitlines():
        if (value := json_object(line)) is not None:
            yield value
