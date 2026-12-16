# Experiment rules

The rules every experiment in the lab is held to, each with a stable `lab:<slug>` id.
[The review workflow](./workflows/review-an-experiment.md) checks an experiment against them and cites the id it finds
broken. [experiments.md](./experiments.md) owns how to build the pieces; this file owns what a finished experiment must
satisfy. An experiment also satisfies the **Rules** section of [its type's doc](./experiment-types/index.md).

## Layout

### Name the experiment for its question (`lab:hypothesis-name`)

**Rule.** Name the experiment folder, in kebab-case, for the question its hypothesis asks, never for a treatment, a
letter, or an iteration.

**Why.** The name is what a reader scans in the notebook. A question-shaped name says what the results answer. A
treatment name stops being true the moment a second treatment is added.

**Detect.** A name that is a single treatment (`ice-core`), carries an iteration suffix (`-v2`, `-final`), or a letter
scheme (`c1`, `LP`).

**Do / Don't.** `alias-triggers-lookup` / `facet-trigger-m`.

### Declare the factors, and lay results out by them (`lab:declared-factors`)

**Rule.** List the experiment's factors in `experiment.toml` (`factors = ["treatment", "model", "effort"]`), set a value
for every factor on every arm, and let the driver lay each trial out at `results/<value>/<value>/…/<n>.*`, with `n`
counting replicates from 1 within that cell. A type may add a level below the factors.

**Why.** No single layout fits every experiment: one varies the workspace, another the model, another the scenario. A
declared factor list makes every experiment's tree self-describing. Counting replicates within a cell keeps a cell's
trials together and its numbering meaningful.

**Detect.** No `factors` key; an arm missing a factor's value; two arms in the same cell; a global trial counter; a
results directory named for something other than a factor value. `lab.py trial` and `run` refuse the first three.

**Do / Don't.** `results/ice-core/claude-opus-5-5/medium/2.json` / `results/LP-medium-claude-opus-5-5/c1/r233.json`.

### Explain the experiment in its README (`lab:experiment-readme`)

**Rule.** Give every experiment a `README.md` stating the hypothesis, each factor and what each of its values means, the
folder layout, what a trial is given and where it stops, how to re-run it, and, once judged, the result.

**Why.** The folder is the only record that outlives the session that built it. A reader must be able to reconstruct and
re-run the experiment from the folder alone.

**Detect.** No README, or one missing any of those parts. A factor value whose meaning is only in someone's memory.

### Keep only the experiment's own trials (`lab:only-the-design`)

**Rule.** Persist only trials run under the experiment's final, recorded design. Iterate on a design in a scratch
experiment and delete it. Delete a tainted trial rather than mark it.

**Why.** A results tree that mixes iterations of the design cannot be reconstructed: the arm and prompt each trial ran
under no longer exist. A tainted trial left in place will be counted by someone.

**Detect.** Trials whose prompt (`<n>.prompt.md`) differs from the prompt the design would send now in anything but
placeholders. Trials from an arm state no patch records. `tampered`, `strays`, or `leaks` on a kept record.

### Change an arm only by its patch (`lab:arm-by-patch`)

**Rule.** Express every difference between arms as the arm's patch, its `[[repo]]` variant, its prompt, or its settings,
and re-materialize the arm to change it. Never edit an arm workspace by hand, and never edit an extension inside one.

**Why.** A hand edit is unrecorded, and every trial run on it becomes unreconstructable. Edits made partway through a
run also give the trials before and after the edit different arms under one name.

**Detect.** `git status` dirty in an arm workspace or any of its extensions. An arm whose `fingerprint` differs from its
`results/arm-<arm>.json`. An extension variant pushed to a remote rather than served from the lab. To change an
extension's or a project repository's content, declare it a `[[repo]]` variant
([experiments.md](./experiments.md#lab-local-repositories)).

## Records

### Compare only within a latch state (`lab:split-on-latch`)

**Rule.** Record each Claude trial's `atis_latch`, check it with `lab.py latch` before every wave, and compare arms only
within one latch state.

**Why.** The server assigns the latch, and it shifts from day to day. Measured on the fleet, delegation and method
lookup tracked it almost one for one. A difference between arms whose trials split across latch states measures the
latch.

**Detect.** A verdict pooling trials with different `atis_latch` values; a wave run without a recorded latch probe.

### Account for every subagent's model (`lab:subagent-models`)

**Rule.** Report which model each trial's subagents ran on, from the transcript (Claude) or the session-tree export
(OpenCode), not from the arm's bindings.

**Why.** Bindings reach only named agents. A fork or a generic agent inherits the parent's model and effort, so an arm
bound to a cheap subagent model can still spend at the parent's rate.

**Detect.** A cost or behavior claim about delegation with no per-subagent model attribution.

### Price every model (`lab:price-every-model`)

**Rule.** Give `[prices."provider/model"]` for every OpenCode model a trial can reach, subagent bindings included. List
a model with no published price in `unpriced = { "provider/model" = "why" }` instead. Treat a record with
`unpriced_models` as partial cost, and say so wherever its cost is reported.

**Why.** OpenCode on a subscription reports no cost. An unpriced subagent model makes a trial look cheaper than it was.

**Detect.** A binding or arm model with neither a price table nor an `unpriced` entry. A reported cost that does not
flag its trials' `unpriced_models`.
