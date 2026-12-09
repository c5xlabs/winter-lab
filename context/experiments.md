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

[bench]
prompt = "bench.md"                 # the transformed node prompt; {{trial_dir}}, {{trial_env}}, {{seed_base}} substituted
repo = "blizzard"                   # the arm's project repo the seed lands in
seed_base = "<full sha>"            # the commit the trial env's repo is reset to before seeding
seed = "seed.patch"                 # applied and committed as the change the bench works on
seed_message = "…"                  # the seeded commit's message — the work item's stated intent
# as_of = "<ISO instant>"           # a replay: pin extensions and seal every repo as of then (isolation.md)
# setup = ["uv sync -q"]            # run in the bench repo before the session — what provisioning would do
# seed_author = "Name <email>"      # the seeded commit's author; default a neutral worker identity
# allowed_tools = ["Read", "Grep"]  # optional allowlist; narrows the bench below the fleet's posture

[judge]
kind = "markers"                    # every regex must match the end state or result text
markers = ["…"]
# kind = "tests"                    # a fix bench: hidden tests, a run command, targets (verdict.md)
# leaks = ["…"]                     # a tool call matching one voids the trial (isolation.md)
# [judge.reached]                   # label = regex over every tool call's input, subagents included; each record
# process = "methodology/.*/process\\.md"   # lists the labels it hit, and the verdict counts trials that hit any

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

## Lab-local repositories

An arm that needs a repository the workspace fetches from a remote to hold different content, such as an extension whose
convention is the treatment, gets it from the lab, never from a pushed branch. Declare the repository and its variants,
each a patch against the pinned commit kept in the experiment folder:

```toml
[[repo]]
name = "winter-workflow"            # a pinned standalone repository of the workspace
variants = { alias = "repos/winter-workflow/alias.patch" }

[[arm]]
name = "b"
repos = { winter-workflow = "alias" }   # an arm naming no variant gets `base`, the pinned commit
```

`lab.py repos <exp>` builds every variant: the pinned tree with the patch applied, committed with no parent and a fixed
identity, date, and message, so the same patch yields the same sha on any machine. Each variant gets its own bare repo
holding only `master`, under the lab's ignored `.winter/lab/repos/` at a digested path. `repos.json` records the shas,
and a rebuild that differs stops. `lab.py arm` builds them on demand and points the arm's `url`, `ref`, and lock entry
at its variant. Every arm is served from the lab, `base` included, so arms differ only in content. Write a variant's
patch with `git diff --cached --binary` in a clone at the pinned commit, so symlinks and renames survive.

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
