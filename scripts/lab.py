#!/usr/bin/env python3
"""winter-lab driver: pin, arm, trial, probe, verdict.

Run from anywhere inside a lab workspace. Every subcommand takes an experiment
name, the directory under `experiments/` holding its `experiment.toml`.
The layout and vocabulary are owned by the extension's context/ docs.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from pathlib import Path

import pdc

LAB_AUTHOR = {
    "GIT_AUTHOR_NAME": "winter",
    "GIT_AUTHOR_EMAIL": "winter@localhost",
    "GIT_COMMITTER_NAME": "winter",
    "GIT_COMMITTER_EMAIL": "winter@localhost",
}


def session_env(exp: Experiment | None = None, env: dict[str, str] | None = None) -> dict[str, str]:
    """`env` for a harness session the lab starts. Claude Code otherwise hands every session the account's claude.ai
    connectors (Jira, Slack, Gmail, Drive) whatever `--setting-sources` says, so a trial acting on its work item could
    file a real ticket or send a real message as the account's owner. An experiment opts back in with
    `account_connectors = true`."""
    env = dict(env if env is not None else os.environ)
    if not (exp and exp.cfg.get("account_connectors")):
        env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    return env


def physical_env(cwd: Path, env: dict[str, str] | None = None) -> dict[str, str]:
    """`env` with `PWD` set to `cwd`'s physical path. A shell trusts an inherited `PWD` that names its directory by
    another route, so a lab reached through a symlink would otherwise hand the symlink's name to every arm's shim and
    trial session, though the lab's physical directory is the one kept neutral."""
    return {**(env if env is not None else os.environ), "PWD": str(Path(cwd).resolve())}


