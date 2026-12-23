"""`IBankRepository` over YAML files."""

from __future__ import annotations

from pathlib import Path

from core.errors import LabError
from modules.disclosure.bank import Bank, bank_from
from modules.disclosure.bank_repository import IBankRepository


class YamlBankRepository:
    """Reads banks written in YAML. PyYAML is the driver's one dependency, and only a bank needs it."""

    def load(self, path: Path) -> Bank:
        try:
            import yaml
        except ModuleNotFoundError as e:
            raise LabError(
                "a question bank is YAML and PyYAML is not installed; run the driver as "
                "`uv run --with pyyaml python3 .winter/ext/winter-lab/scripts/lab.py …`"
            ) from e
        return bank_from(yaml.safe_load(path.read_text()), str(path))


def _conforms_bank_repository(x: YamlBankRepository) -> IBankRepository:
    return x
