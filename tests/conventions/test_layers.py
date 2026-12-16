"""The architecture, checked: who may import whom, and where the outside world may be touched."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
FILES = sorted(SCRIPTS.rglob("*.py"))
TYPES = ("comparison", "disclosure")
SHARED = [f for f in FILES if f.parts[len(SCRIPTS.parts)] == "modules" and not set(TYPES) & set(f.parts)]


def name(path: Path) -> str:
    return str(path.relative_to(SCRIPTS))


def layer(path: Path) -> str:
    return path.relative_to(SCRIPTS).parts[0]


def imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    return found


@pytest.mark.parametrize("path", FILES, ids=name)
def test_imports_point_inward(path: Path) -> None:
    forbidden = {"core": {"modules", "config", "composition", "cli"}, "modules": {"config", "composition", "cli"}}
    forbidden |= {"config": {"composition", "cli"}, "composition": {"cli"}}
    assert not {i for i in imports(path) if i.split(".")[0] in forbidden.get(layer(path), set())}


@pytest.mark.parametrize("path", FILES, ids=name)
def test_only_the_composition_root_names_an_adapter(path: Path) -> None:
    if layer(path) != "composition" and "internal" not in path.parts:
        assert not {i for i in imports(path) if "internal" in i.split(".")}


@pytest.mark.parametrize("path", SHARED, ids=name)
def test_shared_modules_know_no_type(path: Path) -> None:
    assert not {i for i in imports(path) if i.startswith(tuple(f"modules.{t}" for t in TYPES))}


@pytest.mark.parametrize("path", [f for f in FILES if f not in SHARED and layer(f) == "modules"], ids=name)
def test_types_know_nothing_of_each_other(path: Path) -> None:
    others = [t for t in TYPES if t not in path.parts]
    assert len(others) == 2 or not {i for i in imports(path) if i.startswith(f"modules.{others[0]}")}


@pytest.mark.parametrize("path", [f for f in FILES if "internal" not in f.parts], ids=name)
def test_the_outside_world_is_reached_through_adapters(path: Path) -> None:
    reached = imports(path) & {"subprocess", "sqlite3", "shutil", "time", "datetime"}
    assert not reached
    if layer(path) != "config":
        assert "os.environ" not in path.read_text()


@pytest.mark.parametrize("path", [f for f in FILES if layer(f) in ("core", "modules")], ids=name)
def test_only_adapters_print(path: Path) -> None:
    called = {
        n.func.id
        for n in ast.walk(ast.parse(path.read_text()))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert "print" not in called or "internal" in path.parts


@pytest.mark.parametrize("path", FILES, ids=name)
def test_every_service_names_its_one_job(path: Path) -> None:
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.ClassDef) and any(
            isinstance(n, ast.FunctionDef) and n.name == "__init__" for n in node.body
        ):
            assert ast.get_docstring(node), node.name
