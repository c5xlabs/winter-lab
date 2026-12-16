"""The comparison type's settings."""

from __future__ import annotations

from config.experiment_config import ExperimentConfig
from config.toml_file import required
from modules.comparison.settings import ComparisonSettings, FanOutRule, HiddenTestsSettings, MarkersSettings

HIDDEN_TESTS = "tests"
MARKERS = "markers"


def comparison_settings(config: ExperimentConfig) -> ComparisonSettings:
    named = {
        arm.name: config.file(arm.definition.get("prompt") or config.bench.get("prompt"))
        for arm in config.experiment.arms
    }
    prompts = {arm: path for arm, path in named.items() if path}
    return ComparisonSettings(prompts=prompts, reached=config.judge.get("reached", {}))


def judge_settings(config: ExperimentConfig) -> MarkersSettings | HiddenTestsSettings:
    """What the experiment is judged by: `[judge].kind` says which."""
    judge = config.judge
    if judge.get("kind") == HIDDEN_TESTS:
        return HiddenTestsSettings(
            hidden=config.directory / judge.get("hidden", "hidden"),
            run=tuple(required(judge, "run", f"{config.name}'s [judge]")),
            targets=tuple(judge.get("targets", ())),
            timeout_s=int(judge.get("timeout_s", HiddenTestsSettings.timeout_s)),
        )
    rule = judge.get("fan_out")
    return MarkersSettings(
        markers=tuple(judge.get("markers", ())) if judge.get("kind") == MARKERS else (),
        fan_out=FanOutRule(rule.get("min", FanOutRule.least), tuple(rule.get("leads", ()))) if rule else None,
        seed=config.seed_patch,
    )
