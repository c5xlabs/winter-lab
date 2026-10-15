---
description: Turn a hypothesis about a workspace, harness, model, or graph node into a lab experiment folder — bench, seed, arms, judge. Use when asked to design or set up an A/B experiment in the lab.
argument-hint: "<hypothesis>"
allowed-tools: Bash, Read, Write, Edit, Grep, Glob, AskUserQuestion
---

# Design an experiment

Read `winter-lab:/context/experiments.md` in full before writing anything.

1. **State the hypothesis as one variable.** If the request varies two things (a model *and* a prompt), split it into
   two experiments or ask which one matters. Name the variable in one sentence that a verdict can support or fail to.
2. **Pick the bench.** Name the graph and the node-step under study. Read its real prompt and judgement prompt, and
   decide what the trial must be given (the seed) and where it must stop (the end state). If the node resumes a session
   begun upstream, say in the hypothesis that the bench starts it fresh.
3. **Write the seed.** Choose `seed_base` as a full SHA on the bench repo's main branch. Write `seed.patch` against it:
   the change the node works on. For a gate, plant one defect its own contract or tests rule out, inside an otherwise
   plausible change, and write `[judge].markers` that match a finding naming it — then test the markers against a
   finding you would accept and one you would not.
4. **Write `bench.md`** by the keep / seed / end transformation, with the transformation recorded in a leading comment.
   Leave the permission posture at the fleet's own unless the variable is the posture: agents chain commands
   (`cd <root> && git … | head`) that no narrow allowlist matches, and a denied bench measures nothing.
5. **Write the arms.** A control, its A/A twin, and each treatment as a patch. Run `lab.py pin <exp>` first and write
   each patch against the pinned workspace (`base` + `pins.patch`): an extension version is a patch to its `ref` line
   and `config.lock` entry. Make each patch the smallest diff that expresses the variable.
6. **Choose the scale.** Two or three replicates prove the machinery; say so to the user, with the per-trial budget and
   the total it implies (arms × replicates × budget), before anyone runs it.

Finish by listing the folder and handing off to the `run` skill.
