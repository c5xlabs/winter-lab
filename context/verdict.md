# Reading a verdict

`lab.py verdict <exp>` reads every `results/<arm>/r<rep>.json` and writes `results/verdict.md`: per arm, trials run,
trials valid (not errored, not tampered), how many were off target, how many on-target trials the judge scored as a
catch, and mean findings, cost, turns, and seconds.

## What a verdict supports

- **The A/A twin is the ruler.** The control and its twin are the same definition; any difference between them is
  noise. A difference between control and treatment smaller than the twin's is not a difference.
- **Small counts measure the machinery.** Two replicates per arm show the experiment runs end to end; they cannot show
  a 2-of-2 against 1-of-2 is real. Before reading a winner, raise `replicates` until the interval around the treatment's
  rate excludes the control's.
- **Report cost beside quality, never folded in.** "As good at half the cost" is the engineer's decision to make with
  both numbers in view.
- **Read the end states, not only the score.** A marker judge counts words; open a few `result` texts per arm and
  confirm a catch is a catch.

## Off-target trials

A valid trial whose every finding is anchored outside the files `seed.patch` changes reviewed something other than the
seeded change. It is counted apart, and its miss is not scored as a miss of the defect. Read its transcript: an arm that
loses its way more often may be the treatment's real effect, or the bench may be leaving the trial something else to
review.

## When the judge is not enough

A `markers` judge works for seeded defects with a known answer. For open-ended output, add an evaluation pass: a judge
session from a model family neither arm used, shown two end states blind and in both orders. That pass is not built into
the driver yet; record its verdict beside `verdict.md` when one is run.
