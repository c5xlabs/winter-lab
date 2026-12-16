# The lab report

A lab report is the document a person reads to decide something from an experiment. `results/verdict.md` is the record;
the report discusses it: what was asked, what came back, how far to trust it, what to do next. Write one once a verdict
exists that someone will act on or share. A pilot, a bench shakedown, or a run whose trials are mostly invalid needs
only the README's result section. [`./workflows/write-a-report.md`](./workflows/write-a-report.md) is the order of work
for writing one.

Each report has the same sections and look. What fills them depends on the experiment: drop a figure that says nothing,
add one the question needs.

## What a report holds

| Section                      | Holds                                                                                                                       |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| **Title**                    | the question, in plain words; the experiment's name, the date, and the strength: decisive, suggestive, or too small to tell |
| **Why it was tested**        | what changed and what could have gone wrong, for a colleague who has never heard of the lab                                 |
| **Answer**                   | one or two sentences with the strongest number, the headline rate per arm, and what to do with it                           |
| **What we found**            | one finding per main figure, above it: the claim in bold, the numbers behind it, the trials read to confirm it              |
| **How we tested it**         | what a trial sees and where it stops, how it is judged, tries, the hypothesis, each arm's difference                        |
| **What the data can't show** | the conclusions a reader might draw that this data does not carry, and why                                                  |
| **Next steps**               | what to run or change, and what each would settle                                                                           |
| **Appendix: more results**   | the remaining figures, for a reader who wants to check                                                                      |
| **Source**                   | the experiment folder and commit the numbers come from, and what drew the figures                                           |

The **Report** section of [the experiment's type doc](./experiment-types/index.md) adds its own sections, figures,
words, and limits.

## What it may claim

[verdict.md](./verdict.md) decides what a result supports; the report says so in words.

- Call a difference real only when it clears the noise between identical runs, with enough replicates behind it. Each
  type's doc says how that noise is measured. With one replicate per cell, the strength is "too small to tell".
- State under "What the data can't show" whatever applies: few replicates, invalid trials and why, trials split across
  latch states (`lab:split-on-latch`), partial cost (`lab:price-every-model`), one model only, and the limits its type
  adds.
- Report cost beside quality, never folded into one score.

## Where numbers come from

Every number comes from the experiment's records through `scripts/report.py`, which writes `data.json` and the figures.
Copy numbers for the prose from `data.json` or `verdict.md`, never from memory. A number neither holds, such as how many
trials opened a given file, is counted from the records with a command, and its finding says what was counted.
`report.py` stops when the verdict and the records disagree. It rounds percentages, so quote counts (`26 of 37`) beside
rates.

## Files

```text
experiments/<exp>/report/
├── report.html      the report: self-contained, for reading in a browser
├── report.pdf       the same page printed, for sharing
├── data.json        every number the figures use
└── figures/         only when drawn: <name>.html, its source, and <name>.svg, what the page embeds
```

Always produce both. The HTML is the source and the PDF is printed from it, so print again after every edit.

## Look

White page, dark ink, hairline rules, a serif for the title and answer, one accent. Green, yellow, orange and red run
from best to worst. A mark, number, or label stands beside the color. `scripts/modules/report/report-template.html`
carries the look.

## Drawing figures with diagram-design

`report.py` draws every figure each type's doc lists. When the `diagram-design` skill
(<https://github.com/cathrynlavery/diagram-design>) is in the session's skill list, prefer it for the figures that carry
the argument: a stacked bar of outcomes, a dumbbell of two arms, or a diagram of the design. The page already uses its
default colors, so its figures match.

1. Load it with the Skill tool: `diagram-design:diagram-design` from the plugin, `diagram-design` from a standalone
   install.
2. Ask for one figure at a time, saved as `report/figures/<name>.html`, with its values from `data.json`, the
   `doc-inline` size, and system fonts. Its first-use question about brand colors gets "keep default" unless the user
   has a brand profile; with one, set the same colors in `report.html`'s `:root`.
3. Export it: `python3 <skill-dir>/scripts/export_svg.py figures/<name>.html figures/<name>.svg --system-fonts`.
   `<skill-dir>` is the base directory the skill prints when it loads.
4. Run `report.py` again. A `figures/<name>.svg` replaces the built-in figure of that name. For a new figure, put
   `<!-- figure:<name> --><!-- /figure:<name> -->` where it belongs. Check its smallest text is readable at page width.

Keep any table with a row per trial or per question built in: its heatmap holds seven rows at most, and it sends lists
to tables. It draws diagrams, not documents, and its `export_pdf.py` fits one diagram on one page, so the report's PDF
is printed from a browser either way.

When the skill is absent, use the built-in figures and say so in the report's source line. Never install it unasked; the
user can, with `/plugin marketplace add cathrynlavery/diagram-design` and then
`/plugin install diagram-design@diagram-design`.

## Printing the PDF

Print `report.html` to `report.pdf` beside it, with a headless Chromium-based browser, driven directly or through
Playwright: whichever the machine already has. The page carries its own print styles, so the print needs only:

- the page opened by its absolute `file://` path;
- letter paper, the page's own margins, and no browser header or footer;
- a throwaway browser profile, apart from any browser already open.

If the machine has no such browser, install nothing unasked: hand over the HTML and say the PDF is missing.
