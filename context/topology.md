# Lab topology

How the lab lays arms out on disk, and which part of it winter owns.

## The workspace under study is a nested project repo

The lab declares each workspace it studies as a `[[project_repository]]` with `nested = true`:

```toml
[[project_repository]]
name = "blizzard-workspace"
url = "git@github.com:paul-gross/blizzard-workspace.git"
nested = true
envs = 10                                          # trial envs per arm: t0 plus up to nine replicates
cmd = ["mise trust -q tools/winter-cli/mise.toml"]  # only for a commit whose CLI still has that file
```

`nested = true` makes the repo data to the lab, never an extension: its root `AGENTS.md`, skills, and agents reach
nothing in the lab's own sessions. `projects/<workspace>/` is the lab's source checkout, where every arm's branch lives;
winter never initializes it as a workspace.

The workspace's own commit must carry a winter CLI with nested-workspace support (`ws fingerprint`,
`ws update --freeze`), and it must gitignore what its `ws init` writes at its root (`.winter/config.local.toml`,
`.winter/state.toml`, `AGENTS.winter.md`), or every arm reads as dirty.

Every lab env holds a worktree of every nested repo the lab declares, so a lab studies one workspace at a time.

## Pins are frozen once, in a throwaway env

`lab.py pin` cuts lab env `<exp>-pin` at `base`, lets winter initialize it, runs `winter ws update --freeze` inside —
`ref = "<sha>"` on every standalone plus the matching `config.lock` — and saves that diff as the experiment's
`pins.patch`, with `pins.json` recording `base` and each extension's commit for reading. The env is then destroyed.
Because the pins live in the experiment folder, an arm can be rebuilt on any machine.

## Arms are nested workspaces in lab envs

`lab.py arm` builds the arm's tree — `base` + `pins.patch` + the arm's patch — in a throwaway index, commits it as the
lab (a parentless commit with the same neutral message in every arm; see
[isolation.md — Arm identity](./isolation.md#arm-identity)), and points the branch named for the env at that commit. The
env name is opaque, `w` plus a digest of the experiment and arm names ([isolation.md](./isolation.md#arm-identity)).
Then `winter ws init <env>` does the rest, because winter checks out an existing env-named branch:

1. The env's worktree `<env>/<workspace>/` on that branch — a linked git worktree, whose exclude blocks winter keeps to
   that worktree alone.
2. The entry's `cmd` (`mise trust`), run without the lab CLI's own environment.
3. The delegated keys in the arm's `.winter/config.local.toml`: `base_port` is the lab env's port base, `service_prefix`
   is `lab-<env>`, `envs_per_workspace` is `envs + 1`, and `[git]` is inherited from the lab's overlay. Nothing else
   from the lab's overlay reaches an arm.
4. A bare `winter ws init` inside the arm: its projects, its extensions at their pins, its `AGENTS.winter.md`.

An arm's port footprint is `(envs + 2)` times the studied workspace's own `ports_per_env`, 20 by default. Half of the
lab's `ports_per_env` goes to the arm and the other half to the lab env itself, so winter refuses an env whose footprint
exceeds that half: `envs = 10` needs at least 480. Raise both together. `lab.py` refuses an experiment whose
`replicates + 1` exceeds `envs`.

Re-running `arm` on a materialized arm re-runs `winter ws init` if the arm is still the same tree, and refuses if it is
not. To re-cut an arm, run `winter ws destroy <env> --force` first. The `--force` is needed because the arm's lab commit
is never pushed, so winter counts it as unpushed work.

## Trials are the arm's own feature envs

A trial runs in `t<rep>`, created with the arm's own `winter ws init t<rep>`, inside the arm's port band. The bench
repo's worktree is reset to `seed_base` (or, when the lab serves the bench repo as a variant, to that variant's commit
on `seed_base`) and the seed committed on top. The harness's working directory is the arm workspace's root, as a fleet
worker's is, and the bench names the trial env by absolute path (`{{trial_dir}}`). The trial sees the arm's routing from
the root down, exactly as a worker would. A bench whose real session starts elsewhere, such as a developer's inside a
repo checkout, sets `[bench].cwd`; see
[experiments.md — Where a session starts](./experiments.md#where-a-session-starts).

Provisioning and services are not run by the driver; a bench that needs a running stack provisions its trial env with
the arm's own `winter provision t<rep>` and `winter service up t<rep>`.

## Calling into an arm

Every `winter` call `lab.py` makes runs from the target workspace's root, with the calling CLI's `WINTER_*` variables
and virtualenv removed (winter's own rule for nested calls). That way the shim resolves the arm and runs the arm's CLI,
not the lab's.
