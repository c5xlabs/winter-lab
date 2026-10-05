---
description: Judge a lab experiment's trials and say what the results do and do not support. Use after an experiment's waves have run.
argument-hint: "<experiment>"
allowed-tools: Bash, Read, Grep, Glob
---

# Judge an experiment

Read `winter-lab:/context/verdict.md` first.

1. Run `python3 .winter/ext/lab/scripts/lab.py verdict <exp>` from the lab root; it writes `results/verdict.md`.
2. Account for every trial that is not valid — tampered, errored, or without an end state — by reading its `result`.
   Invalid trials are a finding about the bench or the lab, never about the arm.
3. Read at least one end state per arm, and every trial the judge scored differently from its arm's majority, to
   confirm the judge's call.
4. Compare the control with its A/A twin first. Then compare each treatment with the control, against that drift.
5. Report: the hypothesis, the table, what it supports, what it cannot support at this scale, and the replicates a
   decisive answer would need. Never call a winner the twin's drift could explain.
