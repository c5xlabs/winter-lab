# winter-lab

Experiments over whole winter workspaces, of several [types](./context/experiment-types/index.md). A **lab** is a winter
workspace whose feature environments are **arms**: each arm holds a complete other workspace, cut from one pinned commit
and initialized in place, with its own trial environments inside. Where winter is *one workspace, many feature
environments*, the lab is *one lab, many workspaces*.

```text
lab-workspace/                          the lab (a winter workspace)
├── experiments/<exp>/                  committed design: experiment.toml, README.md, arms/*.patch, what its type adds,
│   │                                   pins.patch + pins.json (written once by `lab.py pin`)
│   └── results/<factor values…>/<n>.*  trial records laid out by the declared factors; arm fingerprints, verdict.md
├── projects/<ws>/                      source checkout of the workspace under study (nested = true); arm branches
└── w<digest>/                          lab feature env = one ARM (dir + port band), named opaquely per (exp, arm)
    └── <ws>/                           worktree on the env-named branch, initialized by winter as a nested workspace
        ├── .winter/config.lock         every extension pinned to the experiment's shared pins
        ├── .winter/config.local.toml   winter-written: the arm's port band, service prefix, env count, git identity
        ├── projects/…                  the arm's own source checkouts
        └── t<rep>/                     the arm's feature env for one TRIAL replicate
```

## Vocabulary

- **Experiment** — a hypothesis, the arms that test it, what each trial is given, how many replicates, and how trials
  are judged. One folder under `experiments/`. Its **type** decides what a trial is given and how it is judged.
- **Arm** — one workspace definition: the experiment's base commit, plus its shared extension pins (`pins.patch`), plus
  at most one patch. An arm with no patch is the **control**.
- **Trial** — one session in one arm, on what the experiment's type gives it. A **wave** runs every arm's trials of the
  same replicate side by side.
- **Fingerprint** — `winter ws fingerprint`: a digest of an arm's tracked content and every extension's. Arms that
  differ only in name share one; a trial whose arm fingerprint changed while it ran is **tampered** and void.

## Rules

- IMPORTANT: Trials run only in arm workspaces this lab materialized — never in a project workspace, whose context
  drifts with every pull and is not the lab's to pin.
- IMPORTANT: Run the leak probe before an experiment's first wave. A trial session primed with anything outside its arm
  — the lab's own `CLAUDE.md`, user-level plugins or hooks — is not measuring the arm.
- Every arm of an experiment is cut from the same `pins.patch`. Never re-pin an experiment that has trials; start a new
  one.
- IMPORTANT: Every experiment satisfies [context/rules.md](./context/rules.md) and its type's own rules.
  [Review it](./context/workflows/review-an-experiment.md) before the first wave and after the last.
- Never read a winner off a verdict until the difference clears the noise between identical runs, as the experiment's
  type measures it, with enough replicates behind it.
- Name a model by its full ID and check every trial's `models` agrees; never read cost off `total_cost_usd` without
  checking it against tokens (`context/models-and-cost.md`).
- Before designing an experiment, read the lab notebook, `experiments/README.md` in the lab: what has run, what it
  taught, and the backlog.

## Workflows

When the request is a whole workflow, follow it. It sends you to the facts it needs.

| Workflow                                                                                 | When the request is                                                                                  |
| ---------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| [context/workflows/design-an-experiment.md](./context/workflows/design-an-experiment.md) | Turning a hypothesis about a workspace, harness, model, or graph node into an experiment folder      |
| [context/workflows/review-an-experiment.md](./context/workflows/review-an-experiment.md) | Checking or auditing an experiment against the rules, before its first wave or after a run           |
| [context/workflows/run-an-experiment.md](./context/workflows/run-an-experiment.md)       | Pinning, materializing, probing, and running an experiment, or resuming one                          |
| [context/workflows/judge-an-experiment.md](./context/workflows/judge-an-experiment.md)   | Judging an experiment's trials and saying what they support                                          |
| [context/workflows/write-a-report.md](./context/workflows/write-a-report.md)             | Writing or updating a report, HTML and PDF, on a judged experiment that someone will act on or share |

## Routing

| Read                                                                     | When…                                                                                              |
| ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- |
| [context/experiment-types/index.md](./context/experiment-types/index.md) | …choosing an experiment's type, working on anything one type adds, or adding a type                |
| [context/experiments.md](./context/experiments.md)                       | …configuring an experiment of any type — `experiment.toml`, lab-local repositories, arms           |
| [context/rules.md](./context/rules.md)                                   | …resolving a cited `lab:<slug>`, or checking what every experiment must satisfy                    |
| [context/topology.md](./context/topology.md)                             | …materializing or debugging arms — nested repos, pins, port bands, teardown                        |
| [context/isolation.md](./context/isolation.md)                           | …proving a trial measures only its arm — leak probe, tamper check, sealing                         |
| [context/verdict.md](./context/verdict.md)                               | …reading results and deciding what they support                                                    |
| [context/models-and-cost.md](./context/models-and-cost.md)               | …choosing a model, pricing trials, or setting the prompt-cache lifetime                            |
| [context/report.md](./context/report.md)                                 | …deciding what a lab report holds and may claim, how it looks, or how its figures and PDF are made |
| [context/driver.md](./context/driver.md)                                 | …changing the driver's code under `scripts/`, or writing a new type's                              |

The driver is `scripts/lab.py`; run it from the lab root as `python3 .winter/ext/winter-lab/scripts/lab.py <command> …`.

- Experiment commands, taking `<experiment>`: `pin`, `arm`, `fingerprint`, `probe`, `trial`, `run`, `verdict`. A type
  may add commands and flags; the **Run** section of its doc names them.
- `transcript <record>`: a trial as readable markdown.
- `opencode-export <paths>`: save OpenCode session trees.
- `latch`: the `atis-latch` a fresh headless session gets now.
