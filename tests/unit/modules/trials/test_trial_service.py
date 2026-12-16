from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from core.internal.system_clock import SystemClock
from fakes import FakeGit, FakeHarness, FakeRunner, FakeTrials, FakeWinter
from modules.experiment.model import Arm, Experiment
from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_record import TrialRecord
from modules.sessions.harness import Harnesses
from modules.sessions.session_launcher import SessionLauncher
from modules.trials.assessment import Assessment, FinishedTrial, TrialTask
from modules.trials.internal.disk_bench_files import DiskBenchFiles
from modules.trials.leak_scan import LeakScan
from modules.trials.settings import TrialSettings
from modules.trials.trial_env import TrialEnv
from modules.trials.trial_env_service import TrialEnvService
from modules.trials.trial_service import TrialService

EXPERIMENT = Experiment("exp", "any", "", (Arm("a"),), defaults={"model": "m"})


class FakeAssessor:
    def assess(self, trial: FinishedTrial) -> Assessment:
        return Assessment(reached=["guide"], extra={"reply_was": trial.reply})


class FakeReporter:
    def __init__(self) -> None:
        self.heard: list[TrialRecord] = []

    def finished(self, record: TrialRecord, summary: Mapping[str, Any]) -> None:
        self.heard.append(record)


def run(
    tmp_path: Path, stdout: str, *, winter: FakeWinter | None = None, git: FakeGit | None = None, exit_code: int = 0
) -> tuple[TrialRecord, FakeRunner]:
    runner, reporter, trials = FakeRunner(stdout, exit_code), FakeReporter(), FakeTrials()
    service = TrialService(
        EXPERIMENT,
        TrialSettings(),
        Harnesses(FakeHarness()),
        SessionLauncher(runner, {"HOME": "/h"}),
        cast(TrialEnvService, None),
        LeakScan("exp", tmp_path),
        FakeAssessor(),
        reporter,
        cast(Any, trials),
        git or FakeGit(),
        cast(Any, winter or FakeWinter("f", "f")),
        DiskBenchFiles(),
        SystemClock(),
    )
    root = tmp_path / "w1" / "ws"
    root.mkdir(parents=True)
    files = TrialFiles(tmp_path / "results", "1")
    env = TrialEnv("a", root, root / "t1", root / "t1" / "app", "abc")
    service.run(TrialTask(EXPERIMENT.cell("a"), 1, "Work in {{trial_env}} at {{seed_base}}", files), env)
    (record,) = reporter.heard
    assert trials.find(files) == record
    return record, runner


def test_a_trial_is_run_judged_and_recorded(tmp_path: Path) -> None:
    record, runner = run(tmp_path, json.dumps({"reply": "Hi."}))
    assert (record.result, record.cost_usd, record.reached, record.extra) == (
        "Hi.",
        1.0,
        ["guide"],
        {"reply_was": "Hi."},
    )
    assert not record.is_void
    argv, cwd, env = runner.ran[0]
    assert argv == ["fake", "m", "Work in t1 at abc"]
    assert cwd == tmp_path / "w1" / "ws"
    assert (env["BLIZZARD_ENV_IDS"], env["FROM_HARNESS"], env["HOME"]) == ("t1", "1", "/h")


def test_the_accounts_connectors_stay_out(tmp_path: Path) -> None:
    _, runner = run(tmp_path, json.dumps({"reply": "Hi."}))
    assert runner.ran[0][2]["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"


def test_an_arm_that_changed_voids_the_trial(tmp_path: Path) -> None:
    record, _ = run(tmp_path, json.dumps({"reply": "Hi."}), winter=FakeWinter("f", "g"))
    assert record.tampered and record.is_void


def test_a_stray_file_voids_the_trial(tmp_path: Path) -> None:
    record, _ = run(tmp_path, json.dumps({"reply": "Hi."}), git=FakeGit({"old"}, {"old", "new"}))
    assert record.strays == ["new"] and record.is_void


def test_a_session_that_never_closed_is_an_error(tmp_path: Path) -> None:
    record, _ = run(tmp_path, "", exit_code=-9)
    assert record.is_error and record.end_state is None
