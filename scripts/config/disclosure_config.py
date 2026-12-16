"""The disclosure type's settings."""

from __future__ import annotations

from pathlib import Path

from config.experiment_config import ExperimentConfig
from config.toml_file import required
from core.errors import LabError
from modules.disclosure.settings import (
    KIND,
    ComparisonRule,
    DisclosureArm,
    DisclosureSettings,
    ExampleChoice,
    GraderSettings,
)


def disclosure_settings(config: ExperimentConfig) -> DisclosureSettings:
    values = config.values
    return DisclosureSettings(
        bench_repo=config.bench_repo,
        arms={
            arm.name: DisclosureArm(bool(arm.definition.get("dark")), tuple(arm.definition.get("remove", ())))
            for arm in config.experiment.arms
        },
        grader=_grader(config),
        comparison=_comparison(config),
        parallel=int(values.get("parallel", DisclosureSettings.parallel)),
    )


def bank_file(config: ExperimentConfig) -> Path:
    """`bank = "<name>"` is a bank shared between experiments, at the lab root; a YAML path is the experiment's own."""
    if not (name := config.values.get("bank")):
        raise LabError(f"{config.name}: a {KIND} names its question `bank`")
    if name.endswith((".yaml", ".yml")):
        return config.directory / name
    return config.lab.root / "question-banks" / name / "bank.yaml"


def asked_questions(config: ExperimentConfig) -> list[str] | None:
    """The questions an experiment narrows its bank to, as a pilot does."""
    return config.values.get("questions")


def example_choice(config: ExperimentConfig) -> ExampleChoice:
    report = config.values.get("report", {})
    return ExampleChoice(report.get("example"), report.get("example_agent"))


def _grader(config: ExperimentConfig) -> GraderSettings:
    grader = config.values.get("grader", {})
    return GraderSettings(
        uses_model=bool(grader.get("llm", GraderSettings.uses_model)),
        model=grader.get("model", GraderSettings.model),
        votes=int(grader.get("votes", GraderSettings.votes)),
    )


def _comparison(config: ExperimentConfig) -> ComparisonRule | None:
    if not (rule := config.values.get("comparison")):
        return None
    where = f"{config.name}'s [comparison]"
    sides = [required(rule, side, where) for side in ("control", "treatment")]
    for arm in sides:
        config.experiment.arm(arm)
    return ComparisonRule(*sides, margin=float(required(rule, "margin", where)))
