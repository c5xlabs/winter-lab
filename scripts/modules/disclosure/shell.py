"""Taking a shell command apart. Pure."""

from __future__ import annotations

import re
import shlex


def simple_commands(command: str) -> list[list[str]]:
    """The simple commands in a shell command, each as words, with `cd` and variable assignments dropped and a git
    subcommand joined to its `git`."""
    out = []
    for part in re.split(r"\|\||&&|[;|\n]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            words = words[1:]
        if not words or words[0] == "cd":
            continue
        if words[0] == "git" and len(words) > 1:
            words = [f"git-{words[1]}", *words[2:]]
        out.append(words)
    return out
