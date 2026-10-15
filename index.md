# winter-lab

A/B experiments over whole winter workspaces. A **lab** is a winter workspace whose feature environments are **arms**:
each arm holds a complete other workspace, cut from one pinned commit and initialized in place, with its own trial
environments inside. Where winter is *one workspace, many feature environments*, the lab is *one lab, many workspaces*.

```text
lab-workspace/                          the lab (a winter workspace)
├── experiments/<exp>/                  committed design: experiment.toml, bench.md, seed.patch, arms/*.patch,
│   │                                   pins.patch + pins.json (written once by `lab.py pin`)
│   └── results/                        trial records, arm fingerprints, verdict.md
├── projects/<ws>/                      source checkout of the workspace under study (nested = true); arm branches
└── <exp>-<arm>/                        lab feature env = one ARM (dir + port band)
    └── <ws>/                           worktree on branch <exp>-<arm>, initialized by winter as a nested workspace
        ├── .winter/config.lock         every extension pinned to the experiment's shared pins
        ├── .winter/config.local.toml   winter-written: the arm's port band, service prefix, env count, git identity
        ├── projects/…                  the arm's own source checkouts
        └── t<rep>/                     the arm's feature env for one TRIAL replicate
```

## Vocabulary

- **Experiment** — a hypothesis, the arms that test it, the bench they run, how many replicates, and how trials are
  judged. One folder under `experiments/`.
- **Arm** — one workspace definition: the experiment's base commit, plus its shared extension pins (`pins.patch`), plus
  at most one patch. An arm with no patch is the **control**; a second unpatched arm is its **A/A twin**.
- **Bench** — the node-step under study, transformed out of its graph: its prompt kept, its upstream inputs replaced by
  a **seed**, its exits replaced by an **end state** the trial prints and stops at.
- **Trial** — one traversal of the bench in one arm, in a fresh trial env. A **wave** runs every arm's trial of the same
  replicate side by side.
- **Fingerprint** — `winter ws fingerprint`: a digest of an arm's tracked content and every extension's. Arms that
  differ only in name share one; a trial whose arm fingerprint changed while it ran is **tampered** and void.

## Rules

- IMPORTANT: Trials run only in arm workspaces this lab materialized — never in a project workspace, whose context
  drifts with every pull and is not the lab's to pin.
- IMPORTANT: Run the leak probe before an experiment's first wave. A trial session primed with anything outside its arm
  — the lab's own `CLAUDE.md`, user-level plugins or hooks — is not measuring the arm.
- Every arm of an experiment is cut from the same `pins.patch`. Never re-pin an experiment that has trials; start a new
  one.
- Never edit an arm workspace by hand. A change to what an arm is goes in its patch, and the arm is re-materialized.
- Never read a winner off a verdict without an A/A twin and enough replicates for the difference to clear the twin's
  drift.
- Name a model by its full ID and check every trial's `models` agrees; never read cost off `total_cost_usd` without
  checking it against tokens (`context/models-and-cost.md`).
- Before designing an experiment, read the lab notebook, `experiments/README.md` in the lab: what has run, what it
  taught, and the backlog.

## Routing

| Read                                                       | When…                                                                                 |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| [context/experiments.md](./context/experiments.md)         | …designing an experiment — `experiment.toml`, turning a graph node into a bench, arms |
| [context/topology.md](./context/topology.md)               | …materializing or debugging arms — nested repos, pins, port bands, teardown           |
| [context/isolation.md](./context/isolation.md)             | …proving a trial measures only its arm — leak probe, tamper check, sealing            |
| [context/verdict.md](./context/verdict.md)                 | …reading results and deciding what they support                                       |
| [context/models-and-cost.md](./context/models-and-cost.md) | …choosing a model, pricing trials, or setting the prompt-cache lifetime               |
| [`design` skill](./skills/design/SKILL.md)                 | …turning a hypothesis into an experiment folder                                       |
| [`run` skill](./skills/run/SKILL.md)                       | …pinning, materializing, probing, and running an experiment                           |
| [`verdict` skill](./skills/verdict/SKILL.md)               | …judging an experiment's trials                                                       |

The driver is `scripts/lab.py` (`pin`, `arm`, `fingerprint`, `probe`, `trial`, `run`, `verdict`); run it from the lab
root as `python3 .winter/ext/lab/scripts/lab.py <command> <experiment> …`.
