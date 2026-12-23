# Write a question bank

Write or revise the questions a [progressive-disclosure check](../experiment-types/progressive-disclosure.md) asks: one
per target doc, with evidence, a reference answer, and grader examples. Read that doc in full first, its **Rules** above
all. Every command runs from the lab root as `uv run --with pyyaml python3 .winter/ext/winter-lab/scripts/lab.py …`.

1. **List the targets.** One question per doc whose reachability is under study. For a doc that moves between arms, list
   every path it has; for a fact a root file states itself in one arm, the target is that root file and the doc that
   holds it in the other.
2. **Pick one fact per target** that only the target states: a rule, a decision, a reason, a procedure step. Grep the
   repo for the concept, paraphrases and code comments included; if anything else states it, pick another
   (`lab:target-only`).
3. **Write the prompt** as the teammate doing the work would ask it: one question, answerable in a few sentences, asking
   for information, as a hypothetical, never for a change or about one already made (`lab:hypothetical-prompt`). No
   target name, path, or file-name words, and no evidence quoted (`lab:no-target-anchor`).
4. **Quote the evidence**: a short verbatim phrase on one line of the target that holds the answer. Give alternatives
   when the arms word the passage differently.
5. **Write the answer, one `accept`, and one or two `reject`s** — a reject is the plausible default a reader without the
   doc would give (`lab:graded-examples`). Add `markers` only when the answer is an exact token.
6. **Check** with `lab.py questions <exp>`, then `--grader`, and fix every finding.
7. **Read the dark baseline** with the first wave: a question answered there is derivable, not broken. Rewrite one only
   when its transcript shows another doc stating the fact.

A bank of more than a dozen targets can be drafted by parallel agents, each given a slice of the targets, these steps,
and a checker that runs the static check on their slice; merge their slices into `bank.yaml` and check it whole.
