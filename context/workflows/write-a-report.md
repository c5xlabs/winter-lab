# Write a lab report

Turn a judged experiment into a shareable HTML page and PDF that discuss its findings and show its results.
[`../report.md`](../report.md) says what a report holds and may claim, [`../verdict.md`](../verdict.md) what a result
supports, and the **Report** section of [the type's doc](../experiment-types/index.md) what its type adds. Read those
three first; this is the order of work. Every command runs from the lab root.

1. **Start from a judged experiment.** If `results/verdict.md` is missing or older than the newest record, judge it
   first by [`./judge-an-experiment.md`](./judge-an-experiment.md). Read the experiment's `README.md`,
   `experiment.toml`, and `results/verdict.md`.
2. **Lay out the report**: `uv run -q --with pyyaml python3 .winter/ext/winter-lab/scripts/report.py <exp>` writes
   `data.json` and `report.html` in `experiments/<exp>/report/`, figures filled and prose left as `[[…]]`. `--out <dir>`
   writes a draft elsewhere.
3. **Read the trials behind the numbers.** Read the trials where arms differ, and the ones the type's doc names. A
   finding names what those trials did, not only their count.
4. **Write the prose.** Replace every `[[…]]` in `report.html`: the limits first, then the findings, then the answer, so
   the answer claims no more than the limits allow. Copy numbers from `data.json`. Delete a main figure that says
   nothing, with its finding. Write for a colleague who has never heard of the lab, in the words its type's doc gives.
   Never edit between `<!-- figure:… -->` markers; the next run overwrites it.
5. **Draw the key figures** with the `diagram-design` skill when it is in the skill list, as
   [`../report.md`](../report.md#drawing-figures-with-diagram-design) describes; otherwise keep the built-in ones. Run
   step 2's command again. It must report 0 placeholders left.
6. **Print the PDF** as [`../report.md`](../report.md#printing-the-pdf) describes.
7. **Check both.** Read the PDF's pages as images, or screenshot the HTML with the same browser: no clipped text, no
   table cut off, no figure split from its heading. Then check every number in the prose against `data.json`.
8. **Hand over**: give the paths of `report.html` and `report.pdf`, the answer, and its strength. Link the report from
   the result section of the experiment's README.

After a rerun, run step 2 again: the figures change and the prose does not. Read every sentence against the new numbers,
update the date, and print again.