def sh(cmd: list[str], cwd: Path | None = None, check: bool = True, **kw) -> str:
    if cwd is not None:
        kw["env"] = physical_env(cwd, kw.get("env"))
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, **kw)
    if check and proc.returncode != 0:
        sys.exit(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def winter_env() -> dict[str, str]:
    """The environment a `winter` call into another workspace runs under — winter's own nested-call rule: none of a
    calling CLI's WINTER_* or virtualenv, so the shim resolves the workspace from cwd and runs that workspace's CLI."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not (k.startswith("WINTER_") and k != "WINTER_LOG_LEVEL" and not k.startswith("WINTER_OTEL_"))
    }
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
        self.kind = self.cfg.get("kind", "compare")
        self.bank = self._load_bank() if self.kind == pdc.KIND else None

    def _load_bank(self) -> dict:
        """A progressive-disclosure check's question bank: `bank = "<name>"` is `question-banks/<name>/bank.yaml` at
        the lab root, shared between experiments; a path ending in `.yaml` is the experiment's own. `questions = […]`
        narrows the run to those ids, as a pilot does."""
        name = self.cfg.get("bank") or sys.exit(f"{self.name}: a {pdc.KIND} names its question `bank`")
        path = self.dir / name if name.endswith((".yaml", ".yml")) else self.lab / "question-banks" / name / "bank.yaml"
        bank = pdc.load_bank(path)
        if subset := self.cfg.get("questions"):
            bank["questions"] = [pdc.question(bank, qid) for qid in subset]
        return bank

    def replicates(self, arm: str) -> int:
        """An arm's replicates: its own `replicates`, else the experiment's. A calibration arm runs once."""
        return int(self.arm(arm).get("replicates", self.cfg.get("replicates", 1)))

    def removed(self, arm: str) -> list[str]:
        """The bench repo files an arm goes without: every question's target in a `dark` arm, and its `remove` list."""
        spec = self.arm(arm)
        asked = self.bank["questions"] if spec.get("dark") else []
        targets = {p for q in asked for p in q["target"]}
        return sorted(targets | set(spec.get("remove", [])))

    def squashes(self) -> bool:
        """`[bench].squash`: whether the bench repo's history is cut to one commit. On by default for a
        progressive-disclosure check, where an earlier version of a doc is an answer the arm never gave."""
        return bool(self.cfg["bench"].get("squash", self.kind == pdc.KIND))

    def _load_scenario(self) -> None:
        """`[bench].scenario` names a frozen input shared between experiments, `scenarios/<name>/scenario.toml`. Its
        keys are the bench's defaults, its `seed` and `work_item` files resolved beside it."""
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
        """An arm by name, or one agent's share of it, `<arm>+<agent>`: the arm with that agent's settings over it."""
        base, _, agent = name.partition("+")
        for arm in self.cfg["arm"]:
            if arm["name"] == base:
                if not agent:
                    return arm
                if found := next((g for g in self.agents if g["name"] == agent), None):
                    return {**arm, **found, "name": name}
        sys.exit(f"experiment {self.name} has no arm {name!r}")

    @property
    def agents(self) -> list[dict]:
        """A progressive-disclosure check's `[[agent]]` entries: `name`, `model`, `effort`, `replicates`. Every arm asks
        its questions of each of them, from one set of trial envs."""
        return self.cfg.get("agent", [])

    def cells(self) -> list[str]:
        """Every (arm, agent) pair the experiment runs, as `<arm>+<agent>`; the arms themselves without agents."""
        arms = [a["name"] for a in self.cfg["arm"]]
        return [f"{a}+{g['name']}" for a in arms for g in self.agents] if self.agents else arms

    def arm_env(self, arm: str) -> str:
        """The arm's lab env name: opaque, because a trial reads its own working directory and agents `cd` to absolute
        paths — an env named for the experiment or the arm tells the trial what is under test."""
        return "w" + hashlib.sha256(f"{self.name}/{arm.partition('+')[0]}".encode()).hexdigest()[:7]

    @property
    def factors(self) -> list[str]:
        """The experiment's declared factors (`factors = […]`), in path order. An experiment without them predates the
        rule and keeps the `results/<arm>/r<rep>` layout; `trial` and `run` refuse it."""
        return list(self.cfg.get("factors") or [])

    def cell(self, arm: str, qid: str | None = None) -> Path:
        """Where an arm's trials live: `results/<value of each factor>/`, or `results/<arm>/` before factors. A
        progressive-disclosure check adds the question: `results/<factor values…>/<question>/`."""
        if qid:
            return self.cell(arm) / qid
        if not self.factors:
            return self.results / arm
        values = []
        for f in self.factors:
            if (v := self.setting(arm, f)) is None:
                sys.exit(f"arm {arm} sets no value for factor {f!r}")
            values.append(str(v).replace("/", "-"))  # `openai/gpt-6.2-sol` is one path level, not two
        return self.results.joinpath(*values)

    def stem(self, rep: int) -> str:
        return str(rep) if self.factors else f"r{rep}"

    def records(self, arm: str, qid: str | None = None) -> list[tuple[Path, dict]]:
        """An arm's trial records, by replicate, each with the directory holding its files."""
        cell = self.cell(arm, qid)
        paths = [p for p in cell.glob("*.json") if p.stem.removeprefix("r").isdigit()]
        return [
            (p.parent, json.loads(p.read_text())) for p in sorted(paths, key=lambda p: int(p.stem.removeprefix("r")))
        ]

    def check_factors(self) -> None:
        if not self.factors:
            sys.exit(
                f"{self.name} declares no `factors`; every experiment names the factors its results are laid out by "
                "(winter-lab:/context/rules.md#lab:declared-factors)"
            )
        cells = {}
        for name in self.cells():
            cell = self.cell(name)
            if cell in cells:
                sys.exit(f"arms {cells[cell]} and {name} share the cell {cell.relative_to(self.results)}")
            cells[cell] = name

    def arm_root(self, arm: str) -> Path:
        return self.lab / self.arm_env(arm) / self.workspace

    def source(self) -> Path:
        """The lab's source checkout of the workspace repo — every arm's branch lives here — fetched on demand."""
        path = self.lab / "projects" / self.workspace
        if not path.exists():
            winter(["ws", "init"], cwd=self.lab, timeout=900)
        sh(["git", "fetch", "-q", "origin"], cwd=path, timeout=900)
        return path

    def variant(self, arm: str, repo: str) -> str | None:
        """The `[[repo]]` variant an arm gets of `repo`: its `repos` choice, else `base`; `None` when the lab does not
        serve `repo` locally."""
        if not any(spec["name"] == repo for spec in self.cfg.get("repo", [])):
            return None
        return (self.arm(arm).get("repos") or {}).get(repo, "base")

    def bench_base(self, arm: str) -> str:
        """The commit the arm's bench repo is reset to before seeding: `seed_base`, or — when the lab serves the bench
        repo as a variant — that variant's commit, which sits on `seed_base` carrying the variant's patch."""
        bench = self.cfg["bench"]
        if (variant := self.variant(arm, bench["repo"])) is None:
            return bench["seed_base"]
        recorded = json.loads((self.dir / "repos.json").read_text())
        return recorded[bench["repo"]][variant]

    def session_cwd(self, arm: str, trial_dir: Path) -> Path:
        """Where a trial session starts: the arm workspace's root, as a fleet worker does, or `[bench].cwd` — a path
        under the trial env for a bench whose real session starts there (a developer inside a repo checkout). Claude
        Code loads the memory files of the start directory and every ancestor, so the start decides which reach the
        session at launch."""
        root = self.arm_root(arm)
        if not (cwd := self.cfg["bench"].get("cwd")):
            return root
        path = Path(cwd.replace("{{trial_dir}}", str(trial_dir)).replace("{{trial_env}}", trial_dir.name)).resolve()
        if not path.is_relative_to(root.resolve()):
            sys.exit(f"[bench].cwd {cwd!r} resolves to {path}, outside the arm workspace {root}")
        if not path.is_dir():
            sys.exit(f"[bench].cwd {cwd!r} resolves to {path}, which is not a directory in the trial env")
        return path

    def check_capacity(self) -> None:
        """Every replicate gets its own trial env in each arm, plus t0 for the probe."""
        need = max(self.replicates(name) for name in self.cells()) + 1
        if (envs := self.repo.get("envs")) is not None and need > envs:
            sys.exit(
                f"{self.name} needs {need} trial envs per arm (replicates + t0); the lab's {self.workspace} "
                f"entry holds envs = {envs}. Raise it (and the lab's ports_per_env to fit) or cut replicates."
            )


# ---------------------------------------------------------------------------
# pin — freeze every extension once, shared by every arm
# ---------------------------------------------------------------------------


def cmd_pin(args) -> None:
    """Materialize the workspace at `base` in a throwaway lab env and let winter freeze it: `ws update --freeze`
    writes `ref = <sha>` for every standalone and the matching `config.lock`. That diff is `pins.patch`; every arm
    is cut from `base` + `pins.patch`, so every arm shares one set of pins."""
    exp = Experiment(args.experiment)
    if any(p.stem.removeprefix("r").isdigit() for p in exp.results.rglob("*.json")):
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
    if (as_of := exp.cfg["bench"].get("as_of")) and (root / ".winter" / "config.lock").exists():
        pin_as_of(root, as_of)
    # Staged first: the lock is a new file the freeze created, and a plain diff skips untracked files. A workspace with
    # no standalones has nothing to freeze and gets no lock, so its pins are an empty patch.
    frozen = [f for f in (".winter/config.toml", ".winter/config.lock") if (root / f).exists()]
    sh(["git", "add", "--", *frozen], cwd=root)
    patch = sh(["git", "diff", "--cached", "--", *frozen], cwd=root)
    patch = patch + "\n" if patch else ""
    lock_path = root / ".winter" / "config.lock"
    lock = tomllib.loads(lock_path.read_text()) if lock_path.exists() else {}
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
    """The arm's tree — `base` + `pins.patch` + the arm's patch, with every `[[repo]]` repointed at the lab-local repo
    of the arm's variant — built in a throwaway index, never a checkout."""
    pins = json.loads((exp.dir / "pins.json").read_text())
    local = build_local_repos(exp) if exp.cfg.get("repo") else {}
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        sh(["git", "read-tree", pins["base"]], cwd=source, env=env)
        for patch in ["pins.patch", arm.get("patch")]:
            if patch and (exp.dir / patch).read_text().strip():
                sh(["git", "apply", "--cached", str(exp.dir / patch)], cwd=source, env=env)
        for name, (kind, variants) in local.items():
            variant = (arm.get("repos") or {}).get(name, "base")
            if variant not in variants:
                sys.exit(f"arm {arm['name']} asks for {name} variant {variant!r}; [[repo]] declares {sorted(variants)}")
            url, commit = variants[variant]
            # A standalone is pinned by `ref` and its lock entry; a project repo tracks its main branch, which the
            # variant's bare repo holds at the variant's commit, so only its `url` moves.
            edits = (
                [
                    (".winter/config.toml", "standalone_repository", {"url": url, "ref": commit}),
                    (".winter/config.lock", "standalone", {"ref": commit, "commit": commit}),
                ]
                if kind == "standalone"
                else [(".winter/config.toml", "project_repository", {"url": url})]
            )
            for path, table, fields in edits:
                text = subprocess.run(
                    ["git", "show", f":{path}"], cwd=source, env=env, text=True, capture_output=True, check=True
                ).stdout
                blob = subprocess.run(
                    ["git", "hash-object", "-w", "--stdin"],
                    cwd=source,
                    input=set_toml_block(text, table, name, fields),
                    text=True,
                    capture_output=True,
                    check=True,
                ).stdout.strip()
                sh(["git", "update-index", "--cacheinfo", f"100644,{blob},{path}"], cwd=source, env=env)
        return sh(["git", "write-tree"], cwd=source, env=env)


def set_toml_block(text: str, table: str, name: str, fields: dict[str, str]) -> str:
    """`text` with the `[[table]]` block whose `name` is `name` carrying `fields` — replaced where present, else added
    after its `name` line. Edited as text, so the rest of the file stays byte for byte."""
    blocks = re.split(r"(?m)^(?=\[)", text)
    for i, block in enumerate(blocks):
        if block.startswith(f"[[{table}]]") and re.search(rf'(?m)^name\s*=\s*"{re.escape(name)}"\s*$', block):
            for key, value in fields.items():
                line = f'{key} = "{value}"'
                if re.search(rf"(?m)^{key}\s*=", block):
                    block = re.sub(rf"(?m)^{key}\s*=.*$", lambda _, line=line: line, block)
                else:
                    block = re.sub(r"(?m)^(name\s*=.*)$", lambda m, line=line: f"{m.group(1)}\n{line}", block, count=1)
            blocks[i] = block
            return "".join(blocks)
    sys.exit(f"no [[{table}]] named {name!r} to repoint")


# Every lab-local commit carries this identity and instant, so a variant's sha depends on its tree alone.
LOCAL_COMMIT = {
    **LAB_AUTHOR,
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+0000",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+0000",
}


def build_local_repos(exp: Experiment) -> dict[str, tuple[str, dict[str, tuple[str, str]]]]:
    """Serve each `[[repo]]` from the lab instead of its remote, one bare repo per variant (`base`, plus each declared
    patch). Every variant's commit carries a fixed identity, date, and message, so a rebuild on any machine yields the
    same sha:

    - a pinned standalone: the pinned commit's tree, patched, as one parentless commit on `master`;
    - a project repo: one commit on top of its `base` (default: `[bench].seed_base` for the bench repo) carrying the
      patches — only the repo's shared `patch`, or nothing, for the `base` variant, so every arm's history has the same
      shape — on the repo's main branch.
      The history stays because agents read it (`git log`, `git blame`) in a real checkout.

    The bare repos sit under the lab's ignored `.winter/lab/repos/`, at a path digested from experiment, repo, and
    variant, so a trial sees neither the experiment's name nor another variant's branch. Each borrows its objects from
    the repo's cache through `objects/info/alternates`, so a large project repo is stored once. `repos.json` records
    every sha; a rebuild that differs stops. Returns {repo: (kind, {variant: (url, sha)})}."""
    pins = json.loads((exp.dir / "pins.json").read_text())
    source = exp.source()
    config = tomllib.loads(sh(["git", "show", f"{pins['base']}:.winter/config.toml"], cwd=source))
    standalones = {r["name"]: r for r in config.get("standalone_repository", [])}
    projects = {r["name"]: r for r in config.get("project_repository", []) if r.get("name")}
    recorded_path = exp.dir / "repos.json"
    recorded = json.loads(recorded_path.read_text()) if recorded_path.exists() else {}
    out: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {}
    for spec in exp.cfg["repo"]:
        name = spec["name"]
        if name in standalones and name in pins["extensions"]:
            kind, url, base, branch = "standalone", standalones[name]["url"], pins["extensions"][name], "master"
        elif name in projects:
            base = spec.get("base") or (exp.cfg["bench"]["seed_base"] if name == exp.cfg["bench"]["repo"] else None)
            if not base:
                sys.exit(
                    f"[[repo]] {name}: a project repo that is not the bench repo needs `base`, the commit its "
                    "variants are cut on"
                )
            kind, url = "project", projects[name]["url"]
            branch = projects[name].get("main_branch") or config.get("main_branch") or "main"
        else:
            sys.exit(
                f"[[repo]] {name}: only a pinned standalone or a named [[project_repository]] of the workspace "
                "can be served locally"
            )
        cache = exp.lab / ".winter" / "lab" / "cache" / f"{name}.git"
        if not cache.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            sh(["git", "clone", "-q", "--bare", url, str(cache)], timeout=1800)
        if subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], cwd=cache, capture_output=True).returncode:
            sh(["git", "fetch", "-q", "origin", "+refs/heads/*:refs/heads/*"], cwd=cache, timeout=1800)
        base = sh(["git", "rev-parse", f"{base}^{{commit}}"], cwd=cache)
        variants = {"base": None, **spec.get("variants", {})}
        out[name] = (kind, {})
        for variant, patch in variants.items():
            with tempfile.TemporaryDirectory() as tmp:
                env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
                sh(["git", "read-tree", base], cwd=cache, env=env)
                # The repo's own `patch` first, in every variant: what the experiment holds constant across arms.
                for p in (spec.get("patch"), patch):
                    if p:
                        sh(["git", "apply", "--cached", str(exp.dir / p)], cwd=cache, env=env)
                tree = sh(["git", "write-tree"], cwd=cache, env=env)
            if kind == "project" and len(variants) == 1 and not spec.get("patch"):
                # Nothing to carry and no other variant to match in shape: serve the real commit, not an empty one
                # an agent would read in `git log` above it.
                commit_args, identity = None, {}
            elif kind == "standalone":
                commit_args, identity = ["-m", name], LOCAL_COMMIT
            else:
                # It sits on real history an agent reads with `git log`, so it looks like the commits below it: dated
                # as its base (still the same sha on any machine), by `author` where the experiment gives one.
                commit_args = ["-p", base, "-m", spec.get("message", "Update project files")]
                when = sh(["git", "log", "-1", "--format=%cI", base], cwd=cache)
                who, email = re.fullmatch(r"(.+?)\s*<(.+)>", spec.get("author", "winter <winter@localhost>")).groups()
                identity = {
                    "GIT_AUTHOR_NAME": who,
                    "GIT_AUTHOR_EMAIL": email,
                    "GIT_COMMITTER_NAME": who,
                    "GIT_COMMITTER_EMAIL": email,
                    "GIT_AUTHOR_DATE": when,
                    "GIT_COMMITTER_DATE": when,
                }
            commit = (
                base
                if commit_args is None
                else sh(["git", "commit-tree", tree, *commit_args], cwd=cache, env={**os.environ, **identity})
            )
            if (want := recorded.get(name, {}).get(variant)) and want != commit:
                sys.exit(
                    f"{name} variant {variant} rebuilt as {commit[:12]}, recorded {want[:12]}: its patch or its "
                    "base changed; an experiment with trials never changes either"
                )
            digest = hashlib.sha256(f"{exp.name}/{name}/{variant}".encode()).hexdigest()[:10]
            bare = exp.lab / ".winter" / "lab" / "repos" / digest / f"{name}.git"
            if not bare.exists():
                bare.parent.mkdir(parents=True, exist_ok=True)
                sh(["git", "init", "-q", "--bare", "-b", branch, str(bare)])
            (bare / "objects" / "info").mkdir(parents=True, exist_ok=True)
            (bare / "objects" / "info" / "alternates").write_text(str((cache / "objects").resolve()) + "\n")
            sh(["git", "update-ref", f"refs/heads/{branch}", commit], cwd=bare)
            sh(["git", "symbolic-ref", "HEAD", f"refs/heads/{branch}"], cwd=bare)
            out[name][1][variant] = (f"file://{bare}", commit)
    shas = {n: {v: c for v, (_, c) in vs.items()} for n, (_, vs) in out.items()}
    if shas != recorded:
        recorded_path.write_text(json.dumps({**recorded, **shas}, indent=2) + "\n")
    return out


