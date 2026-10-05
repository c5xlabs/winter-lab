#!/usr/bin/env python3
"""winter-lab driver: pin, arm, trial, probe, verdict.

Run from anywhere inside a lab workspace. Every subcommand takes an experiment
name, the directory under `experiments/` holding its `experiment.toml`.
The layout and vocabulary are owned by the extension's context/ docs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ARM_PORT_FLOOR = 20000
ARM_PORT_SPAN = 500


def sh(cmd: list[str], cwd: Path | None = None, check: bool = True, **kw) -> str:
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, **kw)
    if check and proc.returncode != 0:
        sys.exit(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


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

    def arm(self, name: str) -> dict:
        for arm in self.cfg["arm"]:
            if arm["name"] == name:
                return arm
        sys.exit(f"experiment {self.name} has no arm {name!r}")

    def arm_env(self, arm: str) -> str:
        return f"{self.name}-{arm}"

    def arm_root(self, arm: str) -> Path:
        return self.lab / self.arm_env(arm) / self.workspace

    def mirror(self) -> Path:
        """The lab's bare mirror of the workspace repo, fetched on demand."""
        path = self.lab / ".winter" / "lab" / "mirrors" / f"{self.workspace}.git"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            sh(["git", "clone", "-q", "--bare", self.cfg["workspace_url"], str(path)], timeout=900)
        sh(["git", "--git-dir", str(path), "fetch", "-q", "origin", "+refs/heads/*:refs/heads/*"], timeout=900)
        return path


# ---------------------------------------------------------------------------
# pin — resolve one commit per extension, shared by every arm
# ---------------------------------------------------------------------------


def standalone_repos(config_text: str) -> list[dict]:
    return tomllib.loads(config_text).get("standalone_repository", [])


def cmd_pin(args) -> None:
    exp = Experiment(args.experiment)
    mirror = exp.mirror()
    base_ref = exp.cfg["base"].removeprefix("origin/")
    base = sh(["git", "--git-dir", str(mirror), "rev-parse", base_ref])
    config_text = sh(["git", "--git-dir", str(mirror), "show", f"{base}:.winter/config.toml"])
    pins = {"workspace_commit": base, "extensions": {}}
    for repo in standalone_repos(config_text):
        if "ref" in repo:
            pins["extensions"][repo["name"]] = repo["ref"]
            continue
        branch = repo.get("main_branch", "HEAD")
        out = sh(["git", "ls-remote", repo["url"], branch])
        pins["extensions"][repo["name"]] = out.split()[0]
    (exp.dir / "pins.json").write_text(json.dumps(pins, indent=2) + "\n")
    print(json.dumps(pins, indent=2))


# ---------------------------------------------------------------------------
# arm — materialize one arm: a pinned workspace commit, cloned and initialized
# ---------------------------------------------------------------------------


def pin_config(text: str, pins: dict[str, str]) -> str:
    """Write `ref = <sha>` into each [[standalone_repository]] block named in pins."""
    blocks = re.split(r"(?m)^(?=\[\[?)", text)
    out = []
    for block in blocks:
        m = re.match(r"\[\[standalone_repository\]\]", block)
        name = re.search(r'(?m)^name\s*=\s*"([^"]+)"', block) if m else None
        if name and name.group(1) in pins:
            block = re.sub(r"(?m)^ref\s*=.*\n", "", block)
            block = re.sub(r'(?m)^(url\s*=.*\n)', rf'\1ref = "{pins[name.group(1)]}"\n', block, count=1)
        out.append(block)
    return "".join(out)


def env_index(lab: Path, env: str) -> int:
    state = tomllib.loads((lab / ".winter" / "state.toml").read_text())
    return int(state["env_index"][env])


def git_identity(lab: Path) -> str:
    local = lab / ".winter" / "config.local.toml"
    if not local.exists():
        return ""
    git = tomllib.loads(local.read_text()).get("git", {}).get("user", {})
    if not git:
        return ""
    return f'[git.user]\nname = "{git["name"]}"\nemail = "{git["email"]}"\n'


