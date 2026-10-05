# Designing an experiment

An experiment is a folder `experiments/<name>/` in the lab. Its name becomes part of every arm's env name, so keep it
short and kebab-case.

## `experiment.toml`

```toml
hypothesis = "One sentence the verdict can support or fail to support."

workspace = "blizzard-workspace"                                   # mirror name; the arm's directory name
workspace_url = "git@github.com:paul-gross/blizzard-workspace.git"
base = "origin/master"                                             # resolved once by `lab.py pin`

harness = "claude"
model = "sonnet"
budget_usd_per_trial = 1.50                                        # the harness stops itself here
replicates = 2                                                     # waves; each wave runs every arm once
# setting_sources = "project,local"                                # default: user settings never reach a trial
# isolate_lab_context = true                                       # default: lab CLAUDE.md/AGENTS.md excluded
# permission_mode = "bypassPermissions"                            # default: the fleet workers' own posture

[bench]
prompt = "bench.md"                 # the transformed node prompt; {{trial_env}} and {{seed_base}} are substituted
repo = "blizzard"                   # the arm's project repo the seed lands in
seed_base = "<full sha>"            # the commit the trial env's repo is reset to before seeding
seed = "seed.patch"                 # applied and committed as the change the bench works on
seed_message = "…"                  # the seeded commit's message — the work item's stated intent
# allowed_tools = ["Read", "Grep"]  # optional allowlist; narrows the bench below the fleet's posture

[judge]
kind = "markers"                    # every regex must match the end state or result text
markers = ["…"]

[[arm]]
name = "a"
note = "control"

[[arm]]
name = "b"
note = "what differs, in a few words"
patch = "arms/b.patch"              # applied to the workspace at the pinned commit, before pins are written
# pins = { "blizzard-context" = "<sha>" }   # override one extension's shared pin for this arm only
```

## Turning a graph node into a bench

Start from the node's real prompt (for blizzard, `src/blizzard/hub/graphs/<graph>/prompts/<node>.md` and its
`.judgement.md`) and transform it in three moves:

1. **Keep** the role, the axes, the rules, and the output shape verbatim — the bench must exercise what the fleet
   really runs.
2. **Seed** every input the node would read from an upstream node or asset. A `blizzard runner artifact get …` read
   becomes a fact stated in the prompt or a file in the trial env; the change a node works on becomes `seed.patch`,
   committed on `seed_base`. Say plainly which inputs do not exist ("there is no plan asset").
3. **End** wherever the node would publish an asset or render a judgement: the bench prints the asset's content and
   the chosen exit as one fenced `json` block and stops. Forbid `blizzard runner` outright — it does not exist here.

Put a comment at the top of `bench.md` recording what was kept, seeded, and ended. A bench whose node resumes a
session begun upstream cannot be seeded faithfully; say so in the hypothesis rather than pretend.

## Arms

- An arm patch is a diff against the workspace at `base`, applied before pins are written. It is how an arm changes a
  workspace file, adds or removes an extension, or rewrites a convention.
- Extension versions are pins, not patches: `lab.py pin` resolves every extension's current commit once into
  `pins.json`, and every arm writes them as `ref = "<sha>"` so winter checks them out exactly and records
  `.winter/config.lock`. An arm's `pins` table overrides one extension for that arm alone — the way to test an older
  or newer harness.
- Always include the control and an A/A twin. The twin costs a third more and is the only measure of how far two
  identical runs drift.

## Seeded defects

A bench that reviews a change can measure what a gate misses: plant one defect in `seed.patch` that the code's own
contract or tests rule out, and write `[judge].markers` that match a finding naming it. Make the defect plausible —
inside an otherwise sensible change, under a commit message that argues for the change — or the bench measures
attention to the obvious.
