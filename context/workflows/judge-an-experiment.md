# Judge an experiment

Judge an experiment's trials and say what the results do and do not support. Read [`../verdict.md`](../verdict.md) and
the **Verdict** section of [the type's doc](../experiment-types/index.md) first.

1. Run `python3 .winter/ext/winter-lab/scripts/lab.py verdict <exp>` from the lab root; it writes `results/verdict.md`.
2. Account for every trial that is not valid — tampered, errored, or without a result — by reading its `result`. Invalid
   trials are a finding about the experiment or the lab, never about the arm.
3. Read at least one trial per arm, and the ones the type's **Verdict** section names, to confirm the judge's call.
4. Compare the arms as that section says, against the noise it measures.
5. Report: the hypothesis, the table, what it supports, what it cannot support at this scale, and the replicates a
   decisive answer would need. Never call a winner the noise could explain.

When someone will act on or share the result, follow [`./write-a-report.md`](./write-a-report.md).
