"""The figures every type's report has: HTML and CSS only, so they print, scale, and stay selectable. Their styles are
in `report-template.html`."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from modules.report.content import Data, Figure
from modules.report.html import arm_cell, dollars, esc, note, pct, table

# What every trial costs: its key in the data, its name, and how a number of it is written.
METRICS: tuple[tuple[str, str, Callable[[float], str]], ...] = (
    ("cost", "Cost", dollars),
    ("steps", "Turns", "{:.1f}".format),
    ("seconds", "Seconds", "{:.0f}".format),
)


def is_partial(d: Data) -> bool:
    """Whether trials are still to run, for a type that plans how many an arm gets."""
    return any(a["valid"] < d["planned"] for a in d["arms"]) if d.get("planned") else False


def fig_arms(d: Data) -> str:
    planned = f" of {d['planned']}" if is_partial(d) else ""
    rows = [
        f"<tr>{arm_cell(a)}<td>{esc(a['note'])}</td><td>{esc(', '.join(a['models']) or '—')}</td>"
        f'<td class="n">{a["trials"]}{planned}</td>'
        f'<td class="n">{a["valid"]}</td></tr>'
        for a in d["arms"]
    ]
    return table(["Arm", "What differs", "Model", "Trials", "Valid"], rows)


def fig_headline(d: Data) -> str:
    tiles = "".join(
        f'<div class="tile"><b>{pct(h["n"], h["of"])}</b><span>{esc(a["label"])}</span>'
        f"<small>{h['n']} of {h['of']} {esc(h['label'])}</small></div>"
        for a in d["arms"]
        for h in [a["headline"]]
    )
    return f'<div class="tiles">{tiles}</div>'


def fig_cost(d: Data) -> str:
    tops = {k: max((x for a in d["arms"] for x in a[k] if x is not None), default=0) or 1 for k, _, _ in METRICS}
    rows = []
    for a in d["arms"]:
        tds = []
        for k, _, spec in METRICS:
            xs = [x for x in a[k] if x is not None]
            if not xs:
                tds.append("<td>—</td>")
                continue
            m, floor = sum(xs) / len(xs), "≥ " if k == "cost" and a["unpriced"] else ""
            dots = "".join(f'<i style="left:{100 * x / tops[k]:.1f}%"></i>' for x in xs)
            tds.append(
                f"<td><b>{floor}{spec(m)}</b> <small>{spec(min(xs))} to {spec(max(xs))}</small>"
                f'<div class="strip">{dots}<u style="left:{100 * m / tops[k]:.1f}%"></u></div></td>'
            )
        rows.append(f"<tr>{arm_cell(a)}{''.join(tds)}</tr>")
    unpriced = sorted({m for a in d["arms"] for m in a["unpriced"]})
    partial = f" A cost marked ≥ leaves out {esc(', '.join(unpriced))}, which has no price." if unpriced else ""
    said = f"Mean, then range. Each dot is a trial and the bar is the mean; each column starts at zero.{partial}"
    return table(["Arm", "Cost per trial", "Turns per trial", "Seconds per trial"], rows, "cost") + note(said)


SHARED: Mapping[str, Figure] = {"arms": fig_arms, "headline": fig_headline, "cost": fig_cost}
