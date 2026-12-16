"""Builds the shared services."""

from __future__ import annotations

from collections.abc import Mapping
from functools import cached_property
from pathlib import Path

from composition.wiring import ITypeWiring, WiringFactory
from config.experiment_config import ExperimentConfig
from config.host_config import HostConfig
from config.lab_config import LabConfig
from core.errors import LabError
from core.internal.cli_git import CliGit
from core.internal.cli_winter import CliWinter
from core.internal.stderr_progress import StderrProgress
from core.internal.subprocess_runner import SubprocessRunner
from core.internal.system_clock import SystemClock
from modules.arms.arm_layout import ArmLayout
from modules.arms.arm_service import ArmService
from modules.arms.arm_tree_service import ArmTreeService
from modules.arms.internal.disk_workspace_files import DiskWorkspaceFiles
from modules.arms.internal.file_pins_repository import FilePinsRepository
from modules.arms.pin_service import PinService
from modules.arms.seal_service import SealService
from modules.arms.served_repo_service import ServedRepoService
from modules.arms.settings import ArmSettings
from modules.arms.source_service import SourceService
from modules.experiment.internal.file_trial_repository import FileTrialRepository
from modules.experiment.model import Experiment
from modules.experiment.results_layout import ResultsLayout
from modules.report.internal.disk_report_files import DiskReportFiles
from modules.report.report_data import ReportData
from modules.report.report_service import ReportService
from modules.sessions.harness import Harnesses
from modules.sessions.internal.claude_harness import ClaudeHarness
from modules.sessions.internal.file_claude_session_store import FileClaudeSessionStore
from modules.sessions.internal.opencode_harness import OpencodeHarness
from modules.sessions.internal.sqlite_opencode_store import SqliteOpencodeStore
from modules.sessions.latch_service import LatchService
from modules.sessions.session_launcher import SessionLauncher
from modules.sessions.settings import ClaudeSettings, OpencodeSettings
from modules.sessions.transcript_service import TranscriptService
from modules.trials.internal.disk_bench_files import DiskBenchFiles
from modules.trials.internal.stdout_trial_reporter import StdoutTrialReporter
from modules.trials.leak_scan import LeakScan
from modules.trials.probe_service import ProbeService
from modules.trials.trial_env_service import TrialEnvService
from modules.trials.trial_service import TrialService


class Container:
    """What needs no experiment: the seams to the machine, and the commands over saved trials."""

    def __init__(self, host: HostConfig, types: Mapping[str, WiringFactory]) -> None:
        self._host = host
        self._types = types
        self.runner = SubprocessRunner(host.environ)
        self.git = CliGit(self.runner, host.environ)
        self.winter = CliWinter(self.runner, host.environ)
        self.clock = SystemClock()
        self.progress = StderrProgress()
        self.trials = FileTrialRepository()
        self.claude_store = FileClaudeSessionStore(host.claude_config_dir)
        self.opencode_store = SqliteOpencodeStore(host.opencode_database)

    def experiment(self, name: str) -> ExperimentContainer:
        config = ExperimentConfig.load(LabConfig.find(self._host.cwd), name)
        if (wire := self._types.get(config.kind)) is None:
            raise LabError(f"{config.name} is of kind {config.kind!r}; the driver knows {', '.join(self._types)}")
        return ExperimentContainer(self, config, wire)

    def harnesses(self, claude: ClaudeSettings, opencode: OpencodeSettings) -> Harnesses:
        return Harnesses(ClaudeHarness(claude, self.claude_store), OpencodeHarness(opencode, self.opencode_store))

    def launcher(self, *, account_connectors: bool = False) -> SessionLauncher:
        return SessionLauncher(self.runner, self._host.environ, account_connectors=account_connectors)

    @cached_property
    def transcripts(self) -> TranscriptService:
        return TranscriptService(self.harnesses(ClaudeSettings(), OpencodeSettings()), self.trials)

    @cached_property
    def latches(self) -> LatchService:
        return LatchService(self.launcher(), self.claude_store)


