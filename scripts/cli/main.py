"""Runs a command line: the one place an error becomes an exit."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from cli import lab_commands
from cli.extension import ICliExtension
from cli.registered_type import RegisteredType
from composition.container import Container
from config.host_config import HostConfig
from core.errors import LabError


def run_lab(description: str, types: Iterable[RegisteredType]) -> None:
    types = tuple(types)
    args = lab_parser(description, [t.cli for t in types if t.cli]).parse_args()
    _run(types, lambda container: args.handler(container, args))


def run_report(description: str, types: Iterable[RegisteredType]) -> None:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("experiment", help="its name, or a path to its folder")
    parser.add_argument("--out", type=Path, help="the report folder (default: <experiment>/report)")
    args = parser.parse_args()

    def build(container: Container) -> int:
        experiment = container.experiment(args.experiment)
        built = experiment.report(args.out or _from_here(experiment.config.directory / "report")).build()
        print(f"{built.page}: {built.placeholders} placeholders left to write")
        return 0

    _run(types, build)


def lab_parser(description: str, extensions: Iterable[ICliExtension]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Callable, help_: str, *positional: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_)
        for argument in positional:
            command.add_argument(argument)
        command.set_defaults(handler=handler)
        return command

    add("pin", lab_commands.pin, "resolve the shared workspace commit and extension pins", "experiment")
    add(
        "repos",
        lab_commands.repos,
        "build the lab-local repos an experiment's arms fetch instead of remotes",
        "experiment",
    )
    add("arm", lab_commands.arm, "materialize one arm workspace", "experiment", "arm")
    add("fingerprint", lab_commands.fingerprint, "print an arm workspace's fingerprint", "experiment", "arm")
    trial = add("trial", lab_commands.trial, "run one trial of the bench in an arm", "experiment", "arm")
    trial.add_argument("rep", type=int)
    trial.add_argument("--force", action="store_true")
    run = add("run", lab_commands.run, "run every trial the experiment still lacks", "experiment")
    run.add_argument("--force", action="store_true")
    probe = add("probe", lab_commands.probe, "check what context leaks into a trial session", "experiment", "arm")
    probe.add_argument("rep", type=int, nargs="?", default=0)
    probe.add_argument("--no-isolation", action="store_true")
    verdict = add("verdict", lab_commands.verdict, "judge every trial and compare arms", "experiment")
    transcript = add("transcript", lab_commands.transcript, "write a trial's readable transcript beside its record")
    transcript.add_argument("record", help="the trial's record or its .transcript.jsonl")
    export = add("opencode-export", lab_commands.opencode_export, "save OpenCode trials' session trees beside them")
    export.add_argument("paths", nargs="+", help="transcripts, or directories searched for them")
    export.add_argument("--force", action="store_true")
    latch = add("latch", lab_commands.latch, "print the atis-latch a fresh headless session gets now")
    latch.add_argument("--model", default="claude-sonnet-5-5")
    for extension in extensions:
        extension.add_run_flags(run)
        extension.add_verdict_flags(verdict)
        extension.add_commands(commands)
    return parser


def _from_here(path: Path) -> Path:
    """A path as the person at the terminal would write it."""
    here = Path.cwd().resolve()
    return path.relative_to(here) if path.is_relative_to(here) else path


def _run(types: Iterable[RegisteredType], command: Callable[[Container], int]) -> None:
    host = HostConfig.load()
    logging.basicConfig(level=host.log_level, format="%(levelname)s %(name)s: %(message)s")
    try:
        code = command(Container(host, {t.kind: t.wire for t in types}))
    except LabError as e:
        sys.exit(str(e))
    sys.exit(code)