def cmd_arm(args) -> None:
    exp = Experiment(args.experiment)
    arm = exp.arm(args.arm)
    pins_file = exp.dir / "pins.json"
    if not pins_file.exists():
        sys.exit("run `lab.py pin` first: every arm must share one set of pins")
    pins = json.loads(pins_file.read_text())
    pins["extensions"].update(arm.get("pins", {}))

    env = exp.arm_env(args.arm)
    sh(["winter", "ws", "init", env], cwd=exp.lab)  # the env: a directory and a port-band index
    root = exp.arm_root(args.arm)
    if not root.exists():
        # A shared clone, not a worktree: objects come from the mirror, but the arm owns a real
        # .git directory, which a winter workspace root needs.
        sh(["git", "clone", "-q", "--shared", "--no-checkout", str(exp.mirror()), str(root)])
        sh(["git", "remote", "set-url", "origin", exp.cfg["workspace_url"]], cwd=root)
    branch = f"lab/{exp.name}/{args.arm}"
    sh(["git", "checkout", "-q", "-B", branch, pins["workspace_commit"]], cwd=root)

    if patch := arm.get("patch"):
        sh(["git", "apply", str(exp.dir / patch)], cwd=root)
    config = root / ".winter" / "config.toml"
    config.write_text(pin_config(config.read_text(), pins["extensions"]))
    sh(["git", "add", "-A"], cwd=root)
    sh(["git", "-c", "user.name=winter-lab", "-c", "user.email=lab@localhost", "commit", "-q", "--allow-empty", "-m", f"lab: {exp.name} arm {args.arm}\n\n{arm.get('note', '')}"], cwd=root)

    idx = env_index(exp.lab, env)
    base_port = ARM_PORT_FLOOR + idx * ARM_PORT_SPAN
    (root / ".winter" / "config.local.toml").write_text(
        "# Written by winter-lab: this arm's own service namespace and port band, so arms\n"
        "# never collide with each other or with a project workspace on the same host.\n"
        f'service_prefix = "lab{idx}"\nbase_port = {base_port}\n\n{git_identity(exp.lab)}'
    )
    print(f"initializing arm workspace {root} (clones every declared repo) …", file=sys.stderr)
    # Each arm carries its own winter CLI; mise refuses an untrusted toolchain file.
    sh(["mise", "trust", "-q", str(root / "tools" / "winter-cli" / "mise.toml")])
    sh(["winter", "ws", "init"], cwd=root, timeout=1800)
    record = {"arm": args.arm, "branch": branch, "base_port": base_port, **fingerprint(root)}
    exp.results.mkdir(parents=True, exist_ok=True)
    (exp.results / f"arm-{args.arm}.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))


# ---------------------------------------------------------------------------
# fingerprint — what an arm workspace actually is, right now
# ---------------------------------------------------------------------------


def fingerprint(root: Path) -> dict:
    head = sh(["git", "rev-parse", "HEAD"], cwd=root)
    # The definition is the tree, not the commit: two arms cut identically (an A/A pair)
    # differ only in their commit messages and must fingerprint the same.
    tree = sh(["git", "rev-parse", "HEAD^{tree}"], cwd=root)
    dirty = sh(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root)
    exts = {}
    ext_dir = root / ".winter" / "ext"
    for ext in sorted(p for p in ext_dir.iterdir() if (p / ".git").exists()) if ext_dir.exists() else []:
        exts[ext.name] = {
            "commit": sh(["git", "rev-parse", "HEAD"], cwd=ext),
            "dirty": bool(sh(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ext)),
        }
    digest = hashlib.sha256(json.dumps([tree, dirty, exts], sort_keys=True).encode()).hexdigest()[:16]
    return {"workspace_commit": head, "workspace_tree": tree, "workspace_dirty": bool(dirty), "extensions": exts,
            "fingerprint": digest}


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
        "--output-format", "json",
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


def prepare_trial_env(exp: Experiment, arm: str, rep: int) -> Path:
    root = exp.arm_root(arm)
    tenv = f"t{rep}"
    sh(["winter", "ws", "init", tenv], cwd=root, timeout=900)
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
    prompt = prompt.replace("{{trial_env}}", trial_dir.name).replace("{{seed_base}}", bench["seed_base"])

    before = fingerprint(root)
    started = time.time()
    proc = subprocess.run(harness_cmd(exp, prompt), cwd=trial_dir, text=True, capture_output=True, timeout=1800,
                          stdin=subprocess.DEVNULL)
    elapsed = time.time() - started
    after = fingerprint(root)

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {"is_error": True, "result": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}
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
    payload = json.loads(proc.stdout)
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
        rows.append({
            "arm": arm["name"],
            "note": arm.get("note", ""),
            "trials": len(records),
            "valid": len(valid),
            "tampered": sum(r["tampered"] for r in records),
            "no_end": sum(r["end_state"] is None and not r["is_error"] for r in records),
            "caught": sum(bool(c) for c in caught),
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
        "| Arm | What differs | Trials | Valid | Tampered | No end state | Caught seeded defect | Mean findings | Mean cost $ | Mean turns | Mean secs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['arm']}` | {r['note']} | {r['trials']} | {r['valid']} | {r['tampered']} | {r['no_end']} | {r['caught']}/{r['valid']} "
            f"| {fmt(r['findings'], '.1f')} | {fmt(r['cost'])} | {fmt(r['turns'], '.1f')} | {fmt(r['secs'], '.0f')} |"
        )
    lines += [
        "",
        "Counts this small measure the machinery, not the hypothesis: a difference smaller than the drift between "
        "two runs of the control is not a difference. Add replicates (and an A/A control twin) before reading a winner.",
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
