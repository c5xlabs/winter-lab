# Lab topology

How the lab lays arms out on disk, and why each choice is the way it is.

## Mirrors, not repo declarations

The workspaces under study are **not** declared in the lab's `.winter/config.toml`. Winter adopts any standalone repo
whose root carries an `AGENTS.md` as an eager extension, so declaring `blizzard-workspace` would `@`-import its entire
context into every session the lab's own operator runs. `lab.py` keeps a bare mirror per workspace at
`.winter/lab/mirrors/<workspace>.git` instead, cloned on first use and fetched on every `pin` and `arm`.

## Arms are shared clones inside lab envs

`lab.py arm` runs `winter ws init <exp>-<arm>` in the lab — the env supplies a directory and a stable env index — then
`git clone --shared` from the mirror into `<exp>-<arm>/<workspace>/`. The clone borrows the mirror's objects, so an arm
costs a checkout, not a download.

An arm is not a git worktree. Winter writes `<workspace-root>/.git/info/exclude` as a path, and in a worktree `.git` is
a file, so `winter ws init` inside a worktree-shaped arm clones and pins correctly and then fails every exclude write.
Resolving the path with `git rev-parse --git-path info/exclude` in winter would make worktree arms possible; until
then, arms are clones.

## What `lab.py arm` writes

1. Branch `lab/<exp>/<arm>` at the pinned workspace commit, the arm's patch applied, every extension's `ref` written
   from `pins.json`, committed as the lab.
2. `.winter/config.local.toml` with `service_prefix = "lab<index>"` and `base_port = 20000 + index × 500`, from the lab
   env's own index, so an arm's services never collide with another arm's or with a project workspace on the host —
   every clone of a workspace otherwise carries the same committed `base_port` and `service_prefix`. The lab's git
   identity is copied in; nothing else from any local overlay is, so an arm carries no secrets and no private repos
   unless an arm patch declares them.
3. `mise trust` on the arm's own `tools/winter-cli/mise.toml` — each arm runs the winter CLI its own commit carries.
4. `winter ws init` inside the arm: its projects, its extensions at their pins, its `AGENTS.winter.md`.

## Trials are the arm's own feature envs

A trial runs in `t<rep>`, created with the arm's own `winter ws init t<rep>`. The bench repo's worktree is reset to
`seed_base` and the seed committed on top. The harness's working directory is the trial env, so the arm's `CLAUDE.md`
is the nearest ancestor and the trial sees the arm's workspace exactly as an agent in a feature env of that workspace
would.

Provisioning and services are not run by the driver; a bench that needs a running stack provisions its trial env with
the arm's own `winter provision t<rep>` and `winter service up t<rep>`, inside the arm's port band.
