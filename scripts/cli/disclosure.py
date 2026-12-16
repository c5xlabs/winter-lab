"""The disclosure type's part of the command line."""

from __future__ import annotations

import argparse
import sys

from cli.extension import ICliExtension
from composition.container import Container
from composition.disclosure import DisclosureWiring
from core.errors import LabError
from modules.disclosure.settings import KIND


class DisclosureCommands:
    """Adds `questions`, the flags that cut a run short, and `--regrade`."""

    def add_run_flags(self, run: argparse.ArgumentParser) -> None:
        run.add_argument(
            "--questions",
            type=lambda v: v.split(","),
            default=argparse.SUPPRESS,
            help="a question check: only these ids, comma-separated",
        )
        run.add_argument(
            "--replicates", type=int, default=argparse.SUPPRESS, help="a question check: only the first N replicates"
        )
        run.add_argument(
            "--dry-run",
            action="store_true",
            default=argparse.SUPPRESS,
            help="a question check: count the trials left, run nothing",
        )

    def add_verdict_flags(self, verdict: argparse.ArgumentParser) -> None:
        verdict.add_argument(
            "--regrade",
            action="store_true",
            default=argparse.SUPPRESS,
            help=f"a {KIND}: grade every answer again",
        )

    def add_commands(self, commands: argparse._SubParsersAction) -> None:
        questions = commands.add_parser("questions", help=f"check a {KIND}'s question bank against its arms")
        questions.add_argument("experiment")
        questions.add_argument(
            "--grader", action="store_true", help="also grade each question's accept and reject examples"
        )
        questions.set_defaults(handler=check_questions)


def check_questions(container: Container, args: argparse.Namespace) -> int:
    experiment = container.experiment(args.experiment)
    if not isinstance(experiment.wiring, DisclosureWiring):
        raise LabError(f"{experiment.config.name} is not a {KIND}")
    report = experiment.wiring.bank_check.check(with_grader=args.grader)
    for qid, findings in report.findings.items():
        for finding in findings:
            print(f"{qid}: {finding}")
    print(f"{report.questions} questions, {len(report.findings)} with findings", file=sys.stderr)
    return 1 if report.findings else 0


def _conforms_cli_extension(x: DisclosureCommands) -> ICliExtension:
    return x
