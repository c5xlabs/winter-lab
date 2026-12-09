---
description: Turn a hypothesis about a workspace, harness, model, or graph node into a lab experiment folder — bench, seed, arms, judge. Use when asked to design or set up an A/B experiment in the lab.
argument-hint: "<hypothesis>"
allowed-tools: Bash, Read, Write, Edit, Grep, Glob, AskUserQuestion
---

# Design an experiment

Read `winter-lab:/context/rules.md` and `winter-lab:/context/experiments.md` in full before writing anything. Iterate on
a design in a scratch experiment and delete it; only the final design's trials are kept (`lab:only-the-design`).

1. **State the hypothesis as one variable.** If the request varies two things (a model *and* a prompt), split it into
   two experiments or ask which one matters. Name the variable in one sentence that a verdict can support or fail to.
   Name the folder for the question (`lab:hypothesis-name`), and declare the factors its results are laid out by
   (`lab:declared-factors`).
2. **Pick the bench.** Name the graph and the node-step under study. Read its real prompt and judgement prompt, and
   decide what the trial must be given (the seed) and where it must stop (the end state). If the node resumes a session
   begun upstream, say in the hypothesis that the bench starts it fresh.
3. **Write the seed.** Choose `seed_base` as a full SHA on the bench repo's main branch. Write `seed.patch` against it:
   the change the node works on. For a gate, plant one defect its own contract or tests rule out, inside an otherwise
   plausible change, and write `[judge].markers` that match a finding naming it — then test the markers against a
   finding you would accept and one you would not.
4. **Write `bench.md`** from the real envelope by the keep / seed / end transformation (`lab:faithful-envelope`), with
   the transformation recorded in a leading comment. Fill each replaced role in the envelope's own voice; never explain
   a deviation to the trial (`lab:fill-the-role`) or hint at the behavior under study (`lab:no-anchoring`). Leave the
   permission posture at the fleet's own unless the variable is the posture: agents chain commands
   (`cd <root> && git … | head`) that no narrow allowlist matches, and a denied bench measures nothing.
5. **Write the arms.** A control, its A/A twin, and each treatment as a patch. Run `lab.py pin <exp>` first and write
   each patch against the pinned workspace (`base` + `pins.patch`): an extension version is a patch to its `ref` line
   and `config.lock` entry. Make each patch the smallest diff that expresses the variable.
6. **Choose the scale.** Two or three replicates prove the machinery. Say so to the user, with the expected cost per
   trial and the total it implies (arms × replicates × cost), before anyone runs it.
7. **Write `README.md`** with every part `lab:experiment-readme` lists, the result left to fill in.

Finish by running the `review` skill on the folder, fixing what it finds, and handing off to the `run` skill.
