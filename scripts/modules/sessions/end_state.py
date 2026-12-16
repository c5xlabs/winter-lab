"""The closing JSON a trial ends its reply with."""

from __future__ import annotations

import json
import re
from typing import Any


def end_state(text: str) -> dict[str, Any] | None:
    """The last fenced JSON object in a reply that parses."""
    for block in reversed(re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    return None


def closing_text(texts: list[str]) -> str:
    """The reply that ended the work: the newest that carries an end state, or the last. A session woken after it, by a
    background task or a timer, closes again with a short text of its own."""
    return next((t for t in reversed(texts) if end_state(t)), texts[-1] if texts else "")
