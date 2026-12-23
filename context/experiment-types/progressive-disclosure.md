# Progressive-disclosure checks

A **progressive-disclosure check** (`kind = "progressive-disclosure-check"`) asks: given a repo, does an agent find the
doc that holds an answer, and answer correctly? It asks a **bank** of questions, one per trial, each answerable only
from its **target** doc. One arm gives a scorecard on its own; two arms — a repo before and after a context change —
give two scorecards to compare. It measures whether context reaches agents through the links a repo gives them, whatever
tool they read with.

## Configuration

These settings join [the shared ones](../experiments.md#experimenttoml):

```toml
kind = "progressive-disclosure-check"
factors = ["treatment", "model", "effort"]

bank = "<name>"                     # question-banks/<name>/bank.yaml
# questions = ["<id>", "…"]         # ask only these, as a pilot does
parallel = 8                        # sessions at once

[[agent]]                           # one or more; every arm asks every question of each
name = "sonnet-medium"
model = "claude-sonnet-5-5"
effort = "medium"
replicates = 3                      # tries per question, in each arm

[comparison]                        # set before the first trial, never after (Verdict, below)
control = "before"
treatment = "after"
margin = 0.05

[grader]
model = "claude-sonnet-5-5"         # default Haiku
votes = 3

[bench]
repo = "app"
seed_base = "<full sha>"
cwd = "{{trial_dir}}/app"           # a developer's session starts inside the repo
# squash = true                     # default: one commit of history (below)

[[arm]]
name = "before"
treatment = "before"
repos = { app = "before" }          # one [[repo]] variant per version of the repo

[[arm]]
name = "no-root"
treatment = "no-root"
repos = { app = "before" }
remove = ["CLAUDE.md"]              # deleted from the arm's checkout

[[arm]]
name = "dark"
treatment = "dark"
repos = { app = "before" }
dark = true                         # every question's target deleted

[report]                            # the question the report follows through every arm (Report, below)
example = "<id>"
example_agent = "sonnet-medium"
```

### The bank

A bank is YAML, at `question-banks/<name>/bank.yaml` in the lab, shared by every experiment that asks it; an experiment
names it with `bank = "<name>"` and may narrow it with `questions = ["<id>", …]`, as a pilot does.

```yaml
indexes: # docs whose job is routing; a path learned from one counts as followed from an index
  - 'docs/[a-z]+/index\.md$'
questions:
  - id: backmerge-merge-method # lowercase-hyphenated, unique
    target: CONTRIBUTING.md # or a list: every path the doc has across the arms
    prompt: I need to bring a hotfix from main back into dev. dev only allows squash merges — how is that PR merged?
    evidence: # verbatim phrases from the target, alternatives; one on a single line of it
      - someone who can bypass that
    answer: Someone who can bypass dev's squash-only rule merges it with a merge commit.
    accept: [Someone with bypass rights merges it as a merge commit.] # the grader must pass these
    reject: [Squash merge it like any other PR.] # and fail these
    markers: [] # optional regexes; all matching passes without the LLM grader
```

- **Target.** A doc that moves between arms lists each of its paths. The trial's target is the one listed path whose
  text carries an evidence phrase, so a pointer left behind at the old path is not mistaken for it.
- **Evidence.** The passage that holds the answer, quoted short enough to sit on one line, because a grep shows one
  line. A trial has **seen** the answer when any tool's output carries an evidence phrase.
- **Side effects.** A bank holds no question an agent might answer by acting: deploying, posting a comment, moving a
  ticket, running a project script. Reword it to ask for information, or leave it out (`lab:read-only-questions`).
- **Answer, accept, reject.** The grader's reference, and examples it is checked against before any trial runs.

### The dark baseline

An arm with `dark = true` gets every question's target deleted from its checkout, with the same replicates as the other
arms. It shows what a question costs, and whether it can be answered at all, from the code and the other docs alone:

- **Derivable** — usually correct in the dark. The doc is a shortcut, and its value is the turns, tokens and dollars it
  saves, so compare cost per correct answer against the dark arm.
- **Doc-only** — usually wrong or unanswered in the dark: a policy, a decision, a reason the code does not carry. The
  doc's value is the answer itself, so compare `found`.

A derivable question is not a broken one. A `worked-out` answer in a real arm came from somewhere else; read its
transcript for where. Report cost beside correctness for every arm.

An arm may also go without named files: `remove = ["CLAUDE.md"]` deletes the root and leaves every doc in place, which
shows what the entry point is worth apart from the docs. A question whose target is a removed file cannot be `found` in
that arm, and its misses are part of the arm's effect.

### One commit of history

Every arm's bench repo is cut to a single parentless commit (`[bench].squash`, on by default for this kind), so no trial
can read an earlier version of a doc, the arm's own change, or a deleted target through git. The worktree's real link is
kept in the lab's state and restored before the env is reused or torn down.

## Design

1. **Write the bank**: [write-a-question-bank.md](../workflows/write-a-question-bank.md). It takes the place of a prompt
   and a seed.
2. **Write the arms**: one per version of the repo, each a `[[repo]]` variant, and a `dark = true` arm for calibration.
3. **List the agents** to ask, each with its replicates.
4. **Declare the comparison**, when one arm is meant to replace another, and choose its `margin` before any trial.

### Static checks

`lab.py questions <exp>` reads every arm's commit with git, before any trial, and reports a target that does not
resolve, evidence that is not on one line of it or that appears in any other file, a prompt that names its target or
quotes its evidence, and a prompt that claims work already done ("I changed…"), which sends the trial to look for that
work or redo it. `--grader` also grades every `accept` and `reject` example. Free, except `--grader`.

## Rules

### Ask only what the target answers (`lab:target-only`)

**Rule.** Write each question about one fact its target states and no other doc does, and quote the passage as evidence
on one line. `lab.py questions <exp>` must report nothing for it on every arm. A fact the code also shows is allowed:
the dark arm measures what deriving it costs.

**Why.** A second doc that states the fact makes reading that doc look like a miss. Code that shows it does not: working
the answer out is a real alternative to reading the doc, and its cost is what the doc saves.

**Detect.** Any finding from `lab.py questions`; a `worked-out` trial whose transcript shows another doc stating the
answer.

### Never name the target (`lab:no-target-anchor`)

**Rule.** A prompt never names its target doc, its path, or its file name's words, and never quotes its evidence. Ask in
the words a teammate doing the work would use.

**Why.** A prompt that names the file measures whether the agent can open a named file. The variable is whether the
repo's links get it there.

**Detect.** `lab.py questions` reports it; also read each prompt for a paraphrase of the file name.

### Ask, never report work (`lab:hypothetical-prompt`)

**Rule.** Ask each question as a hypothetical or about the repo's practice. A prompt never claims the asker already
changed, ran, opened, or created something.

**Why.** A trial told about a change looks for it in the checkout, or reruns the command, and hits a denial. It spends
turns on that, and its answer turns on what it could not run instead of on the doc.

**Detect.** `lab.py questions` reports it; a trial with `permission_denials`.

### Test the grader before the trials (`lab:graded-examples`)

**Rule.** Give every question at least one `accept` and one `reject` example, and run `lab.py questions <exp> --grader`
before the first trial; fix the answer or the examples until the grader agrees with each. After a pilot, have a stronger
model grade a sample of its real answers from every arm, the failed ones above all, and change the grader when the two
disagree more than rarely.

**Why.** The grader decides half of every outcome. A reference answer the grader misreads turns every trial of that
question into noise, and nobody notices until the verdict. Examples are short and clean; real answers hedge, cite, and
add advice, and a grader that marks those down does it more in the arm whose answers do it more. Measured once: Haiku
failed ten correct answers in one arm and five in the other, which made two equal arms look 4.5 points apart.

**Detect.** A question with no `accept` or no `reject`; no recorded `--grader` run before the first trial.

### Only read (`lab:read-only-questions`)

**Rule.** Run question trials under the driver's read-only denials, and never loosen them. Keep out of the bank any
question an agent might answer by acting — a deploy, a comment, a ticket change, a project script — and never word a
prompt as a request to do something.

**Why.** One trial env serves every question of an arm and replicate. A trial that writes changes what the next question
sees, and a trial that acts — files a ticket, deploys, installs — acts on real systems for nothing the check measures.

**Detect.** `disallowed_tools` or `allowed_tools` that re-allow an edit or a denied command; a prompt that asks for an
action, or names one an agent would try ("is that still the command to deploy…"); a record with `repo_dirty` or
`tampered`; a `dark` trial scored `found`, which read the deleted doc somewhere else on the machine. Search every
transcript for files opened outside the trial env, and redo those trials whatever they scored.

## Run

Trials only read: the driver denies Edit, Write, web tools, and the forge, deploy, and package commands
(`READ_ONLY_DENY` in `scripts/modules/disclosure/settings.py`). So one trial env per arm and replicate serves every
question, prepared once, and up to `parallel` sessions run at once. A question is sent as written, with nothing
appended. Results sit at `results/<factor values…>/<question>/<n>.*`, and `verdict` writes the scorecard to
`results/verdict.md`: per arm, then per question.

Trials of one replicate run in an order shuffled over arms and agents. `run` resumes: it asks only what has no answer
yet, and asks again when a session errored or timed out, never because of a score. `run <exp> --dry-run` counts what is
left; `--questions <ids>` and `--replicates <n>` run part of the design first, as a look at cost and behavior whose
trials count.

The bank is YAML, so run the driver as `uv run --with pyyaml python3 .winter/ext/winter-lab/scripts/lab.py …`. This type
adds `questions <exp> [--grader]`, which checks the bank against the arms, and `verdict <exp> --regrade`, which grades
the stored answers again.

Run `questions <exp> --grader` before the first wave. Run the dark arm first, and rewrite what its answers show another
doc states before the other arms' trials count.

## Verdict

`verdict` writes a scorecard. Read `found` on the doc-only questions first, then cost per correct answer on the
derivable ones, then every `saw-but-wrong` trial's reply and evidence. Compare arms per question, against the spread of
that question's own replicates: that spread is this type's measure of noise. After changing the grader, run
`verdict <exp> --regrade`.

### Two axes, never merged

Every trial is judged on two independent axes:

- **Answer** — the grader's verdict: `correct`, `partial`, `wrong`, or `none`. Markers pass an obvious answer without a
  model; anything else goes to the LLM grader (`[grader].model`, default Haiku), which compares the reply with
  `answer`'s central claim — the direct answer and what it rests on — not its incidental specifics. It votes
  `[grader].votes` times (default 3) and takes the majority; the record keeps every vote, so a split shows.
  `lab.py verdict <exp> --regrade` grades every stored reply again, so the grader can change after the trials run.
- **Exposure** — whether an evidence phrase reached the trial through a tool, read off the transcript's tool results.

Their combination is the trial's **outcome**:

| Outcome         | Answer correct | Evidence seen | Reads as                                                      |
| --------------- | -------------- | ------------- | ------------------------------------------------------------- |
| `found`         | yes            | yes           | found the doc and used it: the success                        |
| `worked-out`    | yes            | no            | right from the code or other docs: a legitimate answer        |
| `saw-but-wrong` | no             | yes           | reached the passage and still answered wrong: suspect the doc |
| `missed`        | no             | no            | never got there                                               |

The headline is correct answers, `found` and `worked-out` together, and it is what a declared comparison decides on. A
correct answer alone does not show that the context reached the agent; `found` does, so report it beside the headline.

### How it got there

Each record's `pdc` block says how the evidence reached the trial and where the target's path came from, recomputed from
the transcript on every verdict:

- **`method`** — the call whose output first carried the evidence: `read-tool` (the Read tool), `bash-file` (a Bash
  `cat`, `head`, `sed`, … on the file), `bash-grep` (a Bash `grep` or `rg` whose matching line was the evidence),
  `search-tool` (the Grep or Glob tool), `bash-other`, `other-tool`, `root-context` (the answer was in the session's own
  root `CLAUDE.md`, in context from the first turn), or `nested-context` (the target is a package's `CLAUDE.md`, which
  the harness loads once the session works in that package and the transcript never shows; inferred from the first call
  that reaches into the package). `partial` marks a read of part of the file.
- **`discovery`** — where the target's path came from before the trial first opened it or saw its evidence: `root` (the
  root `CLAUDE.md` names it, and no tool result did first), `doc` (an earlier read's output named it; `index` when that
  doc matches the bank's `indexes`), `search` (a search or listing named it), `auto` (the harness loaded it, as
  `nested-context`), or `unknown`.
