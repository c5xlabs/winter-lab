"""The driver's commands. Each calls one service and prints what it returns, and gives the exit code."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from composition.container import Container
from modules.experiment.experiment_type import RunRequest
from modules.experiment.results_layout import TrialFiles


def pin(container: Container, args: argparse.Namespace) -> int:
    pins = container.experiment(args.experiment).pinning.pin()
    _print_json({"base": pins.base, "extensions": pins.extensions})
    return 0


def repos(container: Container, args: argparse.Namespace) -> int:
    served = container.experiment(args.experiment).served_repos.rebuild()
    _print_json(
        {name: {v: {"url": b.url, "sha": b.commit} for v, b in repo.variants.items()} for name, repo in served.items()}
    )
    return 0


def arm(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    _print_json(experiment.arms.materialize(experiment.experiment.cell(args.arm)))
    return 0


def fingerprint(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    now = experiment.arms.fingerprint(experiment.experiment.cell(args.arm).arm.name)
    _print_json({"fingerprint": now.digest, "workspace": now.workspace, "standalones": now.standalones})
    return 0


def trial(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    cell = experiment.experiment.cell(args.arm)
    experiment.wiring.experiment_type.run_one(cell, args.rep, args.force)
    return 0


def run(container: Container, args: argparse.Namespace) -> int:
    request = RunRequest(force=args.force, flags=_type_flags(args))
    if said := container.experiment(args.experiment).wiring.experiment_type.run(request):
        print(said)
    return 0


def probe(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    cell = experiment.experiment.cell(args.arm)
    found = experiment.probe.probe(cell, args.rep, isolated=not args.no_isolation)
    _print_json(
        {
            "isolation": found.isolated,
            "cwd": str(found.cwd),
            "loaded": found.loaded,
            "leaked": found.leaked,
            "clean": found.clean,
            "cost_usd": found.cost_usd,
        }
    )
    return 0


def verdict(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    text = experiment.wiring.experiment_type.verdict(_type_flags(args))
    container.trials.save_verdict(experiment.results.verdict, text)
    print(text)
    return 0


def transcript(container: Container, args: argparse.Namespace) -> int:
    print(container.transcripts.write_readable(TrialFiles.beside(Path(args.record))))
    return 0


def opencode_export(container: Container, args: argparse.Namespace) -> int:
    for files, rows in container.transcripts.export_missing([Path(p) for p in args.paths], again=args.force):
        print(f"{files.export}: {rows} rows" if rows else f"{files.transcript}: not in OpenCode's store")
    return 0


def latch(container: Container, args: argparse.Namespace) -> int:
    found = container.latches.current(args.model)
    print(json.dumps({"model": found.model, "atis_latch": found.value, "state": found.state}))
    return 0


def _type_flags(args: argparse.Namespace) -> dict:
    """The flags given of those the types added, which are whatever a shared command does not name itself."""
    shared = {"command", "handler", "experiment", "force"}
    return {name: value for name, value in vars(args).items() if name not in shared}


def _print_json(value: object) -> None:
    print(json.dumps(value, indent=2))
