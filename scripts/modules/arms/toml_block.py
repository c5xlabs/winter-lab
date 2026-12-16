"""Editing one block of a TOML file as text, so the rest stays byte for byte."""

from __future__ import annotations

import re
from collections.abc import Mapping

from core.errors import LabError


def set_toml_block(text: str, table: str, name: str, fields: Mapping[str, str]) -> str:
    """`text` with the `[[table]]` block whose `name` is `name` carrying `fields`: replaced where present, else added
    after its `name` line."""
    blocks = re.split(r"(?m)^(?=\[)", text)
    for i, block in enumerate(blocks):
        if block.startswith(f"[[{table}]]") and re.search(rf'(?m)^name\s*=\s*"{re.escape(name)}"\s*$', block):
            for key, value in fields.items():
                line = f'{key} = "{value}"'
                if re.search(rf"(?m)^{key}\s*=", block):
                    block = re.sub(rf"(?m)^{key}\s*=.*$", lambda _, line=line: line, block)
                else:
                    block = re.sub(r"(?m)^(name\s*=.*)$", lambda m, line=line: f"{m[1]}\n{line}", block, count=1)
            blocks[i] = block
            return "".join(blocks)
    raise LabError(f"no [[{table}]] named {name!r} to repoint")
