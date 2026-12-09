# Designing an experiment

An experiment is a folder `experiments/<name>/` in the lab. Its name becomes part of every arm's env name, so keep it
short and kebab-case.

## `experiment.toml`

```toml
hypothesis = "One sentence the verdict can support or fail to support."

workspace = "blizzard-workspace"    # the lab's nested = true project repo; the arm's directory name
base = "<full sha>"                 # the workspace commit every arm is cut from (any rev the source checkout resolves)

harness = "claude"
model = "claude-sonnet-5-5"        # a full ID, never an alias — see models-and-cost.md
budget_usd_per_trial = 1.50                                        # the harness stops itself here
replicates = 2                                                     # waves; each wave runs every arm once
# timeout_s = 1800                                                 # wall clock per session; a fix bench needs more
# prompt_cache_ttl = "5m"                                          # CLAUDE_CODE_PROMPT_CACHE_TTL for every trial
# setting_sources = "project,local"                                # default: user settings never reach a trial
# isolate_lab_context = true                                       # default: lab CLAUDE.md/AGENTS.md excluded
# permission_mode = "bypassPermissions"                            # default: the fleet workers' own posture
# effort = "medium"                                                # reasoning effort
# subagents_follow_arm = true                                      # bind every workspace subagent to the arm's model
# disallowed_tools = ["WebFetch", "WebSearch"]                     # Claude Code; OpenCode takes [opencode_config]

[bench]
prompt = "bench.md"                 # the transformed node prompt; {{trial_dir}}, {{trial_env}}, {{seed_base}} substituted
repo = "blizzard"                   # the arm's project repo the seed lands in
seed_base = "<full sha>"            # the commit the trial env's repo is reset to before seeding
seed = "seed.patch"                 # applied and committed as the change the bench works on
seed_message = "…"                  # the seeded commit's message — the work item's stated intent
# as_of = "<ISO instant>"           # a replay: pin extensions and seal every repo as of then (isolation.md)
# setup = ["uv sync -q"]            # run in the bench repo before the session — what provisioning would do
# allowed_tools = ["Read", "Grep"]  # optional allowlist; narrows the bench below the fleet's posture

[judge]
kind = "markers"                    # every regex must match the end state or result text
markers = ["…"]
# kind = "tests"                    # a fix bench: hidden tests, a run command, targets (verdict.md)
# leaks = ["…"]                     # a tool call matching one voids the trial (isolation.md)

[[arm]]
name = "a"
note = "control"

[[arm]]
name = "b"
note = "what differs, in a few words"
patch = "arms/b.patch"              # a diff against the pinned workspace: base + pins.patch
```

## Comparing models and harnesses

An `[[arm]]` may set its own `harness` (`claude` or `opencode`), `model`, and `effort`; each overrides the experiment's.
An OpenCode model is `provider/model`. With `subagents_follow_arm`, the driver writes the arm's
`[agent_model_overrides]` to its `config.local.toml`, so a trial that delegates stays on the model under test; each
trial record's `subagents` and `model_usage` show whether it did.

OpenCode on a subscription reports no cost. Give each of its models a `[prices."provider/model"]` table (`input`,
`cache_read`, `cache_write`, `output`, per MTok) and the driver prices the session tree's tokens.
`[opencode_config]` is passed to OpenCode as its config, for example `[opencode_config.permission]` to deny web tools.

## Scenarios

A scenario is a replayable piece of real work several experiments share: `scenarios/<name>/` in the lab, holding
`scenario.toml` (the `[bench]` keys `repo`, `seed_base`, `seed`, `seed_message`, `as_of`, `setup`, `work_item`, and any `leaks` patterns), its patch, and
`work-item.md`. `[bench].scenario = "<name>"` loads it, and the bench prompt's `{{work_item}}` becomes the work item.

## Turning a graph node into a bench

Start from the node's real prompt (for blizzard, `src/blizzard/hub/graphs/<graph>/prompts/<node>.md` and its
`.judgement.md`) and transform it in three moves:

1. **Keep** the role, the axes, the rules, and the output shape verbatim — the bench must exercise what the fleet really
   runs.
2. **Seed** every input the node would read from an upstream node or asset. A `blizzard runner artifact get …` read
   becomes a fact stated in the prompt or a file in the trial env; the change a node works on becomes `seed.patch`,
   committed on `seed_base`. Say plainly which inputs do not exist ("there is no plan asset").
3. **End** wherever the node would publish an asset or render a judgement: the bench prints the asset's content and the
   chosen exit as one fenced `json` block and stops. Forbid `blizzard runner` outright — it does not exist here.

Point the bench at its target by absolute path, `{{trial_dir}}/<repo>`: given a relative `git -C <repo> …`, an agent
will sometimes `cd ..` first. In review-harness-ablation-3 and -4, reviewers in every arm, the control included, ran the
bench's `git -C blizzard show HEAD` from the wrong directory, landed on the arm workspace's own HEAD, and spent extra
turns finding the seeded repo. A wandering trial costs more and is noisier, and it hides a real effect if the treatment
changes how well the agent finds its way.

Put a comment at the top of `bench.md` recording what was kept, seeded, and ended. The driver strips HTML comments
before sending the prompt, so the trial never reads it. A bench whose node resumes a session
begun upstream cannot be seeded faithfully; say so in the hypothesis rather than pretend.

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
