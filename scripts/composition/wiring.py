"""What each experiment type gives the composition root."""

from __future__ import annotations

from collections.abc import Callable
from functools import cached_property
from typing import TYPE_CHECKING, Protocol

from modules.experiment.experiment_type import BenchTraits, IExperimentType
from modules.report.content import IReportContent
from modules.trials.assessment import ITrialAssessor

if TYPE_CHECKING:
    from composition.container import ExperimentContainer


class ITypeWiring(Protocol):
    """Builds one type's services from the shared ones. Each is built when first asked for, so a command that does not
    need one never reads what it would."""

    @cached_property
    def traits(self) -> BenchTraits: ...

    @cached_property
    def assessor(self) -> ITrialAssessor: ...

    @cached_property
    def experiment_type(self) -> IExperimentType: ...

    @cached_property
    def report_content(self) -> IReportContent: ...


WiringFactory = Callable[["ExperimentContainer"], ITypeWiring]