class ExperimentContainer:
    """One experiment's services, each built when first asked for."""

    def __init__(self, shared: Container, config: ExperimentConfig, wire: WiringFactory) -> None:
        self.shared = shared
        self.config = config
        self.wiring: ITypeWiring = wire(self)

    @property
    def experiment(self) -> Experiment:
        return self.config.experiment

    @cached_property
    def results(self) -> ResultsLayout:
        return ResultsLayout(self.experiment, self.config.directory / "results")

    @cached_property
    def arm_layout(self) -> ArmLayout:
        return ArmLayout(self.config.lab.root, self.experiment.name, self._arm_settings.workspace)

    @cached_property
    def served_repos(self) -> ServedRepoService:
        return ServedRepoService(self._arm_settings, self.arm_layout, self._source, self.shared.git, self._pins)

    @cached_property
    def pinning(self) -> PinService:
        return PinService(
            self.experiment,
            self._arm_settings,
            self.arm_layout,
            self.results,
            self.shared.trials,
            self._source,
            self._arm_trees,
            self.shared.git,
            self.shared.winter,
            self._workspace_files,
            self._pins,
            self.shared.progress,
        )

    @cached_property
    def arms(self) -> ArmService:
        shared, settings, served = self.shared, self._arm_settings, self.served_repos
        sealing = SealService(settings, self.arm_layout, shared.git, self._workspace_files, served, shared.progress)
        return ArmService(
            self.experiment,
            settings,
            self.arm_layout,
            self.results,
            self._source,
            self._arm_trees,
            sealing,
            shared.git,
            shared.winter,
            self._workspace_files,
            self._pins,
            shared.progress,
        )

    @cached_property
    def harnesses(self) -> Harnesses:
        return self.shared.harnesses(self.config.claude_settings(self.wiring.traits), self.config.opencode_settings)

    @cached_property
    def launcher(self) -> SessionLauncher:
        return self.shared.launcher(account_connectors=self.config.account_connectors)

    @cached_property
    def bench_files(self) -> DiskBenchFiles:
        return DiskBenchFiles()

    @cached_property
    def leak_scan(self) -> LeakScan:
        return LeakScan(self.experiment.name, self.config.lab.root, self.config.trial_settings.leaks)

    @cached_property
    def trial_envs(self) -> TrialEnvService:
        return TrialEnvService(
            self.config.bench_settings(self.wiring.traits),
            self.arm_layout,
            self.served_repos,
            self.shared.git,
            self.shared.winter,
            self.bench_files,
            self.shared.runner,
        )

    @cached_property
    def trial_runner(self) -> TrialService:
        return TrialService(
            self.experiment,
            self.config.trial_settings,
            self.harnesses,
            self.launcher,
            self.trial_envs,
            self.leak_scan,
            self.wiring.assessor,
            StdoutTrialReporter(),
            self.shared.trials,
            self.shared.git,
            self.shared.winter,
            self.bench_files,
            self.shared.clock,
        )

    @cached_property
    def probe(self) -> ProbeService:
        return ProbeService(self.harnesses, self.launcher, self.trial_envs, self.trial_runner)

    def report(self, out: Path) -> ReportService:
        files, content = DiskReportFiles(self.results, out), self.wiring.report_content
        data = ReportData(self.experiment, self.results, content, self.shared.trials, files, self.shared.clock)
        return ReportService(content, data, files)

    @cached_property
    def _arm_settings(self) -> ArmSettings:
        return self.config.arm_settings

    @cached_property
    def _pins(self) -> FilePinsRepository:
        return FilePinsRepository(self.config.directory)

    @cached_property
    def _workspace_files(self) -> DiskWorkspaceFiles:
        return DiskWorkspaceFiles()

    @cached_property
    def _source(self) -> SourceService:
        return SourceService(self.arm_layout, self.shared.git, self.shared.winter, self._workspace_files)

    @cached_property
    def _arm_trees(self) -> ArmTreeService:
        return ArmTreeService(self._arm_settings, self.arm_layout, self.shared.git, self._pins, self.served_repos)
