---
description: Check a lab experiment against the lab's experiment rules — layout, bench fidelity, anchoring, posture, records — and report every rule it breaks, by id. Use before an experiment's first wave, after a run, or when asked to review or audit an experiment.
argument-hint: "<experiment>"
allowed-tools: Bash, Read, Grep, Glob
---

# Review an experiment

Read `winter-lab:/context/rules.md` in full first. Every finding cites the `lab:<slug>` id it breaks. A problem no rule
covers is reported as a gap in the rules, not as a finding.

Work from the lab root on `experiments/<exp>/`. Read only; fix nothing.

1. **Layout.**
   - Check the folder name against `lab:hypothesis-name`.
   - Check `factors` and every arm's value for each against `lab:declared-factors`. List `results/` and confirm every
     path is `<factor values…>/<n>.*`.
   - Check the README against each part `lab:experiment-readme` lists.
2. **Arms.** For each arm, confirm its difference is a patch or a pinned extension commit (`lab:arm-by-patch`). If the
   arm is materialized, confirm its workspace and every extension in it are clean under `git status`, and that its
   `winter ws fingerprint --json` digest matches `results/arm-<arm>.json`.
3. **Bench.** Read the bench prompt with its leading comment, and the real sources it names.
   - `lab:faithful-envelope`: are all four envelope layers present, in order, and kept close to the real text?
   - `lab:fill-the-role`: strip HTML comments and `{{…}}` placeholders, then grep for
     `replay|offline|bench|experiment|trial|simulated|unavailable|not real|\blab\b`. Read every sentence that explains a
     deviation instead of instructing.
   - `lab:no-anchoring`: does any word name the measured behavior where the real prompt does not? Does any path or file
     name the trial can see name the treatment?
4. **Posture and pricing.** Check `experiment.toml` against `lab:fleet-posture`: no `budget_usd_per_trial`, and no
   posture setting changed unless it is the variable or an exception the rule lists. Check every OpenCode model an arm
   or a `[subagents]` binding names against `lab:price-every-model`.
5. **Records**, if trials have run. For each record:
   - `tampered`, non-empty `strays`, or `leaks` → `lab:only-the-design`.
   - `<n>.prompt.md` differing from the bench in anything but placeholders → `lab:only-the-design`.
   - transcript `init.cwd` not the bench's start (`[bench].cwd`, else the arm root), or no `atis_latch` →
     `lab:fleet-posture`.
   - non-empty `leaks` → void. Non-empty `unpriced_models` is partial cost, which the verdict must flag
     (`lab:price-every-model`).

   Then check that the verdict, if one exists, compares within one latch state (`lab:split-on-latch`) and attributes
   subagent models (`lab:subagent-models`).

Report one line per finding, most severe first: rule id, file or trial, what breaks it, and the fix. Then list the rules
checked and found satisfied. A finding that voids trials says how many. Say "no findings" outright when there are none.
