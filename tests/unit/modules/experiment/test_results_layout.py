from pathlib import Path

import pytest

from core.errors import LabError
from modules.experiment.model import Agent, Arm, Experiment
from modules.experiment.results_layout import ResultsLayout

RESULTS = Path("/r")


def experiment(
    *arms: dict, factors: tuple[str, ...] = ("treatment", "model"), agents: tuple[Agent, ...] = ()
) -> Experiment:
    named = tuple(Arm(a["name"], definition=a) for a in arms)
    return Experiment("exp", "compare", "", named, agents, factors, {"model": "openai/gpt"})


def test_results_are_laid_out_by_the_factors() -> None:
    exp = experiment({"name": "a", "treatment": "none"})
    files = ResultsLayout(exp, RESULTS).trial(exp.cell("a"), 2, task="q")
    assert files.record == RESULTS / "none" / "openai-gpt" / "q" / "2.json"
    assert files.transcript == RESULTS / "none" / "openai-gpt" / "q" / "2.transcript.jsonl"


def test_an_agent_is_a_cell_of_its_own() -> None:
    exp = experiment({"name": "a", "treatment": "x"}, agents=(Agent("big", {"name": "big", "model": "m2"}),))
    assert [c.label for c in exp.cells()] == ["a+big"]
    assert ResultsLayout(exp, RESULTS).folder(exp.cell("a+big")) == RESULTS / "x" / "m2"


def test_two_arms_may_not_share_a_cell() -> None:
    exp = experiment({"name": "a", "treatment": "x"}, {"name": "b", "treatment": "x"})
    with pytest.raises(LabError, match="a and b share the cell"):
        ResultsLayout(exp, RESULTS).require_factors()


def test_an_experiment_from_before_factors_still_reads() -> None:
    exp = experiment({"name": "a"}, factors=())
    layout = ResultsLayout(exp, RESULTS)
    assert layout.trial(exp.cell("a"), 1).record == RESULTS / "a" / "r1.json"
    with pytest.raises(LabError, match="declares no `factors`"):
        layout.require_factors()
