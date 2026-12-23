# Verifying winter-lab

The verification methods for a change to this repository.

## Commands

Run from the repository root. This repository has no CI yet, so nothing else runs them.

| Method                        | Command                                                        | Covers                                                                                                                     |
| ----------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `winter-lab:lint`             | `uvx ruff check . && uvx ruff format --check .`                | Lint and format of the driver and its tests                                                                                |
| `winter-lab:types`            | `uvx pyright --pythonversion 3.11 scripts`                     | Types, and that every adapter fits the seam it implements                                                                  |
| `winter-lab:unit-test`        | `uv run --with pytest --with pyyaml pytest tests/unit`         | The rules on their own                                                                                                     |
| `winter-lab:conventions-test` | `uv run --with pytest --with pyyaml pytest tests/conventions`  | The driver's [layers](../driver.md#layers), held to their imports                                                          |
| `winter-lab:system-test`      | `uv run --with pytest --with pyyaml pytest tests/system`       | The driver end to end in a miniature lab, with real git and the stand-ins below                                            |
| `winter-lab:markdown-style`   | `npx --yes dprint@0.55.2 check` and `uvx rumdl@0.2.54 check .` | Format and lint of every Markdown file. `npx --yes dprint@0.55.2 fmt` and `uvx rumdl@0.2.54 check . --fix` write the fixes |

`uv run --with pytest --with pyyaml pytest tests` runs all three suites. They start no real session, so they cost
nothing.

## Manual testing

### A real probe (`winter-lab:manual-probe`)

Owed after changing how the driver builds an arm or starts a session, since the system tests use stand-ins for `winter`
and the harnesses. It starts a real agent session, so it spends tokens. In a lab that installs this checkout, with an
experiment that is pinned and has its control arm materialized, run the probe step of
[Run an experiment](../workflows/run-an-experiment.md) from the lab root. A pass reports `"clean": true`.

## Tools

| Tool             | Use                                                                                         |
| ---------------- | ------------------------------------------------------------------------------------------- |
| `tool:fake-lab`  | `tests/system/fake_lab.py`: builds the miniature lab the system tests run in                |
| `tool:stand-ins` | `tests/system/bin/`: `winter`, `claude`, and `opencode`, just enough of each for the driver |
| `tool:fakes`     | `tests/fakes.py`: in-memory collaborators for the unit tests                                |
