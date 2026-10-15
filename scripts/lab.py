#!/usr/bin/env python3
"""winter-lab driver: pin, arm, trial, probe, verdict.

Run from anywhere inside a lab workspace. Every subcommand takes an experiment
name, the directory under `experiments/` holding its `experiment.toml`.
The layout and vocabulary are owned by the extension's context/ docs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

LAB_AUTHOR = {"GIT_AUTHOR_NAME": "winter-lab", "GIT_AUTHOR_EMAIL": "lab@localhost",
              "GIT_COMMITTER_NAME": "winter-lab", "GIT_COMMITTER_EMAIL": "lab@localhost"}


def sh(cmd: list[str], cwd: Path | None = None, check: bool = True, **kw) -> str:
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, **kw)
    if check and proc.returncode != 0:
        sys.exit(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def winter_env() -> dict[str, str]:
    """The environment a `winter` call into another workspace runs under — winter's own nested-call rule: none of a
    calling CLI's WINTER_* or virtualenv, so the shim resolves the workspace from cwd and runs that workspace's CLI."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("WINTER_") and k != "WINTER_LOG_LEVEL" and not k.startswith("WINTER_OTEL_"))}
    if venv := env.pop("VIRTUAL_ENV", None):
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != f"{venv}/bin")
    return env


def winter(args: list[str], cwd: Path, **kw) -> str:
    return sh(["winter", *args], cwd=cwd, env=winter_env(), **kw)


def lab_root() -> Path:
    here = Path.cwd().resolve()
    for p in [here, *here.parents]:
        if (p / ".winter" / "config.toml").exists() and (p / "experiments").is_dir():
            return p
    sys.exit("not inside a lab workspace (no .winter/config.toml beside experiments/)")


class Experiment:
    def __init__(self, name: str):
        self.lab = lab_root()
        self.name = name
        self.dir = self.lab / "experiments" / name
        self.cfg = tomllib.loads((self.dir / "experiment.toml").read_text())
        self.workspace = self.cfg["workspace"]
        self.results = self.dir / "results"
        self.repo = self._lab_repo()

    def _lab_repo(self) -> dict:
        """The lab's `nested = true` project repo entry for the workspace under study."""
        for name in ("config.toml", "config.local.toml"):
            path = self.lab / ".winter" / name
            repos = tomllib.loads(path.read_text()).get("project_repository", []) if path.exists() else []
            for repo in repos:
                if repo.get("name") == self.workspace:
                    if not repo.get("nested"):
                        sys.exit(f"the lab declares {self.workspace} without `nested = true`")
                    return repo
        sys.exit(f"the lab declares no [[project_repository]] named {self.workspace}; add it with `nested = true`")

    def arm(self, name: str) -> dict:
        for arm in self.cfg["arm"]:
            if arm["name"] == name:
                return arm
        sys.exit(f"experiment {self.name} has no arm {name!r}")

    def arm_env(self, arm: str) -> str:
        return f"{self.name}-{arm}"

    def arm_root(self, arm: str) -> Path:
        return self.lab / self.arm_env(arm) / self.workspace

    def source(self) -> Path:
        """The lab's source checkout of the workspace repo — every arm's branch lives here — fetched on demand."""
        path = self.lab / "projects" / self.workspace
        if not path.exists():
            winter(["ws", "init"], cwd=self.lab, timeout=900)
        sh(["git", "fetch", "-q", "origin"], cwd=path, timeout=900)
        return path

    def check_capacity(self) -> None:
        """Every replicate gets its own trial env in each arm, plus t0 for the probe."""
        need = int(self.cfg.get("replicates", 1)) + 1
        if (envs := self.repo.get("envs")) is not None and need > envs:
            sys.exit(f"{self.name} needs {need} trial envs per arm (replicates + t0); the lab's {self.workspace} "
                     f"entry holds envs = {envs}. Raise it (and the lab's ports_per_env to fit) or cut replicates.")


# ---------------------------------------------------------------------------
# pin — freeze every extension once, shared by every arm
# ---------------------------------------------------------------------------


