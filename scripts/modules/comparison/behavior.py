"""What a trial did, as opposed to what its reply says. Pure."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence

from modules.comparison.settings import FanOutRule
from modules.sessions.harness import ToolCall

CD_READ = re.compile(r"\bcd\s+([^\s;&|\"]+)\s*(?:;|&&)\s*(?:cat|head|less|bat|sed\s+-n\s+\S+)\s+([^\s;&|\"]+)")


def reached(calls: Iterable[ToolCall], patterns: Mapping[str, str]) -> list[str]:
    """The labels whose pattern some tool call matched: what the trial or its subagents read or loaded."""
    inputs = [json.dumps(c.input) for c in calls]
    # A read made after a `cd` names only the file; join it to the directory so a path pattern still sees it.
    inputs += [f"{folder}/{file}" for text in inputs for folder, file in CD_READ.findall(text)]
    return [label for label, pattern in patterns.items() if any(re.search(pattern, text) for text in inputs)]


def fanned_out(spawns: Sequence[str], rule: FanOutRule) -> bool:
    return len(spawns) >= rule.least or any(name in rule.leads for name in spawns)


def files_in_patch(patch: str) -> list[str]:
    return re.findall(r"(?m)^\+\+\+ b/(\S+)", patch)
