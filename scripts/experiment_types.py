"""Every experiment type the driver knows. A new type is a package in `modules/`, its settings in `config/`, its wiring
in `composition/`, what it adds to the command line, if anything, in `cli/`, and a row here."""

from __future__ import annotations

from cli.disclosure import DisclosureCommands
from cli.registered_type import RegisteredType
from composition.comparison import ComparisonWiring
from composition.disclosure import DisclosureWiring
from modules.comparison.settings import KIND as COMPARISON
from modules.disclosure.settings import KIND as DISCLOSURE

TYPES = (
    RegisteredType(COMPARISON, ComparisonWiring),
    RegisteredType(DISCLOSURE, DisclosureWiring, DisclosureCommands()),
)
