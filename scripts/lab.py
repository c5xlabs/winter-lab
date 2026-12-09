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
        self._load_scenario()
        self.workspace = self.cfg["workspace"]
        self.results = self.dir / "results"
        self.repo = self._lab_repo()

    def _load_scenario(self) -> None:
        """`[bench].scenario` names a frozen input shared between experiments, `scenarios/<name>/scenario.toml`. Its keys
        are the bench's defaults, its `seed` and `work_item` files resolved beside it."""
        bench = self.cfg["bench"]
        if not (name := bench.get("scenario")):
            return
        root = self.lab / "scenarios" / name
        scenario = tomllib.loads((root / "scenario.toml").read_text())
        for key in ("seed", "work_item"):
            if key in scenario:
                scenario[key] = str(root / scenario[key])
        self.cfg["bench"] = {**scenario, **bench}
        judge = self.cfg.setdefault("judge", {})
        judge["leaks"] = [*judge.get("leaks", []), *scenario.get("leaks", [])]

    def setting(self, arm: str, key: str, default=None):
        """A session setting — `harness`, `model`, `effort` — as the arm gives it, else the experiment."""
        return self.arm(arm).get(key, self.cfg.get(key, default))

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
    if as_of := exp.cfg["bench"].get("as_of"):
        pin_as_of(root, as_of)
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