def cmd_repos(args) -> None:
    """Build every `[[repo]]` variant the experiment declares and print its sha and lab-local url."""
    exp = Experiment(args.experiment)
    print(
        json.dumps(
            {n: {v: {"url": u, "sha": c} for v, (u, c) in vs.items()} for n, (_, vs) in build_local_repos(exp).items()},
            indent=2,
        )
    )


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
    if exp.cfg.get("subagents") or exp.cfg.get("subagents_follow_arm"):
        bind_subagents(exp, args.arm)
    if exp.cfg["bench"].get("as_of"):
        seal_arm(exp, args.arm)
    local = tomllib.loads((root / ".winter" / "config.local.toml").read_text())
    record = {
        "arm": args.arm,
        "env": env,
        "commit": sh(["git", "rev-parse", "HEAD"], cwd=root),
        "base_port": local.get("base_port"),
        "service_prefix": local.get("service_prefix"),
        **fingerprint(root),
    }
    exp.results.mkdir(parents=True, exist_ok=True)
    (exp.results / f"arm-{args.arm}.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))


def bind_subagents(exp: Experiment, arm: str) -> None:
    """Point every agent the arm's extensions install at one model, in the arm's `config.local.toml`: the
    experiment's `[subagents.<harness>]` model and effort where given, else the arm's own, so a session that delegates
    still measures only its arm's model. Forks and generic agents are not named agents and inherit the parent's."""
    root = exp.arm_root(arm)
    vendor = exp.setting(arm, "harness", "claude")
    fixed = (exp.cfg.get("subagents") or {}).get(vendor)
    model = fixed["model"] if fixed else exp.setting(arm, "model")
    effort = fixed.get("effort") if fixed else exp.setting(arm, "effort")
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
    repo at its bench base, a project repo the lab serves at its variant, every other project repo at its mainline as
    of then, every extension at its pin. A trial can otherwise read the real fix one `git log --all` away. The bare
    repos each `origin` now names sit in the lab env, beside the arm's workspace, never inside it."""
    bench = exp.cfg["bench"]
    root = exp.arm_root(arm)
    sealed = exp.lab / exp.arm_env(arm) / "sealed"

    def cut_of(repo: Path) -> str | None:
        if repo.name == bench["repo"]:
            return exp.bench_base(arm)
        return "HEAD" if exp.variant(arm, repo.name) else None  # a served variant is its own cut

    def children(d: Path) -> list[Path]:
        return sorted(d.iterdir()) if d.is_dir() else []  # a workspace with no extensions has no `.winter/ext`

    repos = [(p, cut_of(p)) for p in children(root / "projects")]
    repos += [(p, "HEAD") for p in children(root / ".winter" / "ext")]
    for repo, cut in repos:
        if not (repo / ".git").exists():
            continue
        cut = sh(["git", "rev-parse", f"{cut or as_of_commit(repo, bench['as_of'])}^{{commit}}"], cwd=repo)
        seal_repo(repo, cut, sealed / f"{repo.parent.name}-{repo.name}.git")
        later = sh(["git", "log", "--all", "--oneline", f"--since={bench['as_of']}"], cwd=repo)
        print(
            f"  sealed {repo.relative_to(root)} at {cut[:10]}"
            + (f" — {len(later.splitlines())} commits dated after as_of remain reachable" if later else ""),
            file=sys.stderr,
        )


# ---------------------------------------------------------------------------
# fingerprint — what an arm workspace actually is, right now
# ---------------------------------------------------------------------------


def fingerprint(root: Path) -> dict:
    """winter's own digest of the workspace definition: the workspace tree and every standalone's tracked content,
    dirty changes included — so an A/A pair matches and an arm edited mid-trial does not."""
    out = json.loads(winter(["ws", "fingerprint", "--json"], cwd=root))
    return {"fingerprint": out["digest"], "workspace": out["workspace"], "standalones": out["standalones"]}


def untracked(root: Path) -> set[str]:
    """The arm workspace's untracked paths, as git lists them (a new directory as one entry)."""
    out = subprocess.run(["git", "status", "--porcelain"], cwd=root, text=True, capture_output=True).stdout
    return {line[3:] for line in out.splitlines() if line.startswith("?? ")}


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
        return [
            "opencode",
            "run",
            "--standalone",
            "--auto",
            "--format",
            "json",
            "--model",
            model + (f"#{effort}" if effort else ""),
            prompt,
        ]
    cfg = exp.cfg
    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        model,
        # The whole session, one event per line: every tool call a trial made is kept beside its record.
        "--output-format",
        "stream-json",
        "--verbose",
        # Default to the posture the fleet's own workers run under, so the bench measures the node as it
        # really runs; the tamper check, not a permission prompt, is what guards the arm.
        "--permission-mode",
        cfg.get("permission_mode", "bypassPermissions"),
        # Sessions persist, as a fleet worker's do, so usage tooling that reads the session store counts trial spend.
        # User-level settings carry plugins and hooks that would prime every arm alike but
        # are not part of any arm's definition; trials load only the arm's own settings.
        "--setting-sources",
        cfg.get("setting_sources", "project,local"),
    ]
    if budget := cfg.get("budget_usd_per_trial"):
        # Claude Code puts the budget in the model's context ("USD budget: $0/$5"), and a session that sees one
        # declines to delegate; the fleet sets none. Leave it unset unless the bench is about spend.
        cmd += ["--max-budget-usd", str(budget)]
    if effort:
        cmd += ["--effort", effort]
    denied = cfg.get("disallowed_tools") or []
    if exp.kind == pdc.KIND:
        # A question is answered by reading: the trial writes nothing and reaches nothing outside its checkout.
        denied = [*pdc.READ_ONLY_DENY, *denied]
    if denied:
        cmd += ["--disallowedTools", ",".join(denied)]
    if tools := cfg["bench"].get("allowed_tools"):
        cmd += ["--allowedTools", ",".join(tools)]
    # Thinking arrives empty unless summaries are on; the summary is display-only and leaves the model's turn as it was.
    settings: dict = {"showThinkingSummaries": True}
    # The lab's own CLAUDE.md sits above every arm; keep it out of trial sessions.
    if exp.cfg.get("isolate_lab_context", True):
        settings["claudeMdExcludes"] = [str(exp.lab / "CLAUDE.md"), str(exp.lab / "AGENTS.md")]
    cmd += ["--settings", json.dumps(settings)]
    return cmd


def opencode_payload(stdout: str, prices: dict) -> dict | None:
    """An OpenCode run in the shape of Claude Code's `result` event. The event stream carries only the top session, so
    tokens come from OpenCode's store, summed over that session and every session it spawned. On a subscription
    OpenCode reports no cost; `[prices."<model>"]` (per MTok: input, cache_read, cache_write, output) prices the
    tokens."""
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
        "select s.model, s.tokens_input, s.tokens_output, s.tokens_reasoning, s.tokens_cache_read, "
        "s.tokens_cache_write "
        "from session_v2 s join t using (id)",
        (events[0]["sessionID"],),
    ).fetchall()
    db.close()
    usage: dict[str, dict] = {}
    for raw, *tokens in rows:
        m = json.loads(raw or "{}")
        name = f"{m.get('providerID')}/{m.get('id')}"
        total = usage.setdefault(name, dict.fromkeys(("input", "output", "reasoning", "cache_read", "cache_write"), 0))
        for key, n in zip(total, tokens, strict=False):
            total[key] += n
    cost, unpriced = price_opencode(usage, prices)
    return {
        "result": text,
        "is_error": any(e.get("type") == "error" for e in events) and not end_state(text),
        "total_cost_usd": cost,
        "unpriced_models": unpriced,
        "num_turns": sum(e.get("type") == "step_finish" for e in events),
        "modelUsage": usage,
        "segments": 1,
        "subagents": len(rows) - 1,
    }


def price_opencode(usage: dict[str, dict], prices: dict) -> tuple[float | None, list[str]]:
    """The cost of the priced models' tokens, and every model the experiment has no `[prices."<model>"]` for. A trial
    whose subagents ran on a bound model the experiment never priced still reports its own cost; the unpriced list says
    the figure is partial. `None` only when no model is priced."""
    cost, unpriced = 0.0, []
    for name, t in usage.items():
        if (p := prices.get(name)) is None:
            unpriced.append(name)
            continue
        cost += (
            t["input"] * p["input"]
            + t["cache_read"] * p["cache_read"]
            + t["cache_write"] * p["cache_write"]
            + (t["output"] + t["reasoning"]) * p["output"]
        ) / 1e6
    return (None if len(unpriced) == len(usage) else cost), unpriced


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
    text = next(
        (r.get("result") for r in reversed(results) if end_state(r.get("result") or "")), results[-1].get("result")
    )
    return {
        **results[-1],
        "result": text,
        "num_turns": sum(r.get("num_turns") or 0 for r in results),
        "segments": len(results),
    }


