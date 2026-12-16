"""Wires the comparison type."""

from __future__ import annotations

from functools import cached_property

from composition.container import ExperimentContainer
from composition.wiring import ITypeWiring
from config.comparison_config import comparison_settings, judge_settings
from modules.comparison.comparison_assessor import ComparisonAssessor
from modules.comparison.comparison_type import ComparisonType
from modules.comparison.hidden_tests_judge import HiddenTestsJudge
from modules.comparison.judge import IJudge
from modules.comparison.markers_judge import MarkersJudge
from modules.comparison.report_content import ComparisonContent
from modules.comparison.settings import ComparisonSettings, HiddenTestsSettings
from modules.experiment.experiment_type import BenchTraits


class ComparisonWiring:
    """Builds a comparison's services, its judge chosen by the experiment."""

    def __init__(self, container: ExperimentContainer) -> None:
        self._c = container

    @cached_property
    def traits(self) -> BenchTraits:
        return BenchTraits()

    @cached_property
    def assessor(self) -> ComparisonAssessor:
        return ComparisonAssessor(self._settings, self._judge)

    @cached_property
    def experiment_type(self) -> ComparisonType:
        c = self._c
        return ComparisonType(
            c.experiment,
            self._settings,
            c.results,
            c.arms,
            c.trial_envs,
            c.trial_runner,
            self._judge,
            c.shared.trials,
            c.bench_files,
            c.shared.progress,
        )

    @cached_property
    def report_content(self) -> ComparisonContent:
        return ComparisonContent(self._judge)

    @cached_property
    def _settings(self) -> ComparisonSettings:
        return comparison_settings(self._c.config)

    @cached_property
    def _judge(self) -> IJudge:
        c, settings = self._c, judge_settings(self._c.config)
        if isinstance(settings, HiddenTestsSettings):
            return HiddenTestsJudge(
                c.experiment,
                settings,
                c.arm_layout,
                c.results,
                c.shared.trials,
                c.harnesses,
                c.leak_scan,
                c.shared.git,
                c.bench_files,
                c.shared.runner,
            )
        return MarkersJudge(
            c.experiment, self._settings, settings, c.results, c.shared.trials, c.harnesses, c.bench_files
        )


def _conforms_type_wiring(x: ComparisonWiring) -> ITypeWiring:
    return x
