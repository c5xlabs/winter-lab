"""One row of the registry of experiment types."""

from __future__ import annotations

from dataclasses import dataclass

from cli.extension import ICliExtension
from composition.wiring import WiringFactory


@dataclass(frozen=True)
class RegisteredType:
    """A type by the `kind` an experiment names it by, how its services are built, and what it adds to the command
    line."""

    kind: str
    wire: WiringFactory
    cli: ICliExtension | None = None
