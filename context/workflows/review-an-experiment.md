# Review an experiment

Check an experiment against the lab's rules, before its first wave or after a run, and report every rule it breaks. Read
[`../rules.md`](../rules.md) and the **Rules** section of [the type's doc](../experiment-types/index.md) in full first.
Every finding cites the `lab:<slug>` id it breaks. A problem no rule covers is reported as a gap in the rules, not as a
finding.

Work from the lab root on `experiments/<exp>/`. Read only; fix nothing.

1. **Layout.**
   - Check the folder name against `lab:hypothesis-name`.
   - Check `factors` and every arm's value for each against `lab:declared-factors`. List `results/` and confirm every
     path is laid out by them.
   - Check the README against each part `lab:experiment-readme` lists.
2. **Arms.** For each arm, confirm its difference is one `lab:arm-by-patch` allows. If the arm is materialized, confirm
   its workspace and every extension in it are clean under `git status`, and that its `winter ws fingerprint --json`
   digest matches `results/arm-<arm>.json`.
3. **The type's rules.** Take each rule in the type's **Rules** section in turn, and run its **Detect** on the prompts,
   the inputs, `experiment.toml`, and the records.
4. **Pricing.** Check every OpenCode model an arm or a `[subagents]` binding names against `lab:price-every-model`.
5. **Records**, if trials have run. For each record:
   - `tampered`, non-empty `strays`, or `leaks` → void, `lab:only-the-design`.
   - `<n>.prompt.md` differing from what the design would send now in anything but placeholders → `lab:only-the-design`.
   - no `atis_latch` on a Claude record → `lab:split-on-latch`.
   - non-empty `unpriced_models` → partial cost, which the verdict must flag (`lab:price-every-model`).

   Then check that the verdict, if one exists, compares within one latch state (`lab:split-on-latch`) and attributes
   subagent models (`lab:subagent-models`).

Report one line per finding, most severe first: rule id, file or trial, what breaks it, and the fix. Then list the rules
checked and found satisfied. A finding that voids trials says how many. Say "no findings" outright when there are none.
