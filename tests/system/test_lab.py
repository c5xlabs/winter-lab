"""The driver end to end in a miniature lab: real git, with stand-ins for `winter` and the harnesses."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from system.fake_lab import ARMS, FakeLab, Ran


@pytest.fixture(scope="module")
def lab(tmp_path_factory: pytest.TempPathFactory) -> FakeLab:
    return FakeLab(tmp_path_factory.mktemp("home").resolve()).build()


def ok(ran: Ran) -> str:
    assert ran.code == 0, ran.err
    return ran.out


def bring_up(lab: FakeLab, experiment: str) -> Path:
    ok(lab.run("pin", experiment))
    for arm in ARMS[experiment]:
        ok(lab.run("arm", experiment, arm))
    return lab.root / "experiments" / experiment


def rows(table: str) -> dict[str, list[str]]:
    cells = [[c.strip(" `") for c in line.strip("|").split(" | ")] for line in table.splitlines() if line[:3] == "| `"]
    return {row[0]: row for row in reversed(cells)}


def test_a_comparison_by_markers(lab: FakeLab) -> None:
    experiment = bring_up(lab, "ab")
    prints = {a: json.loads((experiment / f"results/arm-{a}.json").read_text())["fingerprint"] for a in ARMS["ab"]}
    assert prints["plain"] == prints["twin"] != prints["told"]
    ok(lab.run("run", "ab"))
    verdict = rows(ok(lab.run("verdict", "ab")))
    assert verdict["plain"][2:4] == ["2", "2"]
    assert verdict["peek"][5] == "2", "both of the peeking arm's trials leaked"
    assert "placeholders left to write" in ok(lab.run("ab", script="report.py"))
    data = json.loads((experiment / "report/data.json").read_text())
    assert [a["role"] for a in data["arms"]] == ["control", "twin", "treatment", "treatment"]


def test_a_comparison_by_hidden_tests(lab: FakeLab) -> None:
    experiment = bring_up(lab, "fix")
    ok(lab.run("run", "fix"))
    graded = json.loads((experiment / "results/only/1.json").read_text())["graded"]
    assert graded["collected"] == 2 and graded["targets"] == 1
    assert (experiment / "results/only/1.patch").exists()


def test_a_disclosure_check(lab: FakeLab) -> None:
    experiment = bring_up(lab, "qs")
    ok(lab.run("questions", "qs"))
    assert "24  trials to run" in ok(lab.run("run", "qs", "--dry-run"))
    ok(lab.run("run", "qs"))
    left = ok(lab.run("run", "qs", "--dry-run"))
    assert "3  trials to run" in left and "before" not in left, "only the trials that said nothing run again"
    verdict = ok(lab.run("verdict", "qs"))
    assert rows(verdict)["before"][2] == "6" and "## `after` against `before`" in verdict
    before = {p: p.read_bytes() for p in experiment.rglob("*") if p.is_file()}
    assert ok(lab.run("verdict", "qs")) == verdict
    assert {p: p.read_bytes() for p in experiment.rglob("*") if p.is_file()} == before


def test_prose_survives_a_rebuilt_report(lab: FakeLab) -> None:
    ok(lab.run("qs", script="report.py"))
    page = lab.root / "experiments/qs/report/report.html"
    built = page.read_text()
    page.write_text(built.replace("[[What this example shows about the arms, in two sentences.]]", "Mine."))
    ok(lab.run("qs", script="report.py"))
    assert page.read_text().count("Mine.") == 1


@pytest.mark.parametrize(
    ("args", "says"),
    [
        (("verdict", "nope"), "no experiment 'nope'"),
        (("run", "ab", "--dry-run"), "--dry-run: not for an experiment of kind compare"),
        (("questions", "ab"), "ab is not a progressive-disclosure-check"),
        (("pin", "ab"), "never re-pin"),
    ],
)
def test_a_refusal_is_one_message(lab: FakeLab, args: tuple[str, ...], says: str) -> None:
    ran = lab.run(*args)
    assert ran.code == 1 and says in ran.err and "Traceback" not in ran.err
