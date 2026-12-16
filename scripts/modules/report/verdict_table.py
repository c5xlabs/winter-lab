"""Reading a verdict's per-arm table back. Pure."""

from __future__ import annotations

import re

from core.errors import LabError


def verdict_rows(text: str) -> dict[str, dict[str, str]]:
    """The verdict's per-arm table, by arm name, whatever columns it has."""
    rows = [[c.strip() for c in line.strip().strip("|").split(" | ")] for line in text.splitlines() if line[:2] == "| "]
    if not rows or rows[0][0] != "Arm":
        raise LabError("results/verdict.md does not start with a per-arm table; run `lab.py verdict` first")
    table: dict[str, dict[str, str]] = {}
    for row in rows[2:]:
        if not re.fullmatch(r"`[^`]+`", row[0]) or len(row) != len(rows[0]) or row[0].strip("`") in table:
            break
        table[row[0].strip("`")] = dict(zip(rows[0], row, strict=True))
    return table