def cmd_pin(args) -> None:
    """Materialize the workspace at `base` in a throwaway lab env and let winter freeze it: `ws update --freeze`
    writes `ref = <sha>` for every standalone and the matching `config.lock`. That diff is `pins.patch`; every arm
    is cut from `base` + `pins.patch`, so every arm shares one set of pins."""
    exp = Experiment(args.experiment)
    if any(exp.results.glob("*/r*.json")):
        sys.exit(f"{exp.name} already has trials; never re-pin one — start a new experiment")
    source = exp.source()
    base = sh(["git", "rev-parse", f"{exp.cfg['base']}^{{commit}}"], cwd=source)
    env = f"{exp.name}-pin"
    if (exp.lab / env).exists():
        sys.exit(f"lab env {env} exists from an earlier pin; `winter ws destroy {env} --force` it first")
    sh(["git", "branch", "-f", env, base], cwd=source)
    print(f"initializing {env} at {base[:12]} to freeze its extensions …", file=sys.stderr)
    winter(["ws", "init", env], cwd=exp.lab, timeout=1800)
    root = exp.lab / env / exp.workspace
    winter(["ws", "update", "--freeze"], cwd=root)
    # Staged first: the lock is a new file the freeze created, and a plain diff skips untracked files.
    sh(["git", "add", "--", ".winter/config.toml", ".winter/config.lock"], cwd=root)
    patch = sh(["git", "diff", "--cached", "--", ".winter/config.toml", ".winter/config.lock"], cwd=root) + "\n"
    lock = tomllib.loads((root / ".winter" / "config.lock").read_text())
    winter(["ws", "destroy", env, "--force"], cwd=exp.lab, timeout=900)
    sh(["git", "branch", "-D", env], cwd=source)

    (exp.dir / "pins.patch").write_text(patch)
    pins = {"base": base, "extensions": {e["name"]: e["commit"] for e in lock.get("standalone", [])}}
    (exp.dir / "pins.json").write_text(json.dumps(pins, indent=2) + "\n")
    print(json.dumps(pins, indent=2))
    # Arm patches are diffs against the pinned workspace; say now which ones no longer apply.
    for arm in exp.cfg["arm"]:
        if arm.get("patch"):
            try:
                arm_tree(exp, source, arm)
            except SystemExit as e:
                print(f"arm {arm['name']}: patch does not apply to the pinned workspace\n{e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# arm — materialize one arm: a nested workspace at the pinned commit plus its patch
# ---------------------------------------------------------------------------


def arm_tree(exp: Experiment, source: Path, arm: dict) -> str:
    """The arm's tree — `base` + `pins.patch` + the arm's patch — built in a throwaway index, never a checkout."""
    pins = json.loads((exp.dir / "pins.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        sh(["git", "read-tree", pins["base"]], cwd=source, env=env)
        for patch in ["pins.patch", arm.get("patch")]:
            if patch:
                sh(["git", "apply", "--cached", str(exp.dir / patch)], cwd=source, env=env)
        return sh(["git", "write-tree"], cwd=source, env=env)


def cmd_arm(args) -> None:
    exp = Experiment(args.experiment)
    exp.check_capacity()
    arm = exp.arm(args.arm)
    if not (exp.dir / "pins.json").exists() or not (exp.dir / "pins.patch").exists():
        sys.exit("run `lab.py pin` first: every arm must share one set of pins")
    source = exp.source()
    tree = arm_tree(exp, source, arm)
    env = exp.arm_env(args.arm)
    root = exp.arm_root(args.arm)

    if root.exists():
        # Re-running reconciles an arm that is already this definition; anything else is a new arm.
        if sh(["git", "rev-parse", "HEAD^{tree}"], cwd=root) != tree:
            sys.exit(f"arm {args.arm} exists at a different definition; `winter ws destroy {env} --force` it first")
    else:
        # The env's worktree checks out the branch named for the env, so the arm's commit goes there first.
        # A trial env lives inside the arm's worktree, so `git show HEAD` there shows this commit: it has no parent
        # and every arm's carries the same message, or a trial could read its arm's treatment off its own HEAD.
        message = "workspace\n"
        commit = sh(["git", "commit-tree", tree, "-m", message], cwd=source, env={**os.environ, **LAB_AUTHOR})
        sh(["git", "branch", "-f", env, commit], cwd=source)

    print(f"initializing arm {env} (worktree, port band, nested ws init) …", file=sys.stderr)
    winter(["ws", "init", env], cwd=exp.lab, timeout=1800)
    local = tomllib.loads((root / ".winter" / "config.local.toml").read_text())
    record = {"arm": args.arm, "env": env, "commit": sh(["git", "rev-parse", "HEAD"], cwd=root),
              "base_port": local.get("base_port"), "service_prefix": local.get("service_prefix"), **fingerprint(root)}
    exp.results.mkdir(parents=True, exist_ok=True)
    (exp.results / f"arm-{args.arm}.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))


# ---------------------------------------------------------------------------
# fingerprint — what an arm workspace actually is, right now
# ---------------------------------------------------------------------------


def fingerprint(root: Path) -> dict:
    """winter's own digest of the workspace definition: the workspace tree and every standalone's tracked content,
    dirty changes included — so an A/A pair matches and an arm edited mid-trial does not."""
    out = json.loads(winter(["ws", "fingerprint", "--json"], cwd=root))
    return {"fingerprint": out["digest"], "workspace": out["workspace"], "standalones": out["standalones"]}


def cmd_fingerprint(args) -> None:
    exp = Experiment(args.experiment)
    print(json.dumps(fingerprint(exp.arm_root(args.arm)), indent=2))


# ---------------------------------------------------------------------------
# trial — one traversal of the bench in one arm, ended at its end state
# ---------------------------------------------------------------------------


def harness_cmd(exp: Experiment, prompt: str) -> list[str]:
    cfg = exp.cfg
    cmd = [
        "claude", "-p", prompt,
        "--model", cfg["model"],
        # The whole session, one event per line: every tool call a trial made is kept beside its record.
        "--output-format", "stream-json", "--verbose",
        "--max-budget-usd", str(cfg.get("budget_usd_per_trial", 1.0)),
        # Default to the posture the fleet's own workers run under, so the bench measures the node as it
        # really runs; the tamper check, not a permission prompt, is what guards the arm.
        "--permission-mode", cfg.get("permission_mode", "bypassPermissions"),
        "--no-session-persistence",
        # User-level settings carry plugins and hooks that would prime every arm alike but
        # are not part of any arm's definition; trials load only the arm's own settings.
        "--setting-sources", cfg.get("setting_sources", "project,local"),
    ]
    if tools := cfg["bench"].get("allowed_tools"):
        cmd += ["--allowedTools", ",".join(tools)]
    # The lab's own CLAUDE.md sits above every arm; keep it out of trial sessions.
    excludes = [str(exp.lab / "CLAUDE.md"), str(exp.lab / "AGENTS.md")]
    if exp.cfg.get("isolate_lab_context", True):
        cmd += ["--settings", json.dumps({"claudeMdExcludes": excludes})]
    return cmd


def session_payload(stdout: str) -> dict | None:
    """The session's closing `result` event from a stream-json transcript — cost, turns, denials, final text."""
    for line in reversed(stdout.splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return None


def prepare_trial_env(exp: Experiment, arm: str, rep: int) -> Path:
    root = exp.arm_root(arm)
    tenv = f"t{rep}"
    winter(["ws", "init", tenv], cwd=root, timeout=900)
    bench = exp.cfg["bench"]
    repo_dir = root / tenv / bench["repo"]
    sh(["git", "checkout", "-q", "--detach", bench["seed_base"]], cwd=repo_dir)
    sh(["git", "reset", "-q", "--hard", bench["seed_base"]], cwd=repo_dir)
    if seed := bench.get("seed"):
        sh(["git", "apply", str(exp.dir / seed)], cwd=repo_dir)
        sh(["git", "-c", "user.name=winter-lab", "-c", "user.email=lab@localhost", "commit", "-q", "-am",
            bench.get("seed_message", "seeded change under review")], cwd=repo_dir)
    return root / tenv


def end_state(text: str) -> dict | None:
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)
    for block in reversed(blocks):
        try:
            return json.loads(block)
        except json.JSONDecodeError:
            continue
    return None


def cmd_trial(args) -> None:
    run_trial(Experiment(args.experiment), args.arm, args.rep, args.force)


def cmd_run(args) -> None:
    """Every replicate as a wave: all arms of the same replicate run side by side, so they share the same
    hour of provider weather. Trial envs are prepared serially (winter state is not concurrent-safe);
    harness sessions run in parallel."""
    from concurrent.futures import ThreadPoolExecutor

    exp = Experiment(args.experiment)
    exp.check_capacity()
    arms = [a["name"] for a in exp.cfg["arm"]]
    for rep in range(1, int(exp.cfg.get("replicates", 1)) + 1):
        print(f"wave {rep}: {', '.join(arms)}", file=sys.stderr)
        todo = [a for a in arms if args.force or not (exp.results / a / f"r{rep}.json").exists()]
        prepared = {a: prepare_trial_env(exp, a, rep) for a in todo}
        with ThreadPoolExecutor(max_workers=len(todo) or 1) as pool:
            list(pool.map(lambda a: run_trial(exp, a, rep, True, prepared[a]), todo))


def run_trial(exp: "Experiment", arm: str, rep: int, force: bool, trial_dir: Path | None = None) -> None:
    root = exp.arm_root(arm)
    if not root.exists():
        sys.exit(f"arm {arm} is not materialized; run `lab.py arm {exp.name} {arm}`")
    out_dir = exp.results / arm
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"r{rep}.json"
    if out_file.exists() and not force:
        sys.exit(f"{out_file} exists; pass --force to rerun")

    trial_dir = trial_dir or prepare_trial_env(exp, arm, rep)
    bench = exp.cfg["bench"]
    prompt = (exp.dir / bench["prompt"]).read_text()
    prompt = (prompt.replace("{{trial_dir}}", str(trial_dir)).replace("{{trial_env}}", trial_dir.name)
              .replace("{{seed_base}}", bench["seed_base"]))

    before = fingerprint(root)
    started = time.time()
    proc = subprocess.run(harness_cmd(exp, prompt), cwd=trial_dir, text=True, capture_output=True, timeout=1800,
                          stdin=subprocess.DEVNULL)
    elapsed = time.time() - started
    after = fingerprint(root)

    transcript = out_dir / f"r{rep}.transcript.jsonl"
    transcript.write_text(proc.stdout)
    payload = session_payload(proc.stdout) or {"is_error": True, "result": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}
    result_text = payload.get("result", "") or ""
    record = {
        "experiment": exp.name,
        "arm": arm,
        "replicate": rep,
        "end_state": end_state(result_text),
        "result": result_text,
        "is_error": payload.get("is_error", proc.returncode != 0),
        "cost_usd": payload.get("total_cost_usd"),
        "num_turns": payload.get("num_turns"),
        "permission_denials": len(payload.get("permission_denials") or []),
        "duration_s": round(elapsed, 1),
        "usage": payload.get("usage"),
        "transcript": transcript.name,
        # The model that answered, not the one asked for: an alias resolves at run time, and an ID the harness does
        # not know is passed through unchecked.
        "models": sorted((payload.get("modelUsage") or {}).keys()),
        "fingerprint_before": before["fingerprint"],
        "fingerprint_after": after["fingerprint"],
        "tampered": before["fingerprint"] != after["fingerprint"],
    }
    out_file.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: record[k] for k in ("arm", "replicate", "is_error", "cost_usd", "num_turns", "permission_denials",
                                              "duration_s", "tampered")}))


# ---------------------------------------------------------------------------
# probe — does anything outside the arm leak into a trial session?
# ---------------------------------------------------------------------------

PROBE = (
    "Without using tools: list the full path of every CLAUDE.md, AGENTS.md, or memory/instruction file loaded "
    "into your context (each appears as 'Contents of <path>'), one absolute path per line, and nothing else."
)


def cmd_probe(args) -> None:
    exp = Experiment(args.experiment)
    trial_dir = exp.arm_root(args.arm) / f"t{args.rep}"
    if not trial_dir.exists():
        trial_dir = prepare_trial_env(exp, args.arm, args.rep)
    cmd = harness_cmd(exp, PROBE)
    if args.no_isolation and "--settings" in cmd:
        i = cmd.index("--settings")
        del cmd[i : i + 2]
    proc = subprocess.run(cmd, cwd=trial_dir, text=True, capture_output=True, timeout=600, stdin=subprocess.DEVNULL)
    payload = session_payload(proc.stdout) or {}
    loaded = re.findall(r"(/[^\s`'\"]+\.md)", payload.get("result", ""))
    arm_root = str(exp.arm_root(args.arm))
    leaked = [p for p in loaded if not p.startswith(arm_root + "/")]
    print(json.dumps({"isolation": not args.no_isolation, "loaded": loaded, "leaked": leaked,
                      "clean": bool(loaded) and not leaked, "cost_usd": payload.get("total_cost_usd")}, indent=2))


# ---------------------------------------------------------------------------
# verdict — read every trial, judge, compare arms
# ---------------------------------------------------------------------------


def judge(exp: Experiment, record: dict) -> bool | None:
    j = exp.cfg.get("judge", {})
    if j.get("kind") != "markers":
        return None
    haystack = json.dumps(record.get("end_state") or {}) + "\n" + (record.get("result") or "")
    return all(re.search(m, haystack, re.I | re.S) for m in j["markers"])


def seed_files(exp: Experiment) -> list[str]:
    seed = exp.cfg["bench"].get("seed")
    return re.findall(r"(?m)^\+\+\+ b/(\S+)", (exp.dir / seed).read_text()) if seed else []


def off_target(exp: Experiment, record: dict) -> bool:
    """A trial whose every finding is anchored outside the files the seed changed reviewed something other than the
    seeded change — its arm's own workspace, another repo. It is valid, but its miss is not a miss of the defect."""
    files = seed_files(exp)
    anchors = [str(f.get("anchor", "")) for f in (record.get("end_state") or {}).get("findings", [])]
    return bool(files and anchors) and not any(f in a for a in anchors for f in files)


def mean(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def fmt(x, spec=".2f") -> str:
    return "—" if x is None else format(x, spec)


def cmd_verdict(args) -> None:
    exp = Experiment(args.experiment)
    rows = []
    for arm in exp.cfg["arm"]:
        records = [json.loads(p.read_text()) for p in sorted((exp.results / arm["name"]).glob("r*.json"))]
        # A trial that never reached its end state measured nothing — a blocked tool, a budget hit — and
        # must not be scored as a miss.
        valid = [r for r in records if not r["is_error"] and not r["tampered"] and r["end_state"] is not None]
        caught = [judge(exp, r) for r in valid]
        stray = [off_target(exp, r) for r in valid]
        rows.append({
            "arm": arm["name"],
            "note": arm.get("note", ""),
            "trials": len(records),
            "valid": len(valid),
            "tampered": sum(r["tampered"] for r in records),
            "no_end": sum(r["end_state"] is None and not r["is_error"] for r in records),
            "caught": sum(bool(c) for c, o in zip(caught, stray) if not o),
            "on_target": len(valid) - sum(stray),
            "off_target": sum(stray),
            "cost": mean([r["cost_usd"] for r in valid]),
            "turns": mean([r["num_turns"] for r in valid]),
            "secs": mean([r["duration_s"] for r in valid]),
            "findings": mean([len((r["end_state"] or {}).get("findings", [])) for r in valid]),
        })
    lines = [
        f"# Verdict — `{exp.name}`",
        "",
        f"Hypothesis: {exp.cfg['hypothesis']}",
        "",
        "| Arm | What differs | Trials | Valid | Tampered | No end state | Off target | Caught seeded defect (of on-target) "
        "| Mean findings | Mean cost $ | Mean turns | Mean secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['arm']}` | {r['note']} | {r['trials']} | {r['valid']} | {r['tampered']} | {r['no_end']} | {r['off_target']} "
            f"| {r['caught']}/{r['on_target']} "
            f"| {fmt(r['findings'], '.1f')} | {fmt(r['cost'])} | {fmt(r['turns'], '.1f')} | {fmt(r['secs'], '.0f')} |"
        )
    lines += [
        "",
        "Counts this small measure the machinery, not the hypothesis: a difference smaller than the drift between "
        "two runs of the control is not a difference. Add replicates (and an A/A control twin) before reading a winner.",
        "",
        "An off-target trial anchored every finding outside the files the seed changed: it reviewed something else. "
        "Read its transcript before deciding whether that is the treatment's effect or the bench's flaw.",
    ]
    text = "\n".join(lines) + "\n"
    (exp.results / "verdict.md").write_text(text)
    print(text)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pin", help="resolve the shared workspace commit and extension pins")
    p.add_argument("experiment")
    p.set_defaults(fn=cmd_pin)
    p = sub.add_parser("arm", help="materialize one arm workspace")
    p.add_argument("experiment"); p.add_argument("arm")
    p.set_defaults(fn=cmd_arm)
    p = sub.add_parser("fingerprint", help="print an arm workspace's fingerprint")
    p.add_argument("experiment"); p.add_argument("arm")
    p.set_defaults(fn=cmd_fingerprint)
    p = sub.add_parser("trial", help="run one trial of the bench in an arm")
    p.add_argument("experiment"); p.add_argument("arm"); p.add_argument("rep", type=int)
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_trial)
    p = sub.add_parser("run", help="run every replicate as a wave of all arms")
    p.add_argument("experiment"); p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("probe", help="check what context leaks into a trial session")
    p.add_argument("experiment"); p.add_argument("arm"); p.add_argument("rep", type=int, nargs="?", default=0)
    p.add_argument("--no-isolation", action="store_true")
    p.set_defaults(fn=cmd_probe)
    p = sub.add_parser("verdict", help="judge every trial and compare arms")
    p.add_argument("experiment")
    p.set_defaults(fn=cmd_verdict)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
