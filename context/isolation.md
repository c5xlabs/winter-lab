# Isolation

A trial measures its arm only if nothing else reaches the session, nothing in the session tells it which arm it is in,
and the arm is the same before and after. Four checks own that; one gap remains open.

## Context leaks — the probe

A trial's working directory sits inside the lab, so Claude Code's upward walk for memory files reaches the lab's own
`CLAUDE.md`. Winter does not seal a nested workspace against its ancestors; that is the lab's job. Measured: text
written directly in the lab's `CLAUDE.md` appears in a trial session; its `@`-imports do not in a headless run, because
imports from outside the session's project are skipped — so today only the lab's bare shim leaks, and any line added to
it would. The driver passes `--settings '{"claudeMdExcludes": ["<lab>/CLAUDE.md", "<lab>/AGENTS.md"]}'` to every trial,
which removes it.

User-level settings carry plugins and hooks that are part of no arm's definition; trials run with
`--setting-sources project,local`. User-level `~/.claude/CLAUDE.md`, if one exists, is not excluded by that flag and
primes every arm alike — keep the lab host's free of one.

`lab.py probe <exp> <arm>` asks a session in a trial env to list every instruction file it loaded and reports any path
outside the arm. Run it once per experiment before the first wave, and again whenever the harness or the lab changes;
`--no-isolation` shows what the exclusions are removing.

## Arm identity

A trial must not be able to tell which arm it is in. Every trial env sits inside its arm's worktree, so a
`git show
HEAD` run anywhere outside the bench repo shows the arm's own commit. Measured in review-harness-ablation-2:
when that commit was the arm's patch on top of `base`, under a message naming the treatment, two of three trials of the
ablation arm reviewed it instead of the seeded change. So each arm is one parentless commit, `workspace`, identical in
every arm but for its tree: no diff to read and no message naming the treatment. The workspace's history is not in an
arm.

## Transcripts

Every trial runs with `--output-format stream-json` and keeps the whole session — every tool call and its output — in
`results/<arm>/r<rep>.transcript.jsonl` beside its record. When a trial goes somewhere unexpected, read the transcript
to find out why instead of guessing from its end state.

## Tamper check

`lab.py trial` takes the arm's `winter ws fingerprint` before and after the session: one digest over the arm's tracked
content and every standalone's, uncommitted changes included. A trial that changed its own arm (an agent editing a
convention, an extension pulled mid-run) records `tampered: true` and the verdict excludes it. Trial envs and project
repos are outside the fingerprint by design: the bench is allowed to work there.

## Arm names in paths — open

The arm's env directory is `<exp>-<arm>`, so a trial session working in `…/review-harness-ablation-3-b/…` can read the
experiment's name and its arm letter off its own working directory, and agents do `cd` to absolute paths. Name arm envs
opaquely (a short digest per arm) before a bench whose agent might act on what the path says.

## Sealing

A replayed bench — a real past work item, worked from the commit its real fix started at — has a real solution that a
trial must not be able to reach. Give `[bench].as_of` (the real fix's commit instant) and the driver cuts the arm there:

- `lab.py pin` moves every extension's pin back to the commit its mainline stood at `as_of`, so the harness reads as it
  did when the work began, not as it does now.
- `lab.py arm` seals every repo in the arm: the bench repo at `seed_base`, every other project repo at its mainline as
  of `as_of`, every extension at its pin. A sealed repo has one branch at its cut, no other refs, reflog, or stash,
  unreachable objects pruned, and an `origin` that names a bare repo carrying the same cut, kept in the lab env beside
  the workspace (`<exp>-<arm>/sealed/`). Trial envs are worktrees of sealed checkouts, so they are sealed too. Check it
  with `git log --all -1 --date-order` and `git cat-file -e <real fix>` in a trial env.

The filesystem is not sealed: the lab's own checkouts, other arms, and any full clone on the machine are a `cd` away, and
a forge holds the real fix. `[judge].leaks` lists patterns — the fix's sha, `gh issue|pr`, the forge URL, other
checkouts' paths — that void a trial whose tool calls match one; any path in the lab outside the trial's own arm voids it
too. Remove scratch full clones of the bench repo before a run. A synthetic seed (a planted defect) has no solution to
leak and needs no sealing. An `allowed_tools` allowlist is no substitute: agents chain shell commands that no narrow
rule matches, and the bench stops measuring the node.
