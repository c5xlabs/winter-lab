# Run an experiment

Pin, materialize, probe, and run an experiment's waves of trials, or resume one. Read
[`../topology.md`](../topology.md), [`../isolation.md`](../isolation.md), and the **Run** section of
[the type's doc](../experiment-types/index.md) first: what that section asks for happens inside the steps below. Every
command runs from the lab root as `python3 .winter/ext/winter-lab/scripts/lab.py …`.

1. **Pin** — `pin <exp>`, once, unless the design step already pinned. If `results/` already holds trials, never re-pin;
   start a new experiment instead. Fix any arm patch it reports as no longer applying.
2. **Materialize every arm** — `arm <exp> <arm>` for each `[[arm]]`; each prints its record, `fingerprint` included.
   Arms defined alike must match, and arms that patch the workspace differently must differ. Otherwise the arms are not
   what the design says — stop and find out why.
3. **Probe** — `probe <exp> <control-arm>`. It must report `"clean": true`. A leaked path is context the arm does not
   own reaching the trial; fix the exclusion before running anything.
4. **Confirm the spend** with the user: the trials left to run × each arm's expected cost per trial
   ([`../models-and-cost.md`](../models-and-cost.md)). Never
   [set a budget](../models-and-cost.md#never-show-a-trial-a-budget) to bound it.
5. **Probe the latch** — `latch --model <id>` for each Claude model under test, and tell the user the state. Run every
   wave of a comparison in one latch state (`lab:split-on-latch`).
6. **Run** — `run <exp>`. Each replicate is a wave: every arm's trial env prepared, then the sessions run side by side.
   A rerun skips trials already recorded; `--force` reruns them.
7. **Check one trial per arm** before trusting the batch: open a record under `results/` and read `result`. A record
   with `strays` or `tampered` is void; delete it and rerun (`lab:only-the-design`).
8. **Judge it** by [`./judge-an-experiment.md`](./judge-an-experiment.md).

Arms stay in place for inspection. To reclaim one, run `winter ws destroy <env> --force` from the lab root, with `<env>`
from `results/arm-<arm>.json`. The arm's lab commit is never pushed, so winter needs `--force`.
