# Reading a verdict

`lab.py verdict <exp>` reads every trial record under `results/` and writes `results/verdict.md`, with a row per arm:
the trials run, the valid ones (not errored, not tampered), what they scored, and what they cost. The **Verdict**
section of [the experiment's type doc](./experiment-types/index.md) says how a trial is judged and what else is in it.

## What a verdict supports

- **Noise is the ruler.** Identical runs differ. A difference between arms smaller than the difference between identical
  runs is not a difference. Each type says how it measures that.
- **Small counts measure the machinery.** Two replicates per arm show the experiment runs end to end; they cannot show a
  2-of-2 against 1-of-2 is real. Raise `replicates` until the interval around the difference settles the question.
- **Report cost beside quality, never folded in.** "As good at half the cost" is the engineer's decision to make with
  both numbers in view.
- **Read the trials, not only the score.** A judge is a proxy. Open a few `result` texts per arm and confirm that what
  scored as a success is one.
