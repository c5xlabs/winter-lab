"""Runs one trial."""

from __future__ import annotations

import logging
from pathlib import Path

from core.clock import IClock
from core.errors import LabError
from core.git import IReadGit
from core.process_runner import ProcessResult
from core.winter import Fingerprint, IWinter
from modules.experiment.model import Experiment
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IWriteTrialRepository, SavedSession
from modules.sessions.end_state import end_state
from modules.sessions.harness import Harnesses, IHarness, SessionSummary, ToolCall
from modules.sessions.session_launcher import SessionLauncher
from modules.trials.assessment import Assessment, FinishedTrial, ITrialAssessor, ITrialReporter, TrialTask
from modules.trials.bench_files import IBenchFiles
from modules.trials.leak_scan import LeakScan
from modules.trials.settings import TrialSettings
from modules.trials.trial_env import TrialEnv
from modules.trials.trial_env_service import TrialEnvService

logger = logging.getLogger(__name__)


class TrialService:
    """Runs a trial's session in its env, checks that the arm stayed what it was, has the type judge it, and records
    all of it."""

    def __init__(
        self,
        experiment: Experiment,
        settings: TrialSettings,
        harnesses: Harnesses,
        launcher: SessionLauncher,
        envs: TrialEnvService,
        leaks: LeakScan,
        assessor: ITrialAssessor,
        reporter: ITrialReporter,
        trials: IWriteTrialRepository,
        git: IReadGit,
        winter: IWinter,
        files: IBenchFiles,
        clock: IClock,
    ) -> None:
        self._experiment = experiment
        self._settings = settings
        self._harnesses = harnesses
        self._launcher = launcher
        self._envs = envs
        self._leaks = leaks
        self._assessor = assessor
        self._reporter = reporter
        self._trials = trials
        self._git = git
        self._winter = winter
        self._files = files
        self._clock = clock

    def run(self, task: TrialTask, env: TrialEnv) -> TrialRecord:
        harness = self._harnesses.named(task.cell.choice.harness)
        prompt = self._prompt(task, env)
        before, untracked = self._winter.fingerprint(env.arm_root), self._git.untracked(env.arm_root)
        done, seconds = self._launch(harness, task, env, prompt)
        changed = self._envs.restore(env) if task.shares_env else False
        after, strays = self._winter.fingerprint(env.arm_root), sorted(self._git.untracked(env.arm_root) - untracked)

        session = SavedSession(done.stdout, harness.export(done.stdout) or "")
        self._trials.save_session(task.files, session, prompt)
        calls = harness.tool_calls(session)
        summary = harness.summarize(done.stdout) or _unclosed(done, calls)
        assessed = self._assessor.assess(FinishedTrial(task, env, session, calls, summary.result, changed))
        leaks = self._leaks.leaks(calls, env.arm_root)
        latch = harness.latch(done.stdout)
        record = self._record(task, done, seconds, summary, before, after, strays, leaks, latch, assessed)
        self._trials.save(task.files, record)
        logger.info("trial %s recorded: error %s, void %s", task.files.record, record.is_error, record.is_void)
        self._reporter.finished(record, assessed.summary)
        return record

    def session_dir(self, env: TrialEnv) -> Path:
        """Where a trial's session starts: the arm workspace's root, as a fleet worker does, or the bench's `cwd` for
        one whose real session starts elsewhere. Claude Code loads the memory files of that directory and every one
        above it, so the start decides which reach the session."""
        if not (cwd := self._settings.cwd):
            return env.arm_root
        path = Path(env.fill(cwd)).resolve()
        if not path.is_relative_to(env.arm_root.resolve()):
            raise LabError(f"[bench].cwd {cwd!r} resolves to {path}, outside the arm workspace {env.arm_root}")
        if not self._files.is_dir(path):
            raise LabError(f"[bench].cwd {cwd!r} resolves to {path}, which is not a directory in the trial env")
        return path

    def _prompt(self, task: TrialTask, env: TrialEnv) -> str:
        prompt = env.fill(task.prompt)
        if self._settings.work_item:
            prompt = prompt.replace("{{work_item}}", (self._files.read(self._settings.work_item) or "").strip())
        return prompt

    def _launch(self, harness: IHarness, task: TrialTask, env: TrialEnv, prompt: str) -> tuple[ProcessResult, float]:
        scratch = str(self._files.scratch())  # parallel trials must not share test scratch
        given = {
            **harness.environment(),
            "TMPDIR": scratch,
            # What a fleet's runner exports to every worker session, for a trial that follows instructions naming them.
            "BLIZZARD_TMPDIR": scratch,
            "BLIZZARD_ENV_IDS": env.path.name,
            "BLIZZARD_ENV_WORKDIRS": str(env.path),
        }
        argv, cwd = harness.command(task.cell.choice, prompt), self.session_dir(env)
        started = self._clock.seconds()
        done = self._launcher.launch(argv, cwd, env=given, timeout=self._settings.timeout_s)
        return done, self._clock.seconds() - started

    def _record(
        self,
        task: TrialTask,
        done: ProcessResult,
        seconds: float,
        summary: SessionSummary,
        before: Fingerprint,
        after: Fingerprint,
        strays: list[str],
        leaks: list[str],
        latch: str | None,
        assessed: Assessment,
    ) -> TrialRecord:
        cell = task.cell
        return TrialRecord(
            experiment=self._experiment.name,
            arm=cell.arm.name,
            agent=cell.agent.name if cell.agent else None,
            effort=cell.choice.effort,
            replicate=task.replicate,
            end_state=end_state(summary.result),
            result=summary.result,
            is_error=not done.ok if summary.is_error is None else summary.is_error,
            cost_usd=summary.cost_usd,
            unpriced_models=summary.unpriced_models,
            num_turns=summary.num_turns,
            segments=summary.segments,
            permission_denials=summary.permission_denials,
            duration_s=round(seconds, 1),
            usage=summary.usage,
            transcript=task.files.transcript.name,
            model_usage=summary.model_usage,
            subagents=summary.subagents,
            models=sorted(summary.model_usage or {}),
            fingerprint_before=before.digest,
            fingerprint_after=after.digest,
            strays=strays,
            tampered=before.digest != after.digest or bool(strays),
            leaks=leaks,
            reached=assessed.reached,
            graded=assessed.graded,
            atis_latch=latch,
            extra=assessed.extra,
        )


def _unclosed(done: ProcessResult, calls: list[ToolCall]) -> SessionSummary:
    """A session that never closed: an error, with the end of what it printed kept for whoever looks."""
    logger.warning("session never closed, exit %d: %s", done.exit_code, done.stderr[-500:])
    return SessionSummary(
        result=done.stdout[-4000:], is_error=True, subagents=sum(c.tool in ("Agent", "Task") for c in calls)
    )
