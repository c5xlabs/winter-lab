# Experiment types

An experiment's `kind` names its type. The type decides what a trial is given and how it is judged. The shared docs and
workflows hold for every type and name none of them. Read the doc of the type you are working with.

| Type                                                        | `kind`                         | When the question is                                                                        |
| ----------------------------------------------------------- | ------------------------------ | ------------------------------------------------------------------------------------------- |
| [A/B comparison](./ab-comparison.md)                        | `compare`, the default         | Which version of a workspace, model, harness or prompt does better at one step of real work |
| [Progressive-disclosure check](./progressive-disclosure.md) | `progressive-disclosure-check` | Whether agents find the doc that holds an answer, over a bank of questions                  |

## What a type's doc holds

Every type's doc has these sections, under these names. The shared docs and workflows send a reader to them by name.

| Section           | Holds                                                                                    | Read by                                                                                        |
| ----------------- | ---------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| **Configuration** | the `experiment.toml` settings and files it adds to [the shared ones](../experiments.md) | [design](../workflows/design-an-experiment.md)                                                 |
| **Design**        | what to decide and write, in order                                                       | [design](../workflows/design-an-experiment.md)                                                 |
| **Rules**         | the `lab:<slug>` rules it adds to [the shared ones](../rules.md)                         | [design](../workflows/design-an-experiment.md), [review](../workflows/review-an-experiment.md) |
| **Run**           | what its trials need before, during, and after a wave                                    | [run](../workflows/run-an-experiment.md)                                                       |
| **Verdict**       | how a trial is judged, how noise is measured, and how to read the result                 | [judge](../workflows/judge-an-experiment.md)                                                   |
| **Report**        | the sections, figures, words, and limits it adds to [every report](../report.md)         | [report](../workflows/write-a-report.md)                                                       |

## Adding a type

Write its doc here with those sections, and add its row to the first table. Work only that type needs, such as
[writing a question bank](../workflows/write-a-question-bank.md), can be its own workflow, linked from the type's doc.
Its code is a package of its own too ([driver.md](../driver.md#shared-modules-know-no-type)). No shared doc changes: a
shared doc that would need to name the new type is holding something that belongs in a type's doc.