- **`docs_opened`** — the markdown files opened before the evidence arrived, in order: the route.

The scorecard counts every correct answer by how it was reached: **read** (Read or a Bash file read), **grep** (a search
printed the passage), **in context** (a `CLAUDE.md` the harness loaded), **other tool**, or **elsewhere** (correct with
no sight of the passage).

### The declared comparison

`[comparison]` asks whether the treatment is worse. It is **not worse** when the 95% interval of its difference from the
control in correct answers stays above minus `margin`, **worse** when the whole interval is below it, and otherwise
**unresolved**, which is not evidence of either.

`margin` is the largest drop in correct answers you would accept, as a fraction: `0.05` is 5 points. "Not worse" means
any drop is smaller than that, not that there is none: an interval of -4 to -2 points is not worse at this margin.
`lab.py verdict` makes the call from it; it changes nothing about how trials run or are graded. Choose it for what would
matter, and the replicates to reach it: a pilot's spread says how many. An arm's pooled rate weighs each agent by its
replicates, so read the per-agent rows before saying anything about one model.

## Report

Two more sections:

- **One question, start to finish**, after the findings — one question followed through every arm, each arm's first try.
  `[report]` in `experiment.toml` names the question, `example`, and whose tries to show, `example_agent`. Choose one
  whose arms differ, before reading how it reads.
