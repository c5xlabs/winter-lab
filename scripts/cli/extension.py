"""What an experiment type may add to the command line."""

from __future__ import annotations

import argparse
from typing import Protocol


class ICliExtension(Protocol):
    """Adds flags to shared commands, or commands of the type's own. A shared command hands its type the flags that were
    given, so each added flag takes `default=argparse.SUPPRESS`."""

    def add_run_flags(self, run: argparse.ArgumentParser) -> None: ...

    def add_verdict_flags(self, verdict: argparse.ArgumentParser) -> None: ...

    def add_commands(self, commands: argparse._SubParsersAction) -> None:
        """Each command sets `handler`, a function of the container and the parsed arguments."""
        ...
