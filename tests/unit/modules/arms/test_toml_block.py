import pytest

from core.errors import LabError
from modules.arms.toml_block import set_toml_block

TEXT = '# top\n[[repo]]\nname = "a"\nurl = "x" # why\n\n[[repo]]\nname = "b"\nurl = "y"\n'


def test_only_the_named_block_changes() -> None:
    changed = set_toml_block(TEXT, "repo", "b", {"url": r"z\1", "ref": "r"})
    assert changed == TEXT.replace('name = "b"\nurl = "y"', 'name = "b"\nref = "r"\nurl = "z\\1"')


def test_a_missing_block_is_refused() -> None:
    with pytest.raises(LabError, match="named 'c'"):
        set_toml_block(TEXT, "repo", "c", {"url": "z"})