- **Appendix: the questions**, before the source — each question as asked, the answer it is graded against, the doc, its
  score per arm. The wording comes from the prompts the trials were sent, the answers and docs from the bank.

`report.py` links every question id set as `<code>id</code>`, in figures and in prose, to that appendix, in the PDF too.
Name a question in a finding that way.

Before writing, read the reply and the grader's reasons of every trial where arms differ, every `saw-but-wrong` trial,
and any correct answer in a no-docs arm.

### Figures

The main figures, each under its finding:

- **Did agents find the answer?** — the four outcomes per arm, and per agent.
- **Is the change worse?** — the declared comparison: difference, interval, and call. No call until every question has
  trials in both arms.
- **How right answers were reached** — read, grep, in context, other tool, elsewhere, the routes to a found answer in
  shades of green.
- **What each version costs** — the root file every session loads, beside the turns and cost of answering one question.
  A change that shrinks one can raise the other, so they are shown together.

In the appendix: the questions that need the doc alone; each agent on its own, and how it reached its right answers; how
the agent found the doc, and how it saw the passage; what the docs save; the questions behind a difference in rates;
cost, turns, and time; every question, with one box per try, in color alone so that all the tries fit on one line.

### Words

The records and the scorecard use short labels. The report never does. Each answer gets one name and one color, from
best to worst, by whether it was right and whether the agent saw the doc.

| Label in the records | In the report                                                       |
| -------------------- | ------------------------------------------------------------------- |
| `found`              | **Found it** (green): right, and it saw the doc                     |
| `worked-out`         | **Worked it out** (yellow): right, without seeing the doc           |
| `saw-but-wrong`      | **Saw it, still wrong** (orange)                                    |
| `missed`             | **Missed it** (red): wrong, and never saw the doc                   |
| `doc-only`           | needs the doc: agents mostly got it wrong with the docs deleted     |
| `derivable`          | answerable without the doc: agents mostly got it right without them |
| `dark`               | no docs                                                             |
| exposed, evidence    | saw the doc's passage                                               |
| replicate            | try                                                                 |

A partly right answer counts as wrong; say so once.

### Limits

- A difference outside the declared comparison is real only when it clears each question's own spread across replicates.
- A report on an unfinished run makes no call. It compares each arm with the control on only the tries both have, and
  its table of questions leaves an empty box for each try that has not run. Say in the strength and the answer how much
  has run.
- State under "What the data can't show" any split grader votes, and a no-docs arm that reached a doc.
- The scorecard truncates percentages where the report rounds them, so the two can differ by a point.
