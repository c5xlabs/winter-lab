"""How one tool call reads docs: whether it opens, searches, or links them. Pure."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from modules.disclosure.shell import simple_commands
from modules.sessions.harness import ToolCall

FILE_READERS = {"cat", "bat", "less", "more", "nl", "head", "tail", "sed", "awk", "view"}
PARTIAL_READERS = {"head", "tail", "sed", "awk"}
SEARCHERS = {"grep", "egrep", "rg", "ag", "ack", "git-grep"}
LISTERS = {"find", "ls", "fd", "tree", "git-ls-files"}


@dataclass(frozen=True)
class Method:
    """How a call works: `read-tool`, `search-tool`, `bash-file`, `bash-grep`, `bash-other`, or `other-tool`; whether it
    reads only part of a file; and, for Bash, the simple command that did it."""

    name: str
    is_partial: bool = True
    command: str | None = None


def names(text: str, path: str) -> bool:
    """Whether `text` names `path`: whole, or by its last two segments, as a read after a `cd` does."""
    return path in text or "/".join(path.split("/")[-2:]) in text


def method(call: ToolCall, target: str | None) -> Method:
    if call.tool == "Read":
        return Method("read-tool", is_partial=bool(call.input.get("offset") or call.input.get("limit")))
    if call.tool in ("Grep", "Glob"):
        return Method("search-tool")
    if call.tool != "Bash":
        return Method("other-tool")
    commands = _commands(call)
    named = [words for words in commands if target and any(names(w, target) for w in words)]
    for words in named + commands:
        verb, said = os.path.basename(words[0]), " ".join(words)[:200]
        if verb in FILE_READERS and (words in named or not target):
            return Method("bash-file", verb in PARTIAL_READERS, said)
        if verb in SEARCHERS:
            return Method("bash-grep", command=said)
    return Method("bash-other", command=" ".join(commands[0] if commands else [""])[:200])


def opens(call: ToolCall, target: str) -> bool:
    """Whether the call opens the target by its path."""
    if call.tool == "Read":
        path = str(call.input.get("file_path", ""))
        return path.endswith(target) or names(path, target)
    return any(
        os.path.basename(words[0]) in FILE_READERS and any(names(w, target) for w in words[1:])
        for words in _commands(call)
    )


def is_search(call: ToolCall) -> bool:
    """Whether the call searches files or lists them."""
    return call.tool in ("Grep", "Glob") or any(
        os.path.basename(words[0]) in SEARCHERS | LISTERS for words in _commands(call)
    )


def reaches_into(call: ToolCall, directory: str) -> bool:
    """Whether the call reads, searches, or moves into a directory or anything under it."""
    text = json.dumps(call.input)
    return re.search(rf"(^|[\s\"'=/]){re.escape(directory)}(/|[\s\"';&|)]|$)", text) is not None


def docs_read(call: ToolCall) -> list[str]:
    """The markdown files the call reads."""
    if call.tool == "Read":
        path = str(call.input.get("file_path", ""))
        return [path] if path.endswith(".md") else []
    readers = [words for words in _commands(call) if os.path.basename(words[0]) in FILE_READERS]
    return [w for words in readers for w in words[1:] if w.endswith(".md")]


def links_to(call: ToolCall, target: str) -> bool:
    """Whether a doc the call read links the target, each link resolved against the doc's own directory: an index in
    `docs/standards/` names its neighbor as `verification.md`."""
    for doc in docs_read(call):
        for link in re.findall(r"\]\(([^)#\s]+)", call.result):
            path = os.path.normpath(os.path.join(os.path.dirname(doc), link))
            if path == target or path.endswith("/" + target):
                return True
    return False


def _commands(call: ToolCall) -> list[list[str]]:
    return simple_commands(call.input.get("command", "")) if call.tool == "Bash" else []