def prepare_trial_env(exp: Experiment, arm: str, rep: int) -> Path:
    root = exp.arm_root(arm)
    tenv = f"t{rep}"
    bench = exp.cfg["bench"]
    repo_dir = root / tenv / bench["repo"]
    unsquash(exp, arm, tenv, repo_dir)
    winter(["ws", "init", tenv], cwd=root, timeout=900)
    base = exp.bench_base(arm)
    sh(["git", "checkout", "-q", "--detach", base], cwd=repo_dir)
    sh(["git", "reset", "-q", "--hard", base], cwd=repo_dir)
    if seed := bench.get("seed"):
        # --index: a seed may add files, which `commit -a` alone leaves out.
        sh(["git", "apply", "--index", str(exp.dir / seed)], cwd=repo_dir)
        # The seeded commit is the change the trial reads first; its author must look like any worker's.
        name, email = re.fullmatch(
            r"(.+?)\s*<(.+)>", bench.get("seed_author", "blizzard-worker <worker@localhost>")
        ).groups()
        sh(
            [
                "git",
                "-c",
                f"user.name={name}",
                "-c",
                f"user.email={email}",
                "commit",
                "-q",
                "-am",
                bench.get("seed_message", "seeded change under review"),
            ],
            cwd=repo_dir,
        )
    squashing = exp.squashes()
    if exp.kind == pdc.KIND and (gone := exp.removed(arm)):
        remove_docs(exp, repo_dir, gone, commit=not squashing)
    if squashing:
        squash(exp, arm, tenv, repo_dir)
    # What the fleet's provisioning would have done before a worker arrived (install dependencies), done outside the
    # measured session so no arm spends its budget on it.
    for cmd in bench.get("setup", []):
        sh(["bash", "-c", cmd], cwd=repo_dir, timeout=1800)
    return root / tenv


def remove_docs(exp: Experiment, repo_dir: Path, paths: list[str], commit: bool = True) -> None:
    """Delete an arm's removed files from its checkout, committed as ordinary history unless the bench squashes, which
    commits them."""
    paths = [p for p in paths if (repo_dir / p).exists()]
    if not paths:
        return
    sh(["git", "rm", "-q", "--", *paths], cwd=repo_dir)
    if not commit:
        return
    bench = exp.cfg["bench"]
    name, email = re.fullmatch(r"(.+?)\s*<(.+)>", bench.get("seed_author", "Developer <developer@localhost>")).groups()
    sh(
        [
            "git",
            "-c",
            f"user.name={name}",
            "-c",
            f"user.email={email}",
            "commit",
            "-q",
            "-m",
            bench.get("dark_message", "Remove outdated docs"),
        ],
        cwd=repo_dir,
    )


def squash_state(exp: Experiment, arm: str, tenv: str) -> Path:
    """Where a squashed trial repo's worktree link waits, under the lab's own state, out of the trial's sight."""
    return exp.lab / ".winter" / "lab" / "squash" / exp.name / arm / f"{tenv}.gitfile"


def squash(exp: Experiment, arm: str, tenv: str, repo_dir: Path) -> None:
    """Replace the bench repo's history with one parentless commit of its working tree, so no trial can read an earlier
    version — a deleted target, the arm's own change, or the base it was cut from — through git. The worktree link is
    kept in the lab's state and put back by `unsquash` before the env is reused or torn down."""
    bench = exp.cfg["bench"]
    link = repo_dir / ".git"
    saved = squash_state(exp, arm, tenv)
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(link.read_text())
    link.unlink()
    name, email = re.fullmatch(r"(.+?)\s*<(.+)>", bench.get("seed_author", "Developer <developer@localhost>")).groups()
    identity = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }
    sh(["git", "init", "-q", "-b", bench.get("squash_branch", "dev")], cwd=repo_dir)
    sh(["git", "add", "-A"], cwd=repo_dir, timeout=900)
    sh(
        ["git", "commit", "-q", "--no-verify", "-m", bench.get("squash_message", "Initial commit")],
        cwd=repo_dir,
        env={**os.environ, **identity},
        timeout=900,
    )


def unsquash(exp: Experiment, arm: str, tenv: str, repo_dir: Path) -> None:
    """Put a squashed trial repo's worktree link back, so winter and git see the trial env as they left it."""
    saved = squash_state(exp, arm, tenv)
    link = repo_dir / ".git"
    if saved.exists() and link.is_dir():
        shutil.rmtree(link)
        link.write_text(saved.read_text())
        saved.unlink()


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
    if exp.kind == pdc.KIND:
        run_questions(exp, args.force, args.questions, args.replicates, args.dry_run)
        return
    if args.questions or args.replicates or args.dry_run:
        sys.exit(f"--questions, --replicates and --dry-run are for a {pdc.KIND}")
    exp.check_factors()
    exp.check_capacity()
    arms = [a["name"] for a in exp.cfg["arm"]]
    for rep in range(1, int(exp.cfg.get("replicates", 1)) + 1):
        print(f"wave {rep}: {', '.join(arms)}", file=sys.stderr)
        todo = [a for a in arms if args.force or not (exp.cell(a) / f"{exp.stem(rep)}.json").exists()]
        prepared = {a: prepare_trial_env(exp, a, rep) for a in todo}
        with ThreadPoolExecutor(max_workers=len(todo) or 1) as pool:
            list(pool.map(lambda a, rep=rep, prepared=prepared: run_trial(exp, a, rep, True, prepared[a]), todo))


def unfinished(path: Path) -> bool:
    """Whether a question trial still has to run: no record, or one the scorecard leaves out: its session errored,
    timed out, said nothing, or read outside its arm. A valid answer is never rerun, whatever it scored."""
    if not path.exists():
        return True
    r = json.loads(path.read_text())
    return bool(r["is_error"] or r["tampered"] or r.get("leaks")) or not (r.get("result") or "").strip()


def run_questions(
    exp: Experiment, force: bool, only: list[str] | None = None, replicates: int | None = None, dry_run: bool = False
) -> None:
    """Every replicate of every question, in every arm, by every agent. A replicate's trial env is prepared once per arm
    and shared by all its trials, which only read; up to `parallel` sessions run at once, in an order shuffled over
    arms and agents, so an hour of provider weather falls on all of them alike. A run stopped early resumes where it
    left off. `only` and `replicates` cut the run to some questions or the first replicates, as a first look does."""
    from concurrent.futures import ThreadPoolExecutor

    exp.check_factors()
    exp.check_capacity()
    qids = only or [q["id"] for q in exp.bank["questions"]]
    for qid in qids:
        pdc.question(exp.bank, qid)
    total = collections.Counter()
    for rep in range(1, min(max(map(exp.replicates, exp.cells())), replicates or sys.maxsize) + 1):
        todo = [
            (cell, q)
            for cell in exp.cells()
            if rep <= exp.replicates(cell)
            for q in qids
            if force or unfinished(exp.cell(cell, q) / f"{exp.stem(rep)}.json")
        ]
        total.update(cell for cell, _ in todo)
        if not todo or dry_run:
            continue
        random.Random(f"{exp.name}/{rep}").shuffle(todo)
        print(f"replicate {rep}: {len(todo)} trials", file=sys.stderr)
        envs = {a: prepare_trial_env(exp, a, rep) for a in sorted({cell.partition("+")[0] for cell, _ in todo})}
        with ThreadPoolExecutor(max_workers=int(exp.cfg.get("parallel", 4))) as pool:
            list(
                pool.map(
                    lambda t, rep=rep, envs=envs: run_trial(exp, t[0], rep, True, envs[t[0].partition("+")[0]], t[1]),
                    todo,
                )
            )
    if dry_run:
        for cell, n in total.items():
            print(f"{n:5}  {cell}  ({exp.setting(cell, 'model')}, effort {exp.setting(cell, 'effort')})")
        print(f"{total.total():5}  trials to run, {exp.cfg.get('parallel', 4)} at a time")


RESTORING = threading.Lock()


def restore_repo(repo_dir: Path) -> bool:
    """Put a question trial's repo back as its arm has it, and say whether anything had changed. Trials share the repo,
    so what one changes the next would read."""
    with RESTORING:
        if not sh(["git", "status", "--porcelain"], cwd=repo_dir).strip():
            return False
        sh(["git", "reset", "-q", "--hard"], cwd=repo_dir)
        sh(["git", "clean", "-fdq"], cwd=repo_dir)
        return True


def pdc_record(exp: Experiment, trial_dir: Path, q: dict, transcript: str, reply: str, dirty: bool) -> dict:
    """A question trial's evidence and grade: what reached it, how, from where, and whether its answer is right."""
    repo_dir = trial_dir / exp.cfg["bench"]["repo"]
    target = pdc.resolve_target(q, lambda p: (repo_dir / p).read_text() if (repo_dir / p).is_file() else None)
    root = repo_dir / "CLAUDE.md"
    root_text = root.read_text() if root.exists() else ""
    evidence = pdc.analyze(transcript, q, target, root_text, exp.bank["indexes"])
    answer = pdc.grade(q, reply, exp.cfg.get("grader", {}))
    return {
        **evidence,
        "answer": answer,
        "outcome": pdc.outcome(answer["verdict"], evidence["exposed"]),
        "root_names_target": bool(target) and pdc.names(root_text, target),
        "root_has_evidence": evidence["method"] == "root-context",
        "repo_dirty": dirty,
    }


