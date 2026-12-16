"""Reading TOML files."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from core.errors import LabError


def read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LabError(f"{path} does not exist")
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise LabError(f"{path} is not valid TOML: {e}") from e


def required(table: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in table:
        raise LabError(f"{where} sets no `{key}`")
    return table[key]
