"""What a trial's tool calls show about how it met a question's passage. Pure."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass

from modules.disclosure.bank import Question
from modules.disclosure.doc_access import docs_read, is_search, links_to, method, names, opens, reaches_into
from modules.sessions.harness import ToolCall

ROOT = "CLAUDE.md"


@dataclass(frozen=True)
class Discovery:
    """Where a trial learned the target's path before first opening or seeing it: `root`, the session's own root file,
    which no tool result shows; `doc`, an earlier read that named it, `via` that file; `search`, a search or listing;
    `auto`, loaded by the harness; `unknown`; or `none`, when it never met the target."""

    source: str
    via: str | None = None
    is_index: bool = False


FROM_ROOT = Discovery("root", ROOT, is_index=True)


@dataclass(frozen=True)
class Evidence:
    """Whether the passage reached the trial, by which call, and the route there. `docs_opened` are the docs read before
    it, in order."""

    target: str | None
    exposed: bool
    calls: int
    discovery: Discovery
    exposure_call: int | None = None
    exposure_subagent: bool = False
    method: str | None = None
    partial: bool | None = None
    command: str | None = None
    opened_target: bool = False
    docs_opened: tuple[str, ...] = ()
    calls_before_exposure: int | None = None


def read_evidence(
    calls: Sequence[ToolCall], question: Question, target: str | None, root_text: str, indexes: Sequence[str]
) -> Evidence:
    """The evidence in a trial's calls, given the root file its session had in context from the start."""
    exposure = next((c for c in calls if question.is_shown_in(c.result)), None)
    if exposure is None and question.is_shown_in(root_text):
        return Evidence(
            target, True, len(calls), FROM_ROOT, method="root-context", partial=False, calls_before_exposure=0
        )
    if exposure is None and (by_harness := _loaded_by_harness(calls, target)):
        return by_harness
    first_open = next((c for c in calls if target and opens(c, target)), None)
    met = min((c for c in (exposure, first_open) if c), key=lambda c: c.index, default=None)
    discovery = _discovery(calls, met, target, root_text, indexes) if met and target else Discovery("none")
    before = calls[: exposure.index] if exposure else calls
    docs = tuple(dict.fromkeys(doc for c in before for doc in docs_read(c)))
    if exposure is None:
        return Evidence(target, False, len(calls), discovery, opened_target=first_open is not None, docs_opened=docs)
    how = method(exposure, target)
    return Evidence(
        target=target,
        exposed=True,
        calls=len(calls),
        discovery=discovery,
        exposure_call=exposure.index,
        exposure_subagent=exposure.by_subagent,
        method=how.name,
        partial=how.is_partial,
        command=how.command,
        opened_target=first_open is not None,
        docs_opened=docs,
        calls_before_exposure=exposure.index,
    )


def _loaded_by_harness(calls: Sequence[ToolCall], target: str | None) -> Evidence | None:
    """The harness loads a package's `CLAUDE.md` once the session works in that package, and the transcript never shows
    it, so the first call that reaches into the package counts as the exposure."""
    package = os.path.dirname(target) if target and os.path.basename(target) == ROOT else ""
    touch = next((c for c in calls if package and reaches_into(c, package)), None)
    if touch is None:
        return None
    return Evidence(
        target=target,
        exposed=True,
        calls=len(calls),
        discovery=Discovery("auto", package),
        exposure_call=touch.index,
        exposure_subagent=touch.by_subagent,
        method="nested-context",
        partial=False,
        command=str(touch.input.get("command") or touch.input.get("file_path") or "")[:200],
        docs_opened=tuple(doc for c in calls[: touch.index] for doc in docs_read(c)),
        calls_before_exposure=touch.index,
    )


def _discovery(
    calls: Sequence[ToolCall], met: ToolCall, target: str, root_text: str, indexes: Sequence[str]
) -> Discovery:
    """Where the trial had the target's path from when it met it."""

    def is_index(doc: str) -> bool:
        return any(re.search(pattern, doc) for pattern in indexes)

    source = next((c for c in calls[: met.index] if names(c.result, target) or links_to(c, target)), None)
    if source:
        if read := docs_read(source):  # a call that read docs learned the path from them, whatever else it listed
            return Discovery("doc", ", ".join(read)[:200], any(map(is_index, read)))
        if is_search(source):
            return Discovery("search", method(source, None).name)
        via = str(source.input.get("file_path") or source.input.get("command") or source.tool)[:200]
        return Discovery("doc", via, is_index(via))
    if is_search(met) and not names(json.dumps(met.input), target):
        # A search that never named the target and hit it: the search found it, whatever the root links.
        return Discovery("search", method(met, None).name)
    return FROM_ROOT if names(root_text, target) else Discovery("unknown")
