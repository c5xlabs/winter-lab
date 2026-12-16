"""`IWinter` over the `winter` command line."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from core.process_runner import IProcessRunner
from core.winter import Fingerprint, IWinter


class CliWinter:
    """Runs winter in other workspaces, by winter's own rule for a nested call."""

    def __init__(self, runner: IProcessRunner, environ: Mapping[str, str]) -> None:
        self._runner = runner
        self._environ = nested_environ(environ)

    def init(self, root: Path) -> None:
        self._winter(root, "init", timeout=1800)

    def init_env(self, root: Path, env: str) -> None:
        self._winter(root, "init", env, timeout=1800)

    def destroy_env(self, root: Path, env: str) -> None:
        self._winter(root, "destroy", env, "--force", timeout=900)

    def freeze(self, root: Path) -> None:
        self._winter(root, "update", "--freeze")

    def fingerprint(self, root: Path) -> Fingerprint:
        out = json.loads(self._winter(root, "fingerprint", "--json"))
        return Fingerprint(out["digest"], out["workspace"], out["standalones"])

    def _winter(self, root: Path, *args: str, timeout: float | None = None) -> str:
        return self._runner.run(["winter", "ws", *args], cwd=root, env=self._environ, timeout=timeout).require()


def nested_environ(environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` without the calling CLI's WINTER_* or virtualenv, so the shim resolves the workspace from its directory
    and runs that workspace's CLI."""
    env = {
        k: v
        for k, v in environ.items()
        if not k.startswith("WINTER_") or k == "WINTER_LOG_LEVEL" or k.startswith("WINTER_OTEL_")
    }
    if venv := env.pop("VIRTUAL_ENV", None):
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != f"{venv}/bin")
    return env


def _conforms_winter(x: CliWinter) -> IWinter:
    return x
