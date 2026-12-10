# Designing an experiment

An experiment is a folder `experiments/<name>/` in the lab, named for its question
([rules.md](./rules.md#name-the-experiment-for-its-question-labhypothesis-name)). It holds `experiment.toml`, the bench,
any arm patches, and a `README.md` that explains it (`lab:experiment-readme`). Every finished experiment satisfies
[rules.md](./rules.md); the `review` skill checks it.

## `experiment.toml`

```toml
hypothesis = "One sentence the verdict can support or fail to support."

workspace = "blizzard-workspace"    # the lab's nested = true project repo; the arm's directory name
base = "<full sha>"                 # the workspace commit every arm is cut from (any rev the source checkout resolves)

factors = ["treatment", "model"]   # the arm settings results are laid out by: results/<treatment>/<model>/<n>.json

harness = "claude"
model = "claude-sonnet-5-5"        # a full ID, never an alias — see models-and-cost.md
# budget_usd_per_trial = 1.50                                      # unset by default: Claude Code shows it to the model
replicates = 2                                                     # waves; each wave runs every arm once
# timeout_s = 1800                                                 # wall clock per session; a fix bench needs more
# prompt_cache_ttl = "5m"                                          # CLAUDE_CODE_PROMPT_CACHE_TTL for every trial
# setting_sources = "project,local"                                # default: user settings never reach a trial
# isolate_lab_context = true                                       # default: lab CLAUDE.md/AGENTS.md excluded
# permission_mode = "bypassPermissions"                            # default: the fleet workers' own posture
# effort = "medium"                                                # reasoning effort
# subagents_follow_arm = true                                      # bind every named workspace agent to the arm's model
# [subagents]                                                      # …or to one fixed model per harness
# claude = { model = "claude-haiku-5-5", effort = "low" }
# disallowed_tools = ["WebFetch", "WebSearch"]                     # Claude Code; OpenCode takes [opencode_config]
# account_connectors = false                                       # default: no claude.ai connectors (isolation.md)

[bench]
prompt = "bench.md"                 # the transformed node prompt; {{trial_dir}}, {{trial_env}}, {{seed_base}} substituted
repo = "blizzard"                   # the arm's project repo the seed lands in
seed_base = "<full sha>"            # the commit the trial env's repo is reset to before seeding
seed = "seed.patch"                 # applied and committed as the change the bench works on
seed_message = "…"                  # the seeded commit's message — the work item's stated intent
# as_of = "<ISO instant>"           # a replay: pin extensions and seal every repo as of then (isolation.md)
# setup = ["uv sync -q"]            # run in the bench repo before the session — what provisioning would do
# cwd = "{{trial_dir}}/blizzard"     # where the session starts; default the arm workspace's root (see below)
# seed_author = "Name <email>"      # the seeded commit's author; default a neutral worker identity
# allowed_tools = ["Read", "Grep"]  # optional allowlist; narrows the bench below the fleet's posture

[judge]
kind = "markers"                    # every regex must match the end state or result text
markers = ["…"]
# kind = "tests"                    # a fix bench: hidden tests, a run command, targets (verdict.md)
# leaks = ["…"]                     # a tool call matching one voids the trial (isolation.md)
# [judge.reached]                   # label = regex over every tool call's input, subagents included, a `cd` joined
# process = "methodology/.*/process\\.md"   # to the file read after it; the verdict counts valid trials per label
# [judge.fan_out]                   # the lead itself spawned at least `min` subagents, or one of `leads`
# min = 2                           # (named agents that lead a method); the verdict counts valid trials that did
# leads = ["faceted-reviewer"]

[[arm]]
name = "a"
note = "control"
treatment = "baseline"              # a value for every factor; a factor may also be a setting (model, effort, harness)

[[arm]]
name = "b"
note = "what differs, in a few words"
treatment = "no-context"
patch = "arms/b.patch"              # a diff against the pinned workspace: base + pins.patch
```

## Comparing models and harnesses

An `[[arm]]` may set its own `harness` (`claude` or `opencode`), `model`, and `effort`; each overrides the experiment's.
An OpenCode model is `provider/model`. With `subagents_follow_arm`, the driver writes the arm's
`[agent_model_overrides]` to its `config.local.toml`, so a trial that delegates stays on the model under test; each
trial record's `subagents` and `model_usage` show whether it did.

OpenCode on a subscription reports no cost. Give each of its models, subagent bindings included, a
`[prices."provider/model"]` table (`input`, `cache_read`, `cache_write`, `output`, per MTok) and the driver prices the
session tree's tokens. A model with no published price goes in `unpriced = { "provider/model" = "why" }`, and its trials
report partial cost (`lab:price-every-model`). `[opencode_config]` is passed to OpenCode as its config, for example
`[opencode_config.permission]` to deny web tools.

## Where a session starts

A trial starts where the real session it stands for starts, because Claude Code loads the `CLAUDE.md` of its start
directory and of every ancestor at launch, and the rest only when a tool reads a file beside one. A fleet worker starts
at the workspace root, which is the default. A bench that stands for a developer working inside one repository, such as
a study of a project's own context with no workspace routing above it, sets `[bench].cwd` to a directory in the trial
env, `{{trial_dir}}` and `{{trial_env}}` substituted. `lab.py` refuses a `cwd` outside the arm, and `probe` starts in
the same place, so the probe lists what the trial will load.

## Lab-local repositories

An arm that needs a repository the workspace fetches from a remote to hold different content, such as an extension whose
convention is the treatment or a project's own `CLAUDE.md`, gets it from the lab, never from a pushed branch. Declare
the repository and its variants, each a patch kept in the experiment folder:

```toml
[[repo]]
name = "winter-workflow"            # a pinned standalone repository of the workspace
variants = { alias = "repos/winter-workflow/alias.patch" }

[[arm]]
name = "b"
repos = { winter-workflow = "alias" }   # an arm naming no variant gets `base`, the pinned commit
```

`lab.py repos <exp>` builds every variant with a fixed identity, date, and message, so the same patch yields the same
sha on any machine. Each variant gets its own bare repo under the lab's ignored `.winter/lab/repos/` at a digested path,
borrowing its objects from one cached clone of the repository. `repos.json` records the shas, and a rebuild that differs
stops. `lab.py arm` builds them on demand. Every arm is served from the lab, `base` included, so arms differ only in
content. Write a variant's patch with `git diff --cached --binary` in a clone at the commit it applies to, so symlinks
and renames survive.

- **A pinned standalone** (an extension): the pinned tree with the patch applied, one parentless commit on `master`. The
  arm's `url`, `ref`, and lock entry point at it.
- **A project repository** (`[[project_repository]]` with an explicit `name`): one commit on top of the variant's
  `base`, carrying the patch, on the repository's main branch. The `base` variant's commit carries only the shared
  `patch` (below), or nothing, so every arm's history has the same shape, and the history below is the real one, because
  agents read `git log` and `git blame` in a real checkout. `base` defaults to `[bench].seed_base` for the bench repo;
  any other project repo names its own. A project repo with no `patch` and no variants is served at `base` itself, with
  no commit above it: a replayed change reviewed in place reads its real history. Set `message` to what a real commit
  carrying the change would say, and `author` (`"Name <email>"`) to someone who would make it; every variant uses both,
  dated as its `base`. The arm's `url` points
  at the variant; a bench repo's trial env is reset to the variant's commit, which is what `{{seed_base}}` then names.

```toml
[[repo]]
name = "app"                        # a named project repository of the workspace, here the bench repo
message = "Update contributor guide"
author = "A. Developer <dev@example.com>"
patch = "repos/app/no-external-writes.patch"          # optional; every variant, base included, carries it first
variants = { terse = "repos/app/terse-claude-md.patch" }
```

A repository's `patch` holds something constant across every arm: it is applied first in every variant, `base` included,
and each variant's own patch is written against the result. Use it to take out an instruction that would make a trial
act outside the lab, such as a contributor rule to file a tracker ticket before branching, when that instruction is not
what the experiment studies. It changes what every arm measures, so the experiment's README names it.

A trial that runs `git show HEAD~1` under the seeded commit sees its variant's change; in the `base` arm it sees an
empty commit. Keep the message neutral to every variant, as the arm commit is
([isolation.md — Arm identity](./isolation.md#arm-identity)).

## Scenarios

A scenario is a replayable piece of real work several experiments share: `scenarios/<name>/` in the lab, holding
`scenario.toml` (the `[bench]` keys `repo`, `seed_base`, `seed`, `seed_message`, `as_of`, `setup`, `work_item`, and any
`leaks` patterns), its patch, and `work-item.md`. `[bench].scenario = "<name>"` loads it, and the bench prompt's
`{{work_item}}` becomes the work item.

## Turning a graph node into a bench

Start from the whole envelope a real session of the node receives (`lab:faithful-envelope`). For blizzard that is the
runner's preamble (`src/blizzard/runner/harness/prompts/blizzard_preamble.md`), the workspace prompt, the facts table
(runner, chunk, lease, environment, workdir, repository), then the node's prompt
(`src/blizzard/hub/graphs/<graph>/prompts/<node>.md`) and its `.judgement.md`. Transform it in three moves:

1. **Keep** the role, the axes, the rules, and the output shape verbatim. The bench must exercise what the fleet really
   runs.
2. **Seed** every input the node would read from an upstream node or asset. A `blizzard runner artifact get …` read
   becomes the input stated where the node would have read it, or a file in the trial env. The change a node works on
   becomes `seed.patch`, committed on `seed_base`. Say plainly which inputs do not exist ("there is no plan asset"), as
   the real prompt would.
3. **End** wherever the node would publish an asset or render a judgement. The bench prints the asset's content and the
   chosen exit as one fenced `json` block and stops.

Each replaced instruction fills its role in the envelope's own voice and never explains itself (`lab:fill-the-role`).
"The change and the work item are given below" is a filled role; "this is an offline replay, the runner is unavailable"
tells the trial its work is not real. Leave out the runner verbs rather than forbid them.

Point the bench at its target by absolute path, `{{trial_dir}}/<repo>`: given a relative `git -C <repo> …`, an agent
will sometimes `cd ..` first. In review-harness-ablation-3 and -4, reviewers in every arm, the control included, ran the
bench's `git -C blizzard show HEAD` from the wrong directory, landed on the arm workspace's own HEAD, and spent extra
turns finding the seeded repo. A wandering trial costs more and is noisier, and it hides a real effect if the treatment
changes how well the agent finds its way.

Put a comment at the top of `bench.md` recording what was kept, seeded, and ended. The driver strips HTML comments
before sending the prompt, so the trial never reads it. A bench whose node resumes a session begun upstream cannot be
seeded faithfully; say so in the hypothesis rather than pretend.

## Arms

- Extension versions are pinned once per experiment: `lab.py pin` freezes every extension at its current commit with
  `winter ws update --freeze` and saves the diff (`ref = "<sha>"` lines plus `.winter/config.lock`) as `pins.patch`.
  Every arm is cut from `base` + `pins.patch`.
- An arm patch is a diff against that pinned workspace, so write it after `pin`. `pin` reports any arm patch that no
  longer applies. A patch is how an arm changes a workspace file, adds or removes an extension, rewrites a convention,
  or moves one extension to another commit (the way to test an older or newer harness). A patch that adds, removes, or
  re-pins a standalone edits its `config.lock` entry in the same diff; otherwise winter rewrites the lock during init
  and the arm reads as dirty.
- Always include the control and an A/A twin. The twin costs a third more and is the only measure of how far two
  identical runs drift.

## Seeded defects

A bench that reviews a change can measure what a gate misses: plant one defect in `seed.patch` that the code's own
contract or tests rule out, and write `[judge].markers` that match a finding naming it. Make the defect plausible —
inside an otherwise sensible change, under a commit message that argues for the change — or the bench measures attention
to the obvious.

## Replaying real work

The strongest bench is a real chunk replayed: its work item (the forge issue the hub ingested) verbatim as the prompt,
`seed_base` the parent of its real fix, `as_of` the fix's commit instant, and a `tests` judge built from the fix's own
tests. Strip the runner plumbing (artifact reads, pushes, declarations) and end on a local commit plus a JSON summary.
Pick a fix whose tests drive behavior through public seams, and check the workspace commit (`base`) for anything that
describes the fix. replay-715 is the worked example.
