from pathlib import Path

import pytest

from config.experiment_config import ExperimentConfig
from config.lab_config import LabConfig
from core.errors import LabError
from modules.experiment.experiment_type import BenchTraits

TOML = """
workspace = "ws"
base = "abc"
factors = ["entry"]
model = "m"
effort = "low"
disallowed_tools = ["Web"]

[bench]
repo = "app"
seed_base = "def"
{bench}

[judge]
leaks = ["mine"]

[[arm]]
name = "one"
entry = "1"

[[arm]]
name = "two"
entry = "2"
effort = "high"
"""


def load(root: Path, bench: str = "") -> ExperimentConfig:
    folder = root / "experiments" / "exp"
    folder.mkdir(parents=True)
    (folder / "experiment.toml").write_text(TOML.format(bench=bench))
    (root / ".winter").mkdir()
    (root / ".winter" / "config.toml").write_text('[[project_repository]]\nname = "ws"\nnested = true\nenvs = 3\n')
    return ExperimentConfig.load(LabConfig.find(folder), "exp")


def test_an_arm_overrides_the_experiment(tmp_path: Path) -> None:
    cells = load(tmp_path).experiment.cells()
    assert [(c.label, c.choice.effort) for c in cells] == [("one", "low"), ("two", "high")]


def test_each_module_gets_its_own_settings(tmp_path: Path) -> None:
    config = load(tmp_path)
    assert config.arm_settings.envs == 3
    assert config.arm_settings.seed_base == "def"
    assert config.claude_settings(BenchTraits(denied_tools=("Edit",))).denied_tools == ("Edit", "Web")
    assert config.trial_settings.timeout_s == 1800


def test_a_type_sets_the_default_and_the_bench_decides(tmp_path: Path) -> None:
    squashing = BenchTraits(squash_by_default=True)
    assert load(tmp_path / "a").bench_settings(squashing).history.squash
    assert not load(tmp_path / "b", "squash = false").bench_settings(squashing).history.squash


def test_a_scenario_gives_the_bench_its_defaults_and_adds_its_leaks(tmp_path: Path) -> None:
    scenario = tmp_path / "scenarios" / "s"
    scenario.mkdir(parents=True)
    (scenario / "scenario.toml").write_text('repo = "other"\nseed = "seed.patch"\nleaks = ["theirs"]\n')
    config = load(tmp_path, 'scenario = "s"')
    assert config.bench_repo == "app"
    assert config.seed_patch == scenario / "seed.patch"
    assert config.trial_settings.leaks == ("mine", "theirs")


def test_a_missing_experiment_says_so(tmp_path: Path) -> None:
    with pytest.raises(LabError, match="no experiment 'nope'"):
        ExperimentConfig.load(load(tmp_path).lab, "nope")
