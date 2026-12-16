"""Finding the tool calls that reached past a trial's arm. Pure."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from modules.sessions.harness import ToolCall

# The lab's own design, reached by a relative path from inside an arm: the experiment folders, or the lab's state.
LAB_RELATIVE = re.compile(r"(\.\./)+(experiments|scenarios|\.winter/lab|PRINCIPLES\.md)\b|\.winter/lab/")


class LeakScan:
    """Voids a trial that read what it was not given: a path in the lab outside its own arm, the experiment's name, or a
    pattern the experiment names, such as the real fix's sha or a forge lookup of the work item. Every subagent's calls
    count."""

    def __init__(self, experiment: str, lab: Path, patterns: Sequence[str] = ()) -> None:
        self._experiment = experiment
        self._lab = lab
        self._patterns = patterns

    def leaks(self, calls: Iterable[ToolCall], arm_root: Path) -> list[str]:
        own = re.escape(str(arm_root.relative_to(self._lab)))
        outside = re.compile(re.escape(str(self._lab)) + rf"(?!/{own})(/[^\s\"']*)?")
        hits = []
        for text in (json.dumps(c.input) for c in calls):
            if m := LAB_RELATIVE.search(text):
                hits.append(f"lab design by relative path: {m[0]}")
            if self._experiment in text:
                hits.append(f"the experiment's name: {text[:200]}")
            hits += [f"pattern {p!r}: {text[:200]}" for p in self._patterns if re.search(p, text, re.I)]
            if m := outside.search(text.replace("\\/", "/")):
                hits.append(f"outside the arm: {m[0][:200]}")
        return hits
