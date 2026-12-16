# A/B comparisons

An A/B comparison (`kind = "compare"`, the default) asks which arm does better at one step of real work.

- **Bench** — the node-step under study, transformed out of its graph: its prompt kept, its upstream inputs replaced by
  a **seed**, its exits replaced by an **end state** the trial prints and stops at. A trial is one traversal of it.
- **A/A twin** — a second arm with no patch. It and the control are the same definition, so what separates them is
  noise.

## Configuration

These settings join [the shared ones](../experiments.md#experimenttoml):

```toml
[bench]
prompt = "bench.md"                 # the transformed node prompt; {{trial_dir}}, {{trial_env}}, {{seed_base}} substituted
seed = "seed.patch"                 # applied on seed_base and committed as the change the bench works on
seed_message = "…"                  # the seeded commit's message — the work item's stated intent
# scenario = "<name>"               # take the bench's inputs from scenarios/<name>/ (below)

[judge]
kind = "markers"                    # every regex must match the end state or result text
markers = ["…"]
# kind = "tests"                    # a fix bench: hidden tests, a run command, targets (Verdict, below)
# [judge.reached]                   # label = regex over every tool call's input, subagents included, a `cd` joined
# process = "methodology/.*/process\\.md"   # to the file read after it; the verdict counts valid trials per label
# [judge.fan_out]                   # the lead itself spawned at least `min` subagents, or one of `leads`
# min = 2                           # (named agents that lead a method); the verdict counts valid trials that did
# leads = ["faceted-reviewer"]

[[arm]]
name = "a2"
note = "A/A twin of the control"
treatment = "baseline-twin"
```

### Scenarios

A scenario is a replayable piece of real work several experiments share: `scenarios/<name>/` in the lab, holding
`scenario.toml` (the `[bench]` keys `repo`, `seed_base`, `seed`, `seed_message`, `as_of`, `setup`, `work_item`, and any
`leaks` patterns), its patch, and `work-item.md`. `[bench].scenario = "<name>"` loads it, and the bench prompt's
`{{work_item}}` becomes the work item.

## Design

1. **Pick the bench.** Name the graph and the node-step under study. Read its real prompt and judgement prompt, and
   decide what the trial must be given (the seed) and where it must stop (the end state). If the node resumes a session
   begun upstream, say in the hypothesis that the bench starts it fresh.
2. **Write the seed.** Choose `seed_base` as a full SHA on the bench repo's main branch. Write `seed.patch` against it:
   the change the node works on. For a gate, plant one defect its own contract or tests rule out, inside an otherwise
   plausible change, and write `[judge].markers` that match a finding naming it — then test the markers against a
   finding you would accept and one you would not.
3. **Write `bench.md`** from the real envelope by the keep / seed / end transformation (`lab:faithful-envelope`), with
   the transformation recorded in a leading comment. Fill each replaced role in the envelope's own voice; never explain
   a deviation to the trial (`lab:fill-the-role`) or hint at the behavior under study (`lab:no-anchoring`). Leave the
   permission posture at the fleet's own unless the variable is the posture: agents chain commands
   (`cd <root> && git … | head`) that no narrow allowlist matches, and a denied bench measures nothing.
4. **Add an A/A twin** beside the control. The twin costs a third more and is the only measure of how far two identical
   runs drift.

### Turning a graph node into a bench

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

### Seeded defects

A bench that reviews a change can measure what a gate misses: plant one defect in `seed.patch` that the code's own
contract or tests rule out, and write `[judge].markers` that match a finding naming it. Make the defect plausible —
inside an otherwise sensible change, under a commit message that argues for the change — or the bench measures attention
to the obvious.

### Replaying real work

The strongest bench is a real chunk replayed: its work item (the forge issue the hub ingested) verbatim as the prompt,
`seed_base` the parent of its real fix, `as_of` the fix's commit instant, and a `tests` judge built from the fix's own
tests. Strip the runner plumbing (artifact reads, pushes, declarations) and end on a local commit plus a JSON summary.
Pick a fix whose tests drive behavior through public seams, and check the workspace commit (`base`) for anything that
describes the fix. replay-715 is the worked example.

## Rules

### Rebuild the real envelope (`lab:faithful-envelope`)

**Rule.** Build the bench prompt from everything a real session of the node receives, in order: the harness preamble,
the workspace prompt, the facts table, then the node's prompt and judgement prompt. Keep each as close to the real text
as the bench allows.

**Why.** The bench is a controlled approximation, not a byte-for-byte replay: it exists to learn something that carries
back to the real node. It carries back only if the agent's situation matches the real one in everything but the
variable.

**Detect.** A hand-written preamble where a real one exists. A missing envelope layer. The node prompt paraphrased
rather than kept. The leading comment does not say which source each layer came from and at what commit.

### Fill each role, never explain it (`lab:fill-the-role`)

**Rule.** Replace an instruction that cannot run in the lab with one that fills the same role, stated the way the real
envelope would state it. For example, input the node would read becomes input given, and a publish step becomes the end
state the trial prints. Never tell the trial why anything differs.

**Why.** An explanation such as "this is an offline replay" tells the agent it is not doing real work. Agents act on
that, and it becomes a reason to skip steps. A filled role reads as ordinary work.

**Detect.** `replay`, `offline`, `bench`, `experiment`, `trial`, `simulated`, `unavailable`, `not real`, or `lab` in the
prompt after comments and `{{…}}` placeholders are stripped. A sentence that explains a deviation instead of
instructing.

**Do / Don't.** "The change under review is the commit at the tip of `{{trial_dir}}/blizzard`." / "This is an offline
replay: the runner verbs are unavailable, so the change is given here."

### Never anchor the trial (`lab:no-anchoring`)

**Rule.** Give the trial nothing the real session would not have that hints at the behavior under study, the expected
answer, or the treatment. That covers the prompt, paths, file names, and the arm's own content.

**Why.** The experiment measures what the agent does on its own. A hint measures whether it follows the hint.

**Exception.** A treatment's own text and content, when they are the variable the hypothesis names, paths and names that
carry the treatment's own vocabulary included. The bench's leading comment states exactly what the treatment changes, in
the prompt and in the workspace, and nothing outside that may differ between arms.

**Detect.** Prompt words that name the measured behavior ("fan out", "use the method", "you are the lead") when the real
prompt does not. Treatment or hypothesis names in any path the trial can see. A commit identity or message naming the
lab, the experiment, or the treatment in any repository the trial can read: the seeded change, the arm, an extension.
The driver names arm envs and lab-local repos opaquely and commits as a neutral identity. A trial can still reach the
lab's own design from its arm, so the leak scan voids any tool call that touches the lab's experiments, scenarios, or
local state, by absolute or relative path, or that names the experiment. The lab's directory name stays visible and is
the remaining exposure.

### Run as the fleet runs (`lab:fleet-posture`)

**Rule.** Run trials with the fleet worker's own posture unless that posture is the variable:

- start where the real session starts, naming the trial env by absolute path: the arm workspace's root for a fleet
  worker, `[bench].cwd` for a session that really starts inside the trial env;
- show no budget;
- use the fleet's permission mode;
- persist sessions;
- record thinking: Claude Code with `showThinkingSummaries`, OpenCode's reasoning from its store.

**Exception.** Tool denials that keep a replayed trial from the real fix: web tools, and forge access through
`[judge].leaks`.

**Why.** Each posture change has shifted behavior when measured. A budget line stops Claude delegating. A start inside
the feature env skips the routing a worker reads from the root. Without thinking in the transcript, a reviewer can see
what a trial did but not why.

**Detect.** `budget_usd_per_trial` set; `permission_mode` or `setting_sources` changed without being the variable; a
Claude record whose transcript `init.cwd` is not the bench's start (`[bench].cwd`, else the arm root); a record with no
`atis_latch` field.

## Run

- The control and its A/A twin must have the same fingerprint once materialized, and every treatment a different one. A
  twin that does not match the control means the arms are not what the design says — stop and find out why.
- A trial that ended without its end state, for example on a denied tool, says why in its `result`. Fix the bench and
  rerun with `--force`.

## Verdict

The verdict's table also counts, per arm, how many trials were off target, how many on-target trials the judge scored as
a catch, and mean findings, cost, turns, and seconds.

- **The A/A twin is the ruler.** The control and its twin are the same definition; any difference between them is noise.
  A difference between control and treatment smaller than the twin's is not a difference. Compare the control with its
  twin first, then each treatment with the control, against that drift. Never call a winner the twin's drift could
  explain.
- **Read the end states, not only the score.** A marker judge counts words; open a few `result` texts per arm and
  confirm a catch is a catch.
- **Read where the judge and the majority part.** Read every trial the judge scored differently from its arm's majority.

### Off-target trials

A valid trial whose every finding is anchored outside the files `seed.patch` changes reviewed something other than the
seeded change. It is counted apart, and its miss is not scored as a miss of the defect. Read its transcript: an arm that
loses its way more often may be the treatment's real effect, or the bench may be leaving the trial something else to
review.

### A `tests` judge

A fix bench is judged by tests the trial never sees. `[judge].hidden` is a tree laid over the bench repo after the
session — for a replay, the real fix's own test files as it left them — and `[judge].run` runs them, with `{junit}` for
pytest's `--junitxml`. `targets` are the tests that fail at `seed_base` and pass at the real fix; everything else the
run collects is a guard. A trial **fixed** the work item when every target passes and no guard fails. Validate the judge
before any trial: at `seed_base` it must fail exactly the targets, and at the real fix it must report fixed. Pick hidden
tests that drive behavior through public seams; a test pinned to the real fix's own names (a migration id, a read
census) fails a correct alternative fix. The trial's change is kept as `<n>.patch` beside its record.

### When the judge is not enough

A `markers` judge works for seeded defects with a known answer. For open-ended output, add an evaluation pass: a judge
session from a model family neither arm used, shown two end states blind and in both orders. That pass is not built into
the driver yet; record its verdict beside `verdict.md` when one is run.

## Report

The figures are:

- **Outcome per arm** — the judged rate, control and twin included.
- **Difference against drift** — each treatment's difference from the control beside the A/A twin's, for the outcome,
  cost, turns, and time. This figure decides what the report may claim: a difference is real only when it clears the
  twin's drift.
- **Cost, turns, and time** — mean, range, and every trial.
- **Every trial** — validity, what it reached, what it cost. It goes in the appendix.

Before writing, read at least one end state per arm. When the judge is a rough proxy, add the table of what reading the
trials showed, and lead with it. When there is no A/A twin, say so under "What the data can't show".