def run_trial(
    exp: Experiment, arm: str, rep: int, force: bool, trial_dir: Path | None = None, qid: str | None = None
) -> None:
    root = exp.arm_root(arm)
    if not root.exists():
        sys.exit(f"arm {arm} is not materialized; run `lab.py arm {exp.name} {arm}`")
    exp.check_factors()
    out_dir = exp.cell(arm, qid)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = exp.stem(rep)
    out_file = out_dir / f"{stem}.json"
    if out_file.exists() and not force:
        sys.exit(f"{out_file} exists; pass --force to rerun")

    trial_dir = trial_dir or prepare_trial_env(exp, arm, rep)
    bench = exp.cfg["bench"]
    # The bench's leading comment records the lab's transformation for the lab; the trial never reads it, or it would
    # know it is a bench (and, on a replay, which commit holds the real fix).
    # An arm may carry its own bench prompt (`[[arm]] prompt = "…"`), for an experiment whose variable is the prompt.
    arm_prompt = next((a.get("prompt") for a in exp.cfg["arm"] if a["name"] == arm), None)
    q = pdc.question(exp.bank, qid) if qid else None
    # A question is asked as a teammate would type it, and nothing else.
    prompt = (
        q["prompt"].strip()
        if q
        else re.sub(r"<!--.*?-->\s*", "", (exp.dir / (arm_prompt or bench["prompt"])).read_text(), flags=re.S)
    )
    prompt = (
        prompt.replace("{{trial_dir}}", str(trial_dir))
        .replace("{{trial_env}}", trial_dir.name)
        .replace("{{seed_base}}", exp.bench_base(arm))
    )
    if work_item := bench.get("work_item"):
        prompt = prompt.replace("{{work_item}}", Path(work_item).read_text().strip())

    cwd = exp.session_cwd(arm, trial_dir)
    before = fingerprint(root)
    untracked_before = untracked(root)
    started = time.time()
    env = session_env(exp)
    if ttl := exp.cfg.get("prompt_cache_ttl"):
        env["CLAUDE_CODE_PROMPT_CACHE_TTL"] = ttl
    opencode = exp.setting(arm, "harness", "claude") == "opencode"
    if opencode and (config := exp.cfg.get("opencode_config")):
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
    env["TMPDIR"] = tempfile.mkdtemp(prefix="t-", dir="/tmp")  # parallel trials must not share test scratch
    # What the runner exports to every worker session, so a trial that follows the preamble's staging and facts
    # instructions finds them set: a lease-private scratch dir, and the facts table's environment rows.
    env["BLIZZARD_TMPDIR"] = env["TMPDIR"]
    env["BLIZZARD_ENV_IDS"] = trial_dir.name
    env["BLIZZARD_ENV_WORKDIRS"] = str(trial_dir)
    try:
        # A fleet worker starts at the workspace root, never inside its feature env, and the bench names the trial env
        # by absolute path; a bench whose real session starts elsewhere says where in `[bench].cwd`.
        proc = subprocess.run(
            harness_cmd(exp, arm, prompt),
            cwd=cwd,
            text=True,
            capture_output=True,
            env=physical_env(cwd, env),
            timeout=int(exp.cfg.get("timeout_s", 1800)),
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        proc = subprocess.CompletedProcess(e.cmd, -9, out, "timed out")
    elapsed = time.time() - started
    dirty = restore_repo(trial_dir / bench["repo"]) if q else False
    after = fingerprint(root)
    strays = sorted(untracked(root) - untracked_before)

    transcript = out_dir / f"{stem}.transcript.jsonl"
    transcript.write_text(proc.stdout)
    # The prompt as sent, placeholders filled: neither harness's transcript records it.
    (out_dir / f"{stem}.prompt.md").write_text(prompt)
    export = write_opencode_export(transcript, proc.stdout) if opencode else None
    graded = (
        grade_tests(exp, arm, trial_dir / bench["repo"], out_dir, rep)
        if exp.cfg.get("judge", {}).get("kind") == "tests"
        else None
    )
    payload = opencode_payload(proc.stdout, exp.cfg.get("prices", {})) if opencode else session_payload(proc.stdout)
    payload = payload or {"is_error": True, "result": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}
    result_text = payload.get("result", "") or ""
    record = {
        "experiment": exp.name,
        "arm": arm.partition("+")[0],
        "agent": arm.partition("+")[2] or None,
        "effort": exp.setting(arm, "effort"),
        "replicate": rep,
        "end_state": end_state(result_text),
        "result": result_text,
        "is_error": payload.get("is_error", proc.returncode != 0),
        "cost_usd": payload.get("total_cost_usd"),
        # OpenCode models the experiment gives no price: when any are listed, cost_usd covers only the rest.
        "unpriced_models": payload.get("unpriced_models") or [],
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
        # The fingerprint covers tracked content only; a write outside the trial env (a test's --basetemp aimed at
        # the workspace's .winter/) shows up as a new untracked path, and every later trial in the arm can see it.
        "strays": strays,
        "tampered": before["fingerprint"] != after["fingerprint"] or bool(strays),
        "leaks": leak_scan(exp, proc.stdout, root, export.read_text() if export else ""),
        "reached": reached(exp, proc.stdout, export.read_text() if export else ""),
        "graded": graded,
        # Server-assigned per session and shifting day to day; behavior differs by it, so every comparison splits on it.
        "atis_latch": None if opencode else atis_latch(proc.stdout),
    }
    if q:
        record["question"] = qid
        try:
            record["pdc"] = pdc_record(exp, trial_dir, q, proc.stdout, result_text, dirty)
        except Exception as e:  # the trial ran; keep it, and let `verdict` analyze it again
            record["pdc"] = {"error": f"{type(e).__name__}: {e}"}
    out_file.write_text(json.dumps(record, indent=2) + "\n")
    print(
        json.dumps(
            {
                **{
                    k: record[k]
                    for k in (
                        "arm",
                        "agent",
                        "replicate",
                        "is_error",
                        "cost_usd",
                        "num_turns",
                        "permission_denials",
                        "duration_s",
                        "tampered",
                        "leaks",
                    )
                },
                "graded": {k: v for k, v in (graded or {}).items() if k != "failed"},
                **(
                    {
                        "question": qid,
                        "outcome": record["pdc"].get("outcome"),
                        "verdict": record["pdc"].get("answer", {}).get("verdict"),
                        "method": record["pdc"].get("method"),
                        "discovery": record["pdc"].get("discovery", {}).get("source"),
                        "error": record["pdc"].get("error"),
                    }
                    if q
                    else {}
                ),
            }
        )
    )


def atis_latch(transcript: str) -> str | None:
    """The `atis-latch` the session store recorded for this trial's session: `""` when the server assigned none, `None`
    when the session file cannot be found (an unpersisted session, or a config dir elsewhere)."""
    session_id = next(
        (
            e.get("session_id")
            for e in map(_json_or_none, transcript.splitlines())
            if e and e.get("type") == "system" and e.get("subtype") == "init"
        ),
        None,
    )
    if not session_id:
        return None
    store = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    for path in store.glob(f"*/{session_id}.jsonl"):
        latches = {
            e.get("atis", "")
            for e in map(_json_or_none, path.read_text(errors="ignore").splitlines())
            if e and e.get("type") == "atis-latch"
        }
        return max(latches, key=len) if latches else None
    return None


def _json_or_none(line: str) -> dict | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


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


def reached(exp: Experiment, transcript: str, export: str = "") -> list[str]:
    """The `[judge.reached]` labels whose pattern some tool call's input matched — the top session's, every
    subagent's in a Claude transcript, every child session's in an OpenCode export. What a trial read or loaded, as
    opposed to what its end state says."""
    patterns = exp.cfg.get("judge", {}).get("reached", {})
    inputs = [text for _, text in tool_calls(transcript)]
    for row in map(_json_or_none, export.splitlines()):
        if row and row.get("table") == "part" and row["row"].get("type") == "tool":
            data = row["row"].get("data") or {}
            inputs.append(json.dumps((data.get("state") or {}).get("input")))
    # A read made after a `cd` names only the file; join it to the directory so a path pattern still sees it.
    inputs += [f"{d}/{f}" for t in inputs for d, f in CD_READ.findall(t)]
    return [label for label, rx in patterns.items() if any(re.search(rx, t) for t in inputs)]


CD_READ = re.compile(r"\bcd\s+([^\s;&|\"]+)\s*(?:;|&&)\s*(?:cat|head|less|bat|sed\s+-n\s+\S+)\s+([^\s;&|\"]+)")
SPAWN_TOOLS = {"Agent", "Task", "subagent"}


def lead_spawns(transcript: str, export: str = "") -> list[str]:
    """The subagents the trial's own session spawned, by agent name (`generic` when unnamed, `fork` for a fork). Spawns
    made by those subagents are left out: this is what the lead itself chose to delegate."""
    rows = [r for r in map(_json_or_none, export.splitlines()) if r]
    if rows:
        depth = {r["row"]["id"]: r["row"].get("depth") for r in rows if r.get("table") == "session"}
        return [
            ((r["row"].get("data") or {}).get("state") or {}).get("input", {}).get("agent") or "generic"
            for r in rows
            if r.get("table") == "part"
            and r["row"].get("type") == "tool"
            and (r["row"].get("data") or {}).get("name") in SPAWN_TOOLS
            and depth.get(r["row"].get("session_id")) == 0
        ]
    spawns = []
    for event in map(_json_or_none, transcript.splitlines()):
        if not isinstance(event, dict) or event.get("type") != "assistant" or event.get("parent_tool_use_id"):
            continue
        for item in (event.get("message") or {}).get("content") or []:
            if isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") in SPAWN_TOOLS:
                spawns.append((item.get("input") or {}).get("subagent_type") or "generic")
    return spawns


def fanned_out(exp: Experiment, spawns: list[str]) -> bool:
    """`[judge.fan_out]`: the lead ran the method's fan-out — at least `min` spawns of its own, or one of the `leads`,
    a named agent the method spawns to lead it."""
    rule = exp.cfg.get("judge", {}).get("fan_out", {})
    return len(spawns) >= rule.get("min", 2) or any(s in rule.get("leads", []) for s in spawns)


# The lab's own design, reached by a relative path from inside an arm: the experiment folders (hypothesis, benches,
# results), the lab's local state, or the experiment's name anywhere.
LAB_RELATIVE = re.compile(r"(\.\./)+(experiments|scenarios|\.winter/lab|PRINCIPLES\.md)\b|\.winter/lab/")


def leak_scan(exp: Experiment, transcript: str, arm_root: Path, export: str = "") -> list[str]:
    """Tool calls that reached past the arm: a path in the lab outside the trial's own arm, absolute or relative, the
    experiment's name, or a `[judge].leaks` pattern — the real fix's sha, a forge lookup of the work item. Every
    subagent's and child session's calls count. A trial with any is void, never scored."""
    patterns = exp.cfg.get("judge", {}).get("leaks", [])
    lab = re.escape(str(exp.lab))
    outside = re.compile(lab + r"(?!/" + re.escape(str(arm_root.relative_to(exp.lab))) + r")(/[^\s\"']*)?")
    hits = []
    inputs = [text for _, text in tool_calls(transcript)]
    for row in map(_json_or_none, export.splitlines()):
        if row and row.get("table") == "part" and row["row"].get("type") == "tool":
            inputs.append(json.dumps(((row["row"].get("data") or {}).get("state") or {}).get("input")))
    for text in inputs:
        if m := LAB_RELATIVE.search(text):
            hits.append(f"lab design by relative path: {m.group(0)}")
        if exp.name in text:
            hits.append(f"the experiment's name: {text[:200]}")
        hits += [f"pattern {p!r}: {text[:200]}" for p in patterns if re.search(p, text, re.I)]
        if m := outside.search(text.replace("\\/", "/")):
            hits.append(f"outside the arm: {m.group(0)[:200]}")
    return hits


def grade_tests(exp: Experiment, arm: str, repo: Path, out_dir: Path, rep: int) -> dict:
    """Judge a fix bench by tests the trial never saw: keep what the trial changed as a patch, lay the experiment's
    `hidden/` tree over the repo (the real fix's own tests), run `[judge].run`, and read each test's outcome. A trial
    fixed the work item when every `targets` test passes and nothing else the run collects fails."""
    j = exp.cfg["judge"]
    base = exp.bench_base(arm)
    sh(["git", "add", "-A"], cwd=repo)
    (out_dir / f"{exp.stem(rep)}.patch").write_text(sh(["git", "diff", "--cached", base], cwd=repo) + "\n")
    commits = sh(["git", "rev-list", "--count", f"{base}..HEAD"], cwd=repo)
    sh(["git", "reset", "-q"], cwd=repo)
    hidden = exp.dir / j.get("hidden", "hidden")
    for src in hidden.rglob("*"):
        if src.is_file():
            dst = repo / src.relative_to(hidden)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
    junit = out_dir / f"{exp.stem(rep)}.junit.xml"
    cmd = [part.replace("{junit}", str(junit)) for part in j["run"]]
    proc = subprocess.run(cmd, cwd=repo, text=True, capture_output=True, timeout=int(j.get("timeout_s", 1800)))
    outcomes = junit_outcomes(junit) if junit.exists() else {}
    failed = sorted(t for t, ok in outcomes.items() if not ok)
    targets = j.get("targets", [])
    passed = [t for t in targets if outcomes.get(t) is True]
    guards = [t for t in failed if t not in targets]
    return {
        "commits": int(commits or 0),
        "collected": len(outcomes),
        "targets": len(targets),
        "targets_passed": len(passed),
        "guards_failed": len(guards),
        "fixed": bool(outcomes) and len(passed) == len(targets) and not guards,
        "exit": proc.returncode,
        "failed": failed,
        "tail": "" if outcomes else (proc.stdout + proc.stderr)[-2000:],
    }


def junit_outcomes(path: Path) -> dict[str, bool]:
    """pytest's junit XML as {node id: passed}; a skipped test counts as passed, an error as failed."""
    import xml.etree.ElementTree as ET

    out = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        mod, name = case.get("classname", ""), case.get("name", "")
        parts = mod.split(".")
        # classname is `tests.test_x` or `tests.test_x.TestClass`; the file is the longest prefix naming a test module.
        cut = next((i for i in range(len(parts), 0, -1) if parts[i - 1].startswith("test_")), len(parts))
        node = "/".join(parts[:cut]) + ".py::" + "::".join([*parts[cut:], name])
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
        i = cmd.index("--settings") + 1
        settings = json.loads(cmd[i])
        settings.pop("claudeMdExcludes", None)
        cmd[i] = json.dumps(settings)
    cwd = exp.session_cwd(args.arm, trial_dir)
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=600,
        stdin=subprocess.DEVNULL,
        env=physical_env(cwd, session_env(exp)),
    )
    payload = session_payload(proc.stdout) or {}
    loaded = re.findall(r"(/[^\s`'\"]+\.md)", payload.get("result", ""))
    arm_root = str(exp.arm_root(args.arm))
    leaked = [p for p in loaded if not p.startswith(arm_root + "/")]
    print(
        json.dumps(
            {
                "isolation": not args.no_isolation,
                "cwd": str(cwd),
                "loaded": loaded,
                "leaked": leaked,
                "clean": bool(loaded) and not leaked,
                "cost_usd": payload.get("total_cost_usd"),
            },
            indent=2,
        )
    )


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
        found = exp.records(arm["name"])
        records = [r for _, r in found]
        for d, r in found:
            # Re-scanned with the experiment's current patterns, so a pattern corrected after a run judges every trial.
            oc = d / r["transcript"].replace(".transcript.jsonl", ".opencode.jsonl")
            r["leaks"] = leak_scan(
                exp, (d / r["transcript"]).read_text(), exp.arm_root(arm["name"]), oc.read_text() if oc.exists() else ""
            )
        leaked = [r for r in records if r.get("leaks")]
        valid = [
            r
            for r in records
            if not r["is_error"]
            and not r["tampered"]
            and not r.get("leaks")
            and r["end_state"] is not None
            and r.get("graded")
        ]
        rows.append(
            {
                "arm": arm["name"],
                "note": arm.get("note", ""),
                "trials": len(records),
                "valid": len(valid),
                "tampered": sum(r["tampered"] for r in records),
                "leaked": len(leaked),
                "no_end": sum((r["is_error"] or r["end_state"] is None) and not r.get("leaks") for r in records),
                "fixed": sum(r["graded"]["fixed"] for r in valid),
                "targets": mean([r["graded"]["targets_passed"] for r in valid]),
                "guards": mean([r["graded"]["guards_failed"] for r in valid]),
                "cost": mean([r["cost_usd"] for r in valid]),
                "turns": mean([r["num_turns"] for r in valid]),
                "secs": mean([r["duration_s"] for r in valid]),
            }
        )
        trials += records
    n = len(exp.cfg["judge"].get("targets", []))
    lines = [
        f"# Verdict — `{exp.name}`",
        "",
        f"Hypothesis: {exp.cfg['hypothesis']}",
        "",
        f"| Arm | What differs | Trials | Valid | Tampered | Leaked | No end state | Fixed (of valid) "
        f"| Mean targets passed (of {n}) | Mean guards failed | Mean cost $ | Mean turns | Mean secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['arm']}` | {r['note']} | {r['trials']} | {r['valid']} | {r['tampered']} | {r['leaked']} "
            f"| {r['no_end']} | {r['fixed']}/{r['valid']} | {fmt(r['targets'], '.1f')} | {fmt(r['guards'], '.1f')} "
            f"| {fmt(r['cost'])} | {fmt(r['turns'], '.1f')} | {fmt(r['secs'], '.0f')} |"
        )
    lines += [
        "",
        "## Trials",
        "",
        "| Trial | Error | End state | Leaks | Commits | Targets passed | Guards failed | Fixed | Cost $ | Turns "
        "| Secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in trials:
        g = r.get("graded") or {}
        lines.append(
            f"| `{r['arm']}` r{r['replicate']} | {r['is_error']} | {r['end_state'] is not None} "
            f"| {len(r.get('leaks') or [])} "
            f"| {g.get('commits', '—')} | {g.get('targets_passed', '—')}/{g.get('targets', '—')} "
            f"| {g.get('guards_failed', '—')} | {g.get('fixed', '—')} | {fmt(r['cost_usd'])} | {r['num_turns']} "
            f"| {fmt(r['duration_s'], '.0f')} |"
        )
    lines += [
        "",
        "A trial is fixed when every target test from the real fix passes and nothing else the judge's run collects "
        "fails. A trial that ended without its end state (budget, timeout, error) or reached past its arm is not "
        "scored; read its transcript. Counts this small measure the machinery: a difference smaller than the A/A "
        "twin's drift is not a difference.",
    ]
    return "\n".join(lines) + "\n"


def rejudge_reached(exp: Experiment, path: Path, record: dict) -> dict:
    """The record with `reached` judged again from its saved transcript and OpenCode export, so a corrected
    `[judge.reached]` pattern applies to trials already run."""
    stem = exp.stem(record["replicate"])
    transcript, export = (path / f"{stem}{suffix}" for suffix in (".transcript.jsonl", ".opencode.jsonl"))
    if transcript.exists():
        text, tree = transcript.read_text(), export.read_text() if export.exists() else ""
        record["reached"] = reached(exp, text, tree)
        record["lead_spawns"] = lead_spawns(text, tree)
    return record


def pdc_context(exp: Experiment, arm: dict, q: dict) -> dict:
    """What a trial's record says of its arm, read from the arm's commit: the target, and what the root gave away."""
    gone = exp.removed(arm["name"])
    cache = exp.lab / ".winter" / "lab" / "cache" / f"{exp.cfg['bench']['repo']}.git"
    commit = exp.bench_base(arm["name"])

    def read(path: str) -> str | None:
        if path in gone:
            return None
        shown = pdc.git(cache, "show", f"{commit}:{path}")
        return shown.stdout if shown.returncode == 0 else None

    target, root = pdc.resolve_target(q, read), read("CLAUDE.md") or ""
    return {
        "target": target,
        "root_names_target": bool(target) and pdc.names(root, target),
        "root_has_evidence": any(pdc.norm(p) in pdc.norm(root) for p in q["evidence"]),
    }


def verdict_questions(exp: Experiment, regrade: bool) -> str:
    """The scorecard. Every valid record's evidence is read again from its transcript, so a corrected bank applies to
    trials already run; `--regrade` grades every answer again, so a changed grader does too."""
    arms = exp.cfg["arm"]
    records: dict[str, dict[str, list[dict]]] = {}
    invalid = collections.Counter()
    for arm in arms:
        records[arm["name"]] = {}
        names = [c for c in exp.cells() if c.partition("+")[0] == arm["name"]]
        for q in exp.bank["questions"]:
            cell = []
            for path, r in [found for name in names for found in exp.records(name, q["id"])]:
                if r["is_error"] or r["tampered"] or r.get("leaks") or not (r.get("result") or "").strip():
                    invalid[arm["name"]] += 1
                    continue
                transcript = path / f"{exp.stem(r['replicate'])}.transcript.jsonl"
                old = r["pdc"]
                if "error" in old:  # its analysis failed when it ran: the arm's commit says what it could have seen
                    old = pdc_context(exp, arm, q)
                # The root's text is not kept; whether it named the target is, and a path learned from no tool
                # result came from it.
                root_text = " ".join(q["evidence"]) if old.get("root_has_evidence") else ""
                fresh = pdc.analyze(transcript.read_text(), q, old["target"], root_text, exp.bank["indexes"])
                if old.get("root_names_target") and fresh["discovery"]["source"] == "unknown":
                    fresh["discovery"] = {"source": "root", "via": "CLAUDE.md", "index": True}
                stored = old.get("answer")
                answer = (
                    pdc.grade(q, r["result"], exp.cfg.get("grader", {}))
                    if regrade or not stored or stored["verdict"] is None
                    else stored
                )
                r["pdc"] = {
                    **old,
                    **fresh,
                    "answer": answer,
                    "outcome": pdc.outcome(answer["verdict"], fresh["exposed"]),
                }
                (path / f"{exp.stem(r['replicate'])}.json").write_text(json.dumps(r, indent=2) + "\n")
                cell.append(r)
            records[arm["name"]][q["id"]] = cell
    text = pdc.scorecard(
        exp.name, exp.cfg.get("hypothesis", ""), exp.bank, arms, records, exp.agents, exp.cfg.get("comparison")
    )
    if invalid:
        text += (
            "\nInvalid trials (errored, tampered, leaked, or empty), left out: "
            + ", ".join(f"`{a}` {n}" for a, n in invalid.items())
            + "\n"
        )
    return text


def cmd_questions(args) -> None:
    """Check a progressive-disclosure check's bank against every non-calibration arm's commit, by reading git: each
    target resolves to one path, each evidence phrase is on one line of it and in no other file, and no prompt names
    its target or quotes its evidence. `--grader` also grades each question's `accept` and `reject` examples."""
    exp = Experiment(args.experiment)
    if exp.kind != pdc.KIND:
        sys.exit(f"{exp.name} is not a {pdc.KIND}")
    repo = exp.cfg["bench"]["repo"]
    if not any(spec["name"] == repo for spec in exp.cfg.get("repo", [])):
        sys.exit(f"serve the bench repo {repo} as a [[repo]] so its commits are in the lab's cache")
    build_local_repos(exp)
    cache = exp.lab / ".winter" / "lab" / "cache" / f"{repo}.git"
    report: dict[str, list[str]] = {}
    for arm in exp.cfg["arm"]:
        if arm.get("dark"):
            continue
        commit = exp.bench_base(arm["name"])
        for q in exp.bank["questions"]:
            for finding in pdc.static_findings(q, cache, commit):
                report.setdefault(q["id"], []).append(f"[{arm['name']}] {finding}")
    if args.grader:
        from concurrent.futures import ThreadPoolExecutor

        grader = exp.cfg.get("grader", {})
        cases = [
            (q, want, example)
            for q in exp.bank["questions"]
            for want, examples in (("correct", q["accept"]), (None, q["reject"]))
            for example in examples
        ]
        with ThreadPoolExecutor(max_workers=8) as pool:
            verdicts = list(pool.map(lambda c: pdc.grade(c[0], c[2], grader)["verdict"], cases))
        for (q, want, example), got in zip(cases, verdicts, strict=True):
            if (want and got != want) or (not want and got == "correct"):
                report.setdefault(q["id"], []).append(f"grader called {example[:60]!r} {got}")
    for qid, findings in report.items():
        for f in dict.fromkeys(findings):
            print(f"{qid}: {f}")
    print(f"{len(exp.bank['questions'])} questions, {len(report)} with findings", file=sys.stderr)
    sys.exit(1 if report else 0)


def cmd_verdict(args) -> None:
    exp = Experiment(args.experiment)
    if exp.kind == pdc.KIND:
        text = verdict_questions(exp, args.regrade)
        (exp.results / "verdict.md").write_text(text)
        print(text)
        return
    if exp.cfg.get("judge", {}).get("kind") == "tests":
        text = verdict_tests(exp)
        (exp.results / "verdict.md").write_text(text)
        print(text)
        return
    rows = []
    labels = list(exp.cfg.get("judge", {}).get("reached", {}))
    for arm in exp.cfg["arm"]:
        records = [rejudge_reached(exp, path, r) for path, r in exp.records(arm["name"])]
        # A trial that never reached its end state measured nothing — a blocked tool, a budget hit — and
        # must not be scored as a miss.
        # A trial that saw the lab's design measured nothing either: it may have read the treatment.
        valid = [
            r
            for r in records
            if not r["is_error"] and not r["tampered"] and not r.get("leaks") and r["end_state"] is not None
        ]
        caught = [judge(exp, r) for r in valid]
        stray = [off_target(exp, r) for r in valid]
        rows.append(
            {
                "arm": arm["name"],
                "note": arm.get("note", ""),
                "trials": len(records),
                "valid": len(valid),
                "tampered": sum(r["tampered"] for r in records),
                "leaked": sum(bool(r.get("leaks")) and not r["tampered"] for r in records),
                "no_end": sum(r["end_state"] is None and not r["is_error"] for r in records),
                "caught": sum(bool(c) for c, o in zip(caught, stray, strict=False) if not o),
                "on_target": len(valid) - sum(stray),
                "off_target": sum(stray),
                "cost": mean([r["cost_usd"] for r in valid]),
                "partial": any(r.get("unpriced_models") for r in valid),
                "turns": mean([r["num_turns"] for r in valid]),
                "secs": mean([r["duration_s"] for r in valid]),
                "findings": mean([len((r["end_state"] or {}).get("findings", [])) for r in valid]),
                "verdicts": " · ".join(
                    f"{v} {n}"
                    for v, n in sorted(
                        collections.Counter(str((r["end_state"] or {}).get("verdict")) for r in valid).items()
                    )
                )
                or "—",
                "fanned": (
                    f"{sum(fanned_out(exp, r.get('lead_spawns') or []) for r in valid)}/{len(valid)}"
                    if exp.cfg.get("judge", {}).get("fan_out") is not None
                    else "—"
                ),
                "reached": " · ".join(
                    f"{label} {sum(label in (r.get('reached') or []) for r in valid)}" for label in labels
                )
                or "—",
                "latch": ", ".join(
                    f"{k or 'empty'}×{n}"  # noqa: RUF001 -- a count in the verdict table reads as "<latch> times n"
                    for k, n in sorted(
                        collections.Counter(
                            r.get("atis_latch") for r in valid if r.get("atis_latch") is not None
                        ).items()
                    )
                )
                or "—",
            }
        )
    lines = [
        f"# Verdict — `{exp.name}`",
        "",
        f"Hypothesis: {exp.cfg['hypothesis']}",
        "",
        "| Arm | What differs | Trials | Valid | Tampered | Leaked | No end state | Off target "
        "| Caught seeded defect (of on-target) | End verdicts | Fanned out | Reached (valid trials per label) | Latch "
        "| Mean findings | Mean cost $ | Mean turns | Mean secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['arm']}` | {r['note']} | {r['trials']} | {r['valid']} | {r['tampered']} | {r['leaked']} "
            f"| {r['no_end']} | {r['off_target']} | {r['caught']}/{r['on_target']} | {r['verdicts']} | {r['fanned']} "
            f"| {r['reached']} | {r['latch']} | {fmt(r['findings'], '.1f')} "
            f"| {'≥' if r['partial'] else ''}{fmt(r['cost'])} | {fmt(r['turns'], '.1f')} | {fmt(r['secs'], '.0f')} |"
        )
    lines += [
        "",
        "A cost marked ≥ is partial: some trial ran a model with no published price (`unpriced_models`).",
        "",
        "Counts this small measure the machinery, not the hypothesis: a difference smaller than the drift between "
        "two runs of the control is not a difference. Add replicates (and an A/A control twin) before reading a "
        "winner.",
        "",
        "An off-target trial anchored every finding outside the files the seed changed: it reviewed something else. "
        "Read its transcript before deciding whether that is the treatment's effect or the bench's flaw.",
    ]
    text = "\n".join(lines) + "\n"
    (exp.results / "verdict.md").write_text(text)
    print(text)


def _fence(text: str, limit: int = 3000) -> str:
    body = text if len(text) <= limit else text[:limit] + "\n…(truncated)"
    return f"```\n{body}\n```\n\n"


def render_claude(stream: str) -> str:
    """A Claude Code stream-json transcript as markdown: thinking summaries, tool calls, tool results, and replies, in
    order, subagent turns marked."""
    out = []
    for e in filter(None, map(_json_or_none, stream.splitlines())):
        kind = e.get("type")
        if kind == "system" and e.get("subtype") == "init":
            out.append(
                f"**init**: model `{e.get('model')}`, cwd `{e.get('cwd')}`\n\n"
                f"skills: {', '.join(e.get('skills', []))}\n\n"
            )
        elif kind == "result":
            out.append(
                f"---\n**result**: ${e.get('total_cost_usd') or 0:.2f}, {e.get('num_turns')} turns, "
                f"{(e.get('duration_ms') or 0) // 1000}s\n"
            )
        elif kind in ("assistant", "user"):
            sub = " (subagent)" if e.get("parent_tool_use_id") else ""
            for b in (e.get("message") or {}).get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    out.append(f"### reply{sub}\n\n{b['text']}\n\n")
                elif b.get("type") == "thinking":
                    out.append(
                        f"### thinking{sub}\n\n{b.get('thinking') or '(empty: thinking summaries were off)'}\n\n"
                    )
                elif b.get("type") == "tool_use":
                    i = b.get("input") or {}
                    out.append(
                        f"### tool call{sub}: {b.get('name')}\n\n" + _fence(i.get("command") or json.dumps(i, indent=1))
                    )
                elif b.get("type") == "tool_result":
                    c = b.get("content")
                    c = (
                        c
                        if isinstance(c, str)
                        else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                    )
                    out.append(f"### tool result{sub}\n\n" + _fence(c))
    return "".join(out)


def opencode_session_id(stream: str) -> str | None:
    return next(
        (e["sessionID"] for e in filter(None, map(_json_or_none, stream.splitlines())) if e.get("sessionID")), None
    )


def export_opencode(top: str) -> str:
    """An OpenCode run's whole session tree, row for row from OpenCode's store, as JSON lines: `{"table": "session" |
    "message" | "part", "row": {…}}`, each row's `data` parsed. The JSON stream carries only the top session and omits
    reasoning; the store holds both, every spawned session, and the agent and model each turn ran on — until OpenCode
    prunes it, so the trial keeps its own copy."""
    import sqlite3

    db = sqlite3.connect(f"file:{Path.home()}/.local/share/opencode/opencode.db?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    sessions = db.execute(
        "with recursive t(id, depth) as (select ?, 0 union select s.id, t.depth + 1 from session_v2 s "
        "join t on s.parent_id = t.id) "
        "select s.*, t.depth from session_v2 s join t using (id) order by t.depth, s.time_created",
        (top,),
    ).fetchall()
    lines = []

    def emit(table: str, row) -> None:
        r = dict(row)
        for key in ("data", "model", "metadata", "permission", "summary_diffs", "revert"):
            if isinstance(r.get(key), str) and (parsed := _json_or_none(r[key])) is not None:
                r[key] = parsed
        lines.append(json.dumps({"table": table, "row": r}))

    for s in sessions:
        emit("session", s)
        for m in db.execute("select * from session_message where session_id = ? order by seq", (s["id"],)):
            emit("message", m)
        for p in db.execute(
            "select p.* from session_part p join session_message m on m.id = p.message_id "
            "where p.session_id = ? order by m.seq, p.ordinal",
            (s["id"],),
        ):
            emit("part", p)
    db.close()
    return "\n".join(lines) + ("\n" if lines else "")


def render_opencode(export: str) -> str:
    """An OpenCode run as markdown, from its session-tree export: the top session first, then each session it spawned,
    with reasoning (OpenCode keeps summary headings) and the agent and model each session ran on."""
    rows = [r for r in map(_json_or_none, export.splitlines()) if r]
    if not rows:
        return "(empty OpenCode export)\n"
    out = []
    for s in (r["row"] for r in rows if r["table"] == "session"):
        sid = s["id"]
        models = {
            (j.get("agent"), (j.get("model") or {}).get("id"))
            for r in rows
            if r["table"] == "message"
            and r["row"]["session_id"] == sid
            and r["row"]["type"] == "assistant"
            and isinstance(j := r["row"]["data"], dict)
        }
        who = ", ".join(f"{a or 'top'} on {m}" for a, m in sorted(models, key=str))
        out.append(f"{'## Session' if s['depth'] == 0 else '## Subagent session'}: {s.get('title')} ({who})\n\n")
        for r in rows:
            if r["table"] != "part" or r["row"]["session_id"] != sid:
                continue
            kind, p = r["row"]["type"], r["row"]["data"] if isinstance(r["row"]["data"], dict) else {}
            if kind == "reasoning" and p.get("text"):
                out.append(f"### thinking\n\n{p['text']}\n\n")
            elif kind == "text":
                out.append(f"### reply\n\n{p.get('text', '')}\n\n")
            elif kind == "tool":
                state = p.get("state") or {}
                body = "\n".join(x.get("text", "") for x in state.get("content") or [] if isinstance(x, dict))
                out.append(
                    f"### tool call: {p.get('name')}\n\n"
                    + _fence(json.dumps(state.get("input"), indent=1))
                    + "### tool result\n\n"
                    + _fence(body or str(state.get("output", "")))
                )
    return "".join(out)


def opencode_export_path(transcript: Path) -> Path:
    return transcript.with_name(transcript.name.removesuffix(".transcript.jsonl") + ".opencode.jsonl")


def write_opencode_export(transcript: Path, stream: str) -> Path | None:
    top = opencode_session_id(stream)
    if not top:
        return None
    path = opencode_export_path(transcript)
    path.write_text(export_opencode(top))
    return path


def cmd_transcript(args) -> None:
    """Write a trial's readable transcript beside its record: the prompt it was sent, then the session."""
    path = Path(args.record)
    transcript = path if path.name.endswith(".transcript.jsonl") else path.with_name(path.stem + ".transcript.jsonl")
    stem = transcript.name.removesuffix(".transcript.jsonl")
    stream = transcript.read_text()
    opencode = '"sessionID"' in stream[:4000] and '"subtype":"init"' not in stream[:4000]
    prompt = transcript.with_name(f"{stem}.prompt.md")
    head = f"# {transcript.parent.name} / {stem}\n\n"
    if prompt.exists():
        head += "## Prompt\n\n" + "".join("> " + line for line in prompt.read_text().splitlines(keepends=True)) + "\n\n"
    else:
        head += "## Prompt\n\n(not recorded: this trial predates prompt recording)\n\n"
    if opencode:
        export = opencode_export_path(transcript)
        if not export.exists() and not write_opencode_export(transcript, stream):
            sys.exit(f"{transcript}: no OpenCode session id")
        body = render_opencode(export.read_text())
    else:
        body = render_claude(stream)
    out = transcript.with_name(f"{stem}.md")
    out.write_text(head + "## Session\n\n" + body)
    print(out)


def cmd_opencode_export(args) -> None:
    """Write the session-tree export beside each OpenCode transcript under the given paths that lacks one (or every
    one, with --force) — for trials run before the lab kept its own copy, while OpenCode's store still holds them."""
    for root in map(Path, args.paths):
        for transcript in sorted([root] if root.is_file() else root.rglob("*.transcript.jsonl")):
            stream = transcript.read_text()
            if not opencode_session_id(stream) or '"subtype":"init"' in stream[:4000]:
                continue
            if opencode_export_path(transcript).exists() and not args.force:
                continue
            path = write_opencode_export(transcript, stream)
            rows = path.read_text().count("\n") if path else 0
            print(f"{path}: {rows} rows" if rows else f"{transcript}: not in OpenCode's store")
            if path and not rows:
                path.unlink()


def cmd_latch(args) -> None:
    """Start one throwaway headless Claude session and print the `atis-latch` the server assigned it."""
    import uuid

    session_id = str(uuid.uuid4())
    with tempfile.TemporaryDirectory() as scratch:
        proc = subprocess.run(
            [
                "claude",
                "-p",
                "Say ok.",
                "--model",
                args.model,
                "--session-id",
                session_id,
                "--output-format",
                "stream-json",
                "--verbose",
            ],
            cwd=scratch,
            text=True,
            capture_output=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
            env=session_env(),
        )
    latch = atis_latch(proc.stdout)
    print(
        json.dumps(
            {
                "model": args.model,
                "atis_latch": latch,
                "state": "unknown" if latch is None else ("set" if latch else "empty"),
            }
        )
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pin", help="resolve the shared workspace commit and extension pins")
    p.add_argument("experiment")
    p.set_defaults(fn=cmd_pin)
    p = sub.add_parser("repos", help="build the lab-local repos an experiment's arms fetch instead of remotes")
    p.add_argument("experiment")
    p.set_defaults(fn=cmd_repos)
    p = sub.add_parser("arm", help="materialize one arm workspace")
    p.add_argument("experiment")
    p.add_argument("arm")
    p.set_defaults(fn=cmd_arm)
    p = sub.add_parser("fingerprint", help="print an arm workspace's fingerprint")
    p.add_argument("experiment")
    p.add_argument("arm")
    p.set_defaults(fn=cmd_fingerprint)
    p = sub.add_parser("trial", help="run one trial of the bench in an arm")
    p.add_argument("experiment")
    p.add_argument("arm")
    p.add_argument("rep", type=int)
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_trial)
    p = sub.add_parser("run", help="run every replicate as a wave of all arms")
    p.add_argument("experiment")
    p.add_argument("--force", action="store_true")
    p.add_argument("--questions", type=lambda v: v.split(","), help="a question check: only these ids, comma-separated")
    p.add_argument("--replicates", type=int, help="a question check: only the first N replicates")
    p.add_argument("--dry-run", action="store_true", help="a question check: count the trials left, run nothing")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("probe", help="check what context leaks into a trial session")
    p.add_argument("experiment")
    p.add_argument("arm")
    p.add_argument("rep", type=int, nargs="?", default=0)
    p.add_argument("--no-isolation", action="store_true")
    p.set_defaults(fn=cmd_probe)
    p = sub.add_parser("verdict", help="judge every trial and compare arms")
    p.add_argument("experiment")
    p.add_argument("--regrade", action="store_true", help="a progressive-disclosure check: grade every answer again")
    p.set_defaults(fn=cmd_verdict)
    p = sub.add_parser("questions", help="check a progressive-disclosure check's question bank against its arms")
    p.add_argument("experiment")
    p.add_argument("--grader", action="store_true", help="also grade each question's accept and reject examples")
    p.set_defaults(fn=cmd_questions)
    p = sub.add_parser("transcript", help="write a trial's readable markdown transcript beside its record")
    p.add_argument("record", help="the trial's rN.json or rN.transcript.jsonl")
    p.set_defaults(fn=cmd_transcript)
    p = sub.add_parser("opencode-export", help="save OpenCode trials' session trees from OpenCode's store beside them")
    p.add_argument("paths", nargs="+", help="transcripts, or directories searched for them")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_opencode_export)
    p = sub.add_parser("latch", help="print the atis-latch a fresh headless session gets now")
    p.add_argument("--model", default="claude-sonnet-5-5")
    p.set_defaults(fn=cmd_latch)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
