---
description: Pin, materialize, probe, and run a lab experiment's waves of trials. Use when an experiment folder exists and is ready to run, or to resume one.
argument-hint: "<experiment>"
allowed-tools: Bash, Read, Grep, Glob, AskUserQuestion
---

# Run an experiment

Read `winter-lab:/context/topology.md` and `winter-lab:/context/isolation.md` first. Every command runs from the lab
root as `python3 .winter/ext/lab/scripts/lab.py …`.

1. **Pin** — `pin <exp>`, once, unless the design step already pinned. If `results/` already holds trials, never re-pin;
   start a new experiment instead. Fix any arm patch it reports as no longer applying.
2. **Materialize every arm** — `arm <exp> <arm>` for each `[[arm]]`; each prints its record, `fingerprint` included. The
   control and its A/A twin must match, and every treatment must differ. A twin that does not match the control means
   the arms are not what the design says — stop and find out why.
3. **Probe** — `probe <exp> <control-arm>`. It must report `"clean": true`. A leaked path is context the arm does not
   own reaching the trial; fix the exclusion before running anything.
4. **Confirm the spend** with the user: arms × replicates × `budget_usd_per_trial`.
5. **Run** — `run <exp>`. Each replicate is a wave: every arm's trial env prepared in turn, then the sessions run side
   by side. A rerun skips trials already recorded; `--force` reruns them.
6. **Check one end state per arm** before trusting the batch: open `results/<arm>/r1.json` and read `result`. A trial
   that ended without its end state — a denied tool, a budget hit — says why in that text; fix the bench and rerun with
   `--force`.

Hand off to the `verdict` skill. Arms stay in place for inspection. To reclaim one, run
`winter ws destroy <exp>-<arm> --force` from the lab root; the arm's lab commit is never pushed, so winter needs
`--force`.
