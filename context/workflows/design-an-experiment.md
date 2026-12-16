# Design an experiment

Turn a hypothesis about a workspace, harness, model, or graph node into an experiment folder that is ready to run. Read
[`../rules.md`](../rules.md) and [`../experiments.md`](../experiments.md) in full before writing anything, and the lab's
notebook, `experiments/README.md`. Iterate on a design in a scratch experiment and delete it; only the final design's
trials are kept (`lab:only-the-design`).

1. **State the hypothesis as one variable.** If the request varies two things (a model *and* a prompt), split it into
   two experiments or ask which one matters. Name the variable in one sentence that a verdict can support or fail to.
   Name the folder for the question (`lab:hypothesis-name`), and declare the factors its results are laid out by
   (`lab:declared-factors`).
2. **Pick the type** from [`../experiment-types/index.md`](../experiment-types/index.md), and read its doc's
   **Configuration**, **Design**, and **Rules** sections in full.
3. **Write what the type asks for**, by its **Design** section.
4. **Write the arms.** A control, each treatment, and any arm the type adds. Run `lab.py pin <exp>` first and write each
   patch against the pinned workspace (`base` + `pins.patch`): an extension version is a patch to its `ref` line and
   `config.lock` entry. Make each patch the smallest diff that expresses the variable.
5. **Choose the scale.** Two or three replicates prove the machinery. Say so to the user, with the expected cost per
   trial and the total it implies, before anyone runs it.
6. **Write `README.md`** with every part `lab:experiment-readme` lists, the result left to fill in.
7. **Review it** by [`./review-an-experiment.md`](./review-an-experiment.md), and fix what that finds.
   [`./run-an-experiment.md`](./run-an-experiment.md) comes next.