def default_branch(repo: Path) -> str:
    """The remote branch a checkout tracks as its mainline — `origin/HEAD`, else `origin/master`."""
    head = sh(["git", "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=repo, check=False)
    return head or "origin/master"


def as_of_commit(repo: Path, as_of: str) -> str:
    """The mainline commit a repo stood at the instant `as_of` — first-parent, so a branch merged later whose
    commits carry earlier dates does not count."""
    return sh(["git", "rev-list", "-1", "--first-parent", f"--before={as_of}", default_branch(repo)], cwd=repo)


def pin_as_of(root: Path, as_of: str) -> None:
    """Move every frozen extension pin back to the commit its mainline stood at `as_of`, so a replayed bench reads
    the harness as it was when the work began, not as it is now. The freeze wrote each standalone's sha into both
    `config.toml` (`ref`) and `config.lock` (`ref`, `commit`); each is replaced in place."""
    config = tomllib.loads((root / ".winter" / "config.toml").read_text())
    lock = tomllib.loads((root / ".winter" / "config.lock").read_text())
    paths = {s["name"]: s.get("path", s["name"]) for s in config.get("standalone_repository", [])}
    texts = {name: (root / ".winter" / name).read_text() for name in ("config.toml", "config.lock")}
    for entry in lock.get("standalone", []):
        repo = root / paths[entry["name"]]
        then = as_of_commit(repo, as_of)
        if not then:
            # Younger than the replayed work: no version of it existed then, so it stays as the freeze found it.
            print(f"  {entry['name']}: no commit before {as_of}; kept at {entry['commit'][:10]}", file=sys.stderr)
            continue
        if then != entry["commit"]:
            print(f"  {entry['name']}: {entry['commit'][:10]} -> {then[:10]} (as of {as_of})", file=sys.stderr)
            texts = {k: v.replace(entry["commit"], then) for k, v in texts.items()}
    for name, text in texts.items():
        (root / ".winter" / name).write_text(text)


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
    if exp.cfg.get("subagents_follow_arm"):
        bind_subagents(exp, args.arm)
    if exp.cfg["bench"].get("as_of"):
        seal_arm(exp, args.arm)
    local = tomllib.loads((root / ".winter" / "config.local.toml").read_text())
    record = {"arm": args.arm, "env": env, "commit": sh(["git", "rev-parse", "HEAD"], cwd=root),
              "base_port": local.get("base_port"), "service_prefix": local.get("service_prefix"), **fingerprint(root)}
    exp.results.mkdir(parents=True, exist_ok=True)
    (exp.results / f"arm-{args.arm}.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))


def bind_subagents(exp: Experiment, arm: str) -> None:
    """Point every agent the arm's extensions install at the arm's own model and effort, in the arm's
    `config.local.toml`, so a session that delegates still measures only its arm's model."""
    root = exp.arm_root(arm)
    vendor = exp.setting(arm, "harness", "claude")
    model, effort = exp.setting(arm, "model"), exp.setting(arm, "effort")
    profile = f'model = "{model}"' + (f', effort = "{effort}"' if effort else "")
    names = set()
    for path in [*root.glob(".winter/ext/*/agents/*.md"), *root.glob("agents/*.md")]:
        front = path.read_text().split("---")[1:2]
        found = re.search(r"(?m)^name:\s*[\"']?([\w-]+)", front[0]) if front else None
        names.add(found.group(1) if found else path.stem)
    local = root / ".winter" / "config.local.toml"
    text = local.read_text() if local.exists() else ""
    if "[agent_model_overrides" not in text:
        text += "".join(f"\n[agent_model_overrides.{n}]\n{vendor} = {{ {profile} }}\n" for n in sorted(names))
        local.write_text(text)
    winter(["ws", "init"], cwd=root, timeout=1800)


def seal_repo(repo: Path, cut: str, bare: Path) -> None:
    """Leave `repo` holding only `cut` and its ancestors: its one branch (or detached HEAD) at `cut`, every other ref,
    reflog and stash dropped, unreachable objects pruned, and `origin` pointed at a bare repo carrying the same cut —
    so neither `git log --all` nor a `fetch` reaches anything later."""
    branch = sh(["git", "symbolic-ref", "-q", "--short", "HEAD"], cwd=repo, check=False)
    bare.parent.mkdir(parents=True, exist_ok=True)
    if not bare.exists():
        sh(["git", "init", "-q", "--bare", str(bare)])
    sh(["git", "push", "-q", "--force", str(bare), f"{cut}:refs/heads/{branch or 'master'}"], cwd=repo)
    if branch:
        sh(["git", "checkout", "-q", "-f", "-B", branch, cut], cwd=repo)
    else:
        sh(["git", "checkout", "-q", "-f", "--detach", cut], cwd=repo)
    keep = f"refs/heads/{branch}" if branch else None
    for ref in sh(["git", "for-each-ref", "--format=%(refname)"], cwd=repo).splitlines():
        if ref != keep:
            sh(["git", "update-ref", "-d", ref], cwd=repo)
    sh(["git", "remote", "set-url", "origin", str(bare)], cwd=repo)
    sh(["git", "fetch", "-q", "--prune", "--no-tags", "origin"], cwd=repo)
    sh(["git", "remote", "set-head", "origin", branch or "master"], cwd=repo)
    sh(["git", "reflog", "expire", "--expire=now", "--all"], cwd=repo)
    sh(["git", "gc", "-q", "--prune=now"], cwd=repo, timeout=900)


def seal_arm(exp: Experiment, arm: str) -> None:
    """Cut every repo in an arm at the bench's `as_of` instant, for a bench that replays real past work: the bench
    repo at `seed_base`, every other project repo at its mainline as of then, every extension at its pin. A trial can
    otherwise read the real fix one `git log --all` away. The bare repos each `origin` now names sit in the lab env,
    beside the arm's workspace, never inside it."""
    bench = exp.cfg["bench"]
    root = exp.arm_root(arm)
    sealed = exp.lab / exp.arm_env(arm) / "sealed"
    repos = [(p, bench["seed_base"] if p.name == bench["repo"] else None) for p in sorted((root / "projects").iterdir())]
    repos += [(p, "HEAD") for p in sorted((root / ".winter" / "ext").iterdir())]
    for repo, cut in repos:
        if not (repo / ".git").exists():
            continue
        cut = sh(["git", "rev-parse", f"{cut or as_of_commit(repo, bench['as_of'])}^{{commit}}"], cwd=repo)
        seal_repo(repo, cut, sealed / f"{repo.parent.name}-{repo.name}.git")
        later = sh(["git", "log", "--all", "--oneline", f"--since={bench['as_of']}"], cwd=repo)
        print(f"  sealed {repo.relative_to(root)} at {cut[:10]}"
              + (f" — {len(later.splitlines())} commits dated after as_of remain reachable" if later else ""),
              file=sys.stderr)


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


def harness_cmd(exp: Experiment, arm: str, prompt: str) -> list[str]:
    model, effort = exp.setting(arm, "model"), exp.setting(arm, "effort")
    if exp.setting(arm, "harness", "claude") == "opencode":
        # A private server, so the trial's environment reaches it; effort is OpenCode's model variant.
        return ["opencode", "run", "--standalone", "--auto", "--format", "json",
                "--model", model + (f"#{effort}" if effort else ""), prompt]
    cfg = exp.cfg
    cmd = [
        "claude", "-p", prompt,
        "--model", model,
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
    if effort:
        cmd += ["--effort", effort]
    if denied := cfg.get("disallowed_tools"):
        cmd += ["--disallowedTools", ",".join(denied)]
    if tools := cfg["bench"].get("allowed_tools"):
        cmd += ["--allowedTools", ",".join(tools)]
    # The lab's own CLAUDE.md sits above every arm; keep it out of trial sessions.
    excludes = [str(exp.lab / "CLAUDE.md"), str(exp.lab / "AGENTS.md")]
    if exp.cfg.get("isolate_lab_context", True):
        cmd += ["--settings", json.dumps({"claudeMdExcludes": excludes})]
    return cmd


def opencode_payload(stdout: str, prices: dict) -> dict | None:
    """An OpenCode run in the shape of Claude Code's `result` event. The event stream carries only the top session, so
    tokens come from OpenCode's store, summed over that session and every session it spawned. On a subscription
    OpenCode reports no cost; `[prices."<model>"]` (per MTok: input, cache_read, cache_write, output) prices the tokens."""
    import sqlite3

    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("sessionID"):
            events.append(event)
    if not events:
        return None
    texts = [e["part"].get("text", "") for e in events if e.get("type") == "text"]
    text = next((t for t in reversed(texts) if end_state(t)), texts[-1] if texts else "")
    db = sqlite3.connect(f"file:{Path.home()}/.local/share/opencode/opencode.db?mode=ro", uri=True)
    rows = db.execute(
        "with recursive t(id) as (select ? union select s.id from session_v2 s join t on s.parent_id = t.id) "
        "select s.model, s.tokens_input, s.tokens_output, s.tokens_reasoning, s.tokens_cache_read, s.tokens_cache_write "
        "from session_v2 s join t using (id)", (events[0]["sessionID"],)).fetchall()
    db.close()
    usage: dict[str, dict] = {}
    cost: float | None = 0.0
    for raw, *tokens in rows:
        m = json.loads(raw or "{}")
        name = f"{m.get('providerID')}/{m.get('id')}"
        total = usage.setdefault(name, dict.fromkeys(("input", "output", "reasoning", "cache_read", "cache_write"), 0))
        for key, n in zip(total, tokens):
            total[key] += n
    for name, t in usage.items():
        p = prices.get(name)
        cost = None if p is None or cost is None else cost + (
            t["input"] * p["input"] + t["cache_read"] * p["cache_read"] + t["cache_write"] * p["cache_write"]
            + (t["output"] + t["reasoning"]) * p["output"]) / 1e6
    return {"result": text, "is_error": any(e.get("type") == "error" for e in events) and not end_state(text),
            "total_cost_usd": cost, "num_turns": sum(e.get("type") == "step_finish" for e in events),
            "modelUsage": usage, "segments": 1, "subagents": len(rows) - 1}


def session_payload(stdout: str) -> dict | None:
    """The session's closing `result` event from a stream-json transcript — cost, turns, denials, final text. A session
    that backgrounded a command is woken again by its completion and emits a `result` per wake; cost and usage in each
    are cumulative, but `num_turns` counts only its own segment, so the turns are summed."""
    results = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            results.append(event)
    if not results:
        return None
    # A wake after the end state (a background task finishing, a scheduled wakeup) closes with its own short text, so
    # the result text is the newest one that carries an end state, or the last.
    text = next((r.get("result") for r in reversed(results) if end_state(r.get("result") or "")), results[-1].get("result"))
    return {**results[-1], "result": text, "num_turns": sum(r.get("num_turns") or 0 for r in results),
            "segments": len(results)}


def prepare_trial_env(exp: Experiment, arm: str, rep: int) -> Path:
    root = exp.arm_root(arm)
    tenv = f"t{rep}"
    winter(["ws", "init", tenv], cwd=root, timeout=900)
    bench = exp.cfg["bench"]
    repo_dir = root / tenv / bench["repo"]
    sh(["git", "checkout", "-q", "--detach", bench["seed_base"]], cwd=repo_dir)
    sh(["git", "reset", "-q", "--hard", bench["seed_base"]], cwd=repo_dir)
    if seed := bench.get("seed"):
        # --index: a seed may add files, which `commit -a` alone leaves out.
        sh(["git", "apply", "--index", str(exp.dir / seed)], cwd=repo_dir)
        sh(["git", "-c", "user.name=winter-lab", "-c", "user.email=lab@localhost", "commit", "-q", "-am",
            bench.get("seed_message", "seeded change under review")], cwd=repo_dir)
    # What the fleet's provisioning would have done before a worker arrived (install dependencies), done outside the
    # measured session so no arm spends its budget on it.
    for cmd in bench.get("setup", []):
        sh(["bash", "-c", cmd], cwd=repo_dir, timeout=1800)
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
    # The bench's leading comment records the lab's transformation for the lab; the trial never reads it, or it would
    # know it is a bench (and, on a replay, which commit holds the real fix).
    # An arm may carry its own bench prompt (`[[arm]] prompt = "…"`), for an experiment whose variable is the prompt.
    arm_prompt = next((a.get("prompt") for a in exp.cfg["arm"] if a["name"] == arm), None)
    prompt = re.sub(r"<!--.*?-->\s*", "", (exp.dir / (arm_prompt or bench["prompt"])).read_text(), flags=re.S)
    prompt = (prompt.replace("{{trial_dir}}", str(trial_dir)).replace("{{trial_env}}", trial_dir.name)
              .replace("{{seed_base}}", bench["seed_base"]))
    if work_item := bench.get("work_item"):
        prompt = prompt.replace("{{work_item}}", Path(work_item).read_text().strip())

    before = fingerprint(root)
    started = time.time()
    env = {**os.environ}
    if ttl := exp.cfg.get("prompt_cache_ttl"):
        env["CLAUDE_CODE_PROMPT_CACHE_TTL"] = ttl
    opencode = exp.setting(arm, "harness", "claude") == "opencode"
    if opencode and (config := exp.cfg.get("opencode_config")):
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
    env["TMPDIR"] = tempfile.mkdtemp(prefix="t-", dir="/tmp")  # parallel trials must not share test scratch
    try:
        proc = subprocess.run(harness_cmd(exp, arm, prompt), cwd=trial_dir, text=True, capture_output=True, env=env,
                              timeout=int(exp.cfg.get("timeout_s", 1800)), stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        proc = subprocess.CompletedProcess(e.cmd, -9, out, "timed out")
    elapsed = time.time() - started
    after = fingerprint(root)

    transcript = out_dir / f"r{rep}.transcript.jsonl"
    transcript.write_text(proc.stdout)
    graded = grade_tests(exp, trial_dir / bench["repo"], out_dir, rep) if exp.cfg.get("judge", {}).get("kind") == "tests" else None
    payload = (opencode_payload(proc.stdout, exp.cfg.get("prices", {})) if opencode else session_payload(proc.stdout))
    payload = payload or {"is_error": True, "result": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}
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
        "segments": payload.get("segments"),
        "permission_denials": len(payload.get("permission_denials") or []),
        "duration_s": round(elapsed, 1),
        "usage": payload.get("usage"),
        "transcript": transcript.name,
        # The model that answered, not the one asked for: an alias resolves at run time, and an ID the harness does
        # not know is passed through unchecked.
        "model_usage": payload.get("modelUsage"),
        "subagents": payload.get("subagents", sum(name in ("Agent", "Task") for name, _ in tool_calls(proc.stdout))),
        "models": sorted((payload.get("modelUsage") or {}).keys()),
        "fingerprint_before": before["fingerprint"],
        "fingerprint_after": after["fingerprint"],
        "tampered": before["fingerprint"] != after["fingerprint"],
        "leaks": leak_scan(exp, proc.stdout, root),
        "graded": graded,
    }
    out_file.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({**{k: record[k] for k in ("arm", "replicate", "is_error", "cost_usd", "num_turns",
                                                "permission_denials", "duration_s", "tampered", "leaks")},
                      "graded": {k: v for k, v in (graded or {}).items() if k != "failed"}}))


def tool_calls(transcript: str):
    """Every tool call in a transcript as (tool, input text) — Claude Code's stream-json or OpenCode's json events."""
    for line in transcript.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "tool_use":
            part = event.get("part") or {}
            yield part.get("tool"), json.dumps((part.get("state") or {}).get("input"))
        if event.get("type") != "assistant":
            continue
        for item in (event.get("message") or {}).get("content") or []:
            if isinstance(item, dict) and item.get("type") == "tool_use":
                yield item.get("name"), json.dumps(item.get("input"))


def leak_scan(exp: Experiment, transcript: str, arm_root: Path) -> list[str]:
    """Tool calls that reached past the arm: a path in the lab outside the trial's own arm, or a `[judge].leaks`
    pattern — the real fix's sha, a forge lookup of the work item. A trial with any is void, never scored."""
    patterns = exp.cfg.get("judge", {}).get("leaks", [])
    lab = re.escape(str(exp.lab))
    outside = re.compile(lab + r"(?!/" + re.escape(str(arm_root.relative_to(exp.lab))) + r")(/[^\s\"']*)?")
    hits = []
    for _, text in tool_calls(transcript):
        hits += [f"pattern {p!r}: {text[:200]}" for p in patterns if re.search(p, text, re.I)]
        if m := outside.search(text.replace("\\/", "/")):
            hits.append(f"outside the arm: {m.group(0)[:200]}")
    return hits


def grade_tests(exp: Experiment, repo: Path, out_dir: Path, rep: int) -> dict:
    """Judge a fix bench by tests the trial never saw: keep what the trial changed as a patch, lay the experiment's
    `hidden/` tree over the repo (the real fix's own tests), run `[judge].run`, and read each test's outcome. A trial
    fixed the work item when every `targets` test passes and nothing else the run collects fails."""
    j = exp.cfg["judge"]
    base = exp.cfg["bench"]["seed_base"]
    sh(["git", "add", "-A"], cwd=repo)
    (out_dir / f"r{rep}.patch").write_text(sh(["git", "diff", "--cached", base], cwd=repo) + "\n")
    commits = sh(["git", "rev-list", "--count", f"{base}..HEAD"], cwd=repo)
    sh(["git", "reset", "-q"], cwd=repo)
    hidden = exp.dir / j.get("hidden", "hidden")
    for src in hidden.rglob("*"):
        if src.is_file():
            dst = repo / src.relative_to(hidden)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
    junit = out_dir / f"r{rep}.junit.xml"
    cmd = [part.replace("{junit}", str(junit)) for part in j["run"]]
    proc = subprocess.run(cmd, cwd=repo, text=True, capture_output=True, timeout=int(j.get("timeout_s", 1800)))
    outcomes = junit_outcomes(junit) if junit.exists() else {}
    failed = sorted(t for t, ok in outcomes.items() if not ok)
    targets = j.get("targets", [])
    passed = [t for t in targets if outcomes.get(t) is True]
    guards = [t for t in failed if t not in targets]
    return {"commits": int(commits or 0), "collected": len(outcomes), "targets": len(targets),
            "targets_passed": len(passed), "guards_failed": len(guards),
            "fixed": bool(outcomes) and len(passed) == len(targets) and not guards,
            "exit": proc.returncode, "failed": failed,
            "tail": "" if outcomes else (proc.stdout + proc.stderr)[-2000:]}


def junit_outcomes(path: Path) -> dict[str, bool]:
    """pytest's junit XML as {node id: passed}; a skipped test counts as passed, an error as failed."""
    import xml.etree.ElementTree as ET

    out = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        mod, name = case.get("classname", ""), case.get("name", "")
        parts = mod.split(".")
        # classname is `tests.test_x` or `tests.test_x.TestClass`; the file is the longest prefix naming a test module.
        cut = next((i for i in range(len(parts), 0, -1) if parts[i - 1].startswith("test_")), len(parts))
        node = "/".join(parts[:cut]) + ".py::" + "::".join(parts[cut:] + [name])
        out[node] = not any(c.tag in ("failure", "error") for c in case)
    return out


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
    cmd = harness_cmd(exp, args.arm, PROBE)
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


def verdict_tests(exp: Experiment) -> str:
    """The verdict for a `tests`-judged bench: per arm, how many trials fixed the work item against the hidden tests,
    and per trial, how close each came."""
    rows, trials = [], []
    for arm in exp.cfg["arm"]:
        records = [json.loads(p.read_text()) for p in sorted((exp.results / arm["name"]).glob("r*.json"))]
        for r in records:
            # Re-scanned with the experiment's current patterns, so a pattern corrected after a run judges every trial.
            r["leaks"] = leak_scan(exp, (exp.results / arm["name"] / r["transcript"]).read_text(), exp.arm_root(arm["name"]))
        leaked = [r for r in records if r.get("leaks")]
        valid = [r for r in records if not r["is_error"] and not r["tampered"] and not r.get("leaks")
                 and r["end_state"] is not None and r.get("graded")]
        rows.append({
            "arm": arm["name"], "note": arm.get("note", ""), "trials": len(records), "valid": len(valid),
            "tampered": sum(r["tampered"] for r in records), "leaked": len(leaked),
            "no_end": sum((r["is_error"] or r["end_state"] is None) and not r.get("leaks") for r in records),
            "fixed": sum(r["graded"]["fixed"] for r in valid),
            "targets": mean([r["graded"]["targets_passed"] for r in valid]),
            "guards": mean([r["graded"]["guards_failed"] for r in valid]),
            "cost": mean([r["cost_usd"] for r in valid]), "turns": mean([r["num_turns"] for r in valid]),
            "secs": mean([r["duration_s"] for r in valid]),
        })
        trials += records
    n = len(exp.cfg["judge"].get("targets", []))
    lines = [
        f"# Verdict — `{exp.name}`", "", f"Hypothesis: {exp.cfg['hypothesis']}", "",
        f"| Arm | What differs | Trials | Valid | Tampered | Leaked | No end state | Fixed (of valid) "
        f"| Mean targets passed (of {n}) | Mean guards failed | Mean cost $ | Mean turns | Mean secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['arm']}` | {r['note']} | {r['trials']} | {r['valid']} | {r['tampered']} | {r['leaked']} "
            f"| {r['no_end']} | {r['fixed']}/{r['valid']} | {fmt(r['targets'], '.1f')} | {fmt(r['guards'], '.1f')} "
            f"| {fmt(r['cost'])} | {fmt(r['turns'], '.1f')} | {fmt(r['secs'], '.0f')} |")
    lines += ["", "## Trials", "",
              "| Trial | Error | End state | Leaks | Commits | Targets passed | Guards failed | Fixed | Cost $ | Turns | Secs |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in trials:
        g = r.get("graded") or {}
        lines.append(
            f"| `{r['arm']}` r{r['replicate']} | {r['is_error']} | {r['end_state'] is not None} | {len(r.get('leaks') or [])} "
            f"| {g.get('commits', '—')} | {g.get('targets_passed', '—')}/{g.get('targets', '—')} "
            f"| {g.get('guards_failed', '—')} | {g.get('fixed', '—')} | {fmt(r['cost_usd'])} | {r['num_turns']} "
            f"| {fmt(r['duration_s'], '.0f')} |")
    lines += [
        "",
        "A trial is fixed when every target test from the real fix passes and nothing else the judge's run collects "
        "fails. A trial that ended without its end state (budget, timeout, error) or reached past its arm is not "
        "scored; read its transcript. Counts this small measure the machinery: a difference smaller than the A/A "
        "twin's drift is not a difference.",
    ]
    return "\n".join(lines) + "\n"


def cmd_verdict(args) -> None:
    exp = Experiment(args.experiment)
    if exp.cfg.get("judge", {}).get("kind") == "tests":
        text = verdict_tests(exp)
        (exp.results / "verdict.md").write_text(text)
        print(text)
        return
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
