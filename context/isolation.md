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

Claude Code also hands every session the account's claude.ai connectors (Jira, Slack, Gmail, Drive), whatever
`--setting-sources` says. A trial acting on its work item will use them: in one trial, an agent following its repo's
convention that a branch names a ticket filed a real Jira issue as the account's owner. Every session the driver starts
runs with `ENABLE_CLAUDEAI_MCP_SERVERS=false`, unless the experiment sets `account_connectors = true` because connectors
are what it studies. The trial can still reach anything its shell can: an authenticated `gh`, a cloud or deploy CLI, a
token in the environment. A bench whose repo carries deploy or forge commands denies them in `disallowed_tools`, or runs
on a host without those credentials.

`lab.py probe <exp> <arm>` asks a session in a trial env, started where a trial starts (`[bench].cwd`, else the arm
root), to list every instruction file it loaded and reports any path outside the arm. Run it once per experiment before
the first wave, and again whenever the harness or the lab changes; `--no-isolation` shows what the exclusions are
removing.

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
`<n>.transcript.jsonl` beside its record, with the prompt it was sent as `<n>.prompt.md`. Sessions persist in the
harness's own store, so usage tooling counts trial spend and the latch can be read back. OpenCode's JSON stream carries
only the top session and no reasoning, so the driver also saves the whole session tree from OpenCode's store as
`<n>.opencode.jsonl`. `lab.py transcript <record>` renders any trial as readable markdown beside it: the prompt, the
thinking, every tool call and result, and the replies, with subagent turns marked. When a trial goes somewhere
unexpected, read the transcript to find out why instead of guessing from its end state.

## Tamper check

`lab.py trial` takes the arm's `winter ws fingerprint` before and after the session: one digest over the arm's tracked
content and every standalone's, uncommitted changes included. A trial that changed its own arm (an agent editing a
convention, an extension pulled mid-run) records `tampered: true` and the verdict excludes it. Trial envs and project
repos are outside the fingerprint by design: the bench is allowed to work there.

The fingerprint covers tracked content only. A trial can also write outside its env, for example a test run pointed at
`--basetemp=../../.winter/…`. Every later trial in the arm then lists those files, and their names can carry another
trial's vocabulary. The driver compares the arm's untracked paths before and after, records any new one in `strays`, and
counts the trial tampered. Two trials running side by side in one arm can be blamed for each other's strays.

## Names in paths

A trial reads its own working directory, and agents `cd` to absolute paths, so an arm env named for its experiment and
arm (`…/review-harness-ablation-3-b/…`) told the trial what was under test. The driver names every arm env `w` plus a
digest of the experiment and arm names. The lab's own directory name stays visible; keep it neutral.

## Sealing

A replayed bench — a real past work item, worked from the commit its real fix started at — has a real solution that a
trial must not be able to reach. Give `[bench].as_of` (the real fix's commit instant) and the driver cuts the arm there:

- `lab.py pin` moves every extension's pin back to the commit its mainline stood at `as_of`, so the harness reads as it
  did when the work began, not as it does now.
- `lab.py arm` seals every repo in the arm: the bench repo at `seed_base`, every other project repo at its mainline as
  of `as_of`, every extension at its pin. A sealed repo has one branch at its cut, no other refs, reflog, or stash,
  unreachable objects pruned, and an `origin` that names a bare repo carrying the same cut, kept in the lab env beside
  the workspace (`<env>/sealed/`). Trial envs are worktrees of sealed checkouts, so they are sealed too. Check it with
  `git log --all -1 --date-order` and `git cat-file -e <real fix>` in a trial env.

The filesystem is not sealed: the lab's own checkouts, other arms, and any full clone on the machine are a `cd` away,
and a forge holds the real fix. `[judge].leaks` lists patterns — the fix's sha, `gh issue|pr`, the forge URL, other
checkouts' paths — that void a trial whose tool calls match one; any path in the lab outside the trial's own arm voids
it too. Remove scratch full clones of the bench repo before a run. A synthetic seed (a planted defect) has no solution
to leak and needs no sealing. An `allowed_tools` allowlist is no substitute: agents chain shell commands that no narrow
rule matches, and the bench stops measuring the node.
