"""The figures of a comparison's report."""

from __future__ import annotations

from core.values import mean
from modules.report.content import Data
from modules.report.figures import METRICS
from modules.report.html import arm_cell, esc, note, pct, table


def fig_outcomes(d: Data) -> str:
    rows = [
        f'<tr>{arm_cell(a)}<td class="plot"><div class="track"><span class="fill" '
        f'style="width:{100 * h["n"] / h["of"] if h["of"] else 0:.1f}%"></span></div></td>'
        f'<td class="n"><b>{pct(h["n"], h["of"])}</b> {h["n"]}/{h["of"]}</td></tr>'
        for a in d["arms"]
        for h in [a["headline"]]
    ]
    judged = esc(d["arms"][0]["headline"]["label"].capitalize())
    return table(["Arm", "Share of trials, 0 to 100%", judged], rows, "bars")


def fig_drift(d: Data) -> str:
    control = next(a for a in d["arms"] if a["role"] == "control")
    twin = next((a for a in d["arms"] if a["role"] == "twin"), None)
    others = [a for a in d["arms"] if a["role"] == "treatment"]

    def rate(a: dict) -> float | None:
        h = a["headline"]
        return 100 * h["n"] / h["of"] if h["of"] else None

    measures = [(esc(control["headline"]["label"].capitalize()), rate, "{:.0f}%".format, "{:.0f} pts".format)]
    measures += [(label, lambda a, k=k: mean(a[k]), spec, spec) for k, label, spec in METRICS]
    rows = []
    for label, get, spec, size in measures:

        def diff(x: float, size=size) -> str:
            return ("+" if x > 0 else "−" if x < 0 else "") + size(abs(x))  # noqa: RUF001 -- a true minus sign

        c, t = get(control), get(twin) if twin else None
        drift = None if c is None or t is None else t - c
        tds = [spec(c) if c is not None else "—", diff(drift) if drift is not None else "—"]
        for a in others:
            v = get(a)
            if v is None or c is None:
                tds.append("—")
                continue
            partial = label == "Cost" and (a["unpriced"] or control["unpriced"])
            judged = (
                "partial cost, not comparable"
                if partial
                else "no twin"
                if drift is None
                else "beyond drift"
                if abs(v - c) > abs(drift)
                else "within drift"
            )
            tds.append(f"{diff(v - c)} <small>{judged}</small>")
        rows.append(f'<tr><th scope="row">{label}</th>' + "".join(f'<td class="n">{x}</td>' for x in tds) + "</tr>")
    said = (
        "The twin is the control run again, so its difference is noise. A difference beyond it is worth a decision "
        "only with enough replicates behind both."
        if twin
        else "No A/A twin ran, so no difference here can be told from noise."
    )
    head = ["Measure", "Control", "Twin's drift", *(esc(a["label"]) for a in others)]
    return table(head, rows, "drift") + note(said)


def fig_trials(d: Data) -> str:
    graded = any(r["fixed"] is not None for a in d["arms"] for r in a["records"])
    rows = [
        f'<tr><th scope="row">{esc(a["label"])} {r["replicate"]}</th><td>{"yes" if r["valid"] else "<b>no</b>"}</td>'
        + (f"<td>{'—' if r['fixed'] is None else 'yes' if r['fixed'] else 'no'}</td>" if graded else "")
        + f"<td>{esc(', '.join(r['reached']) or '—')}</td>"
        + "".join(f'<td class="n">{spec(r[k]) if r[k] is not None else "—"}</td>' for k, _, spec in METRICS)
        + "</tr>"
        for a in d["arms"]
        for r in a["records"]
    ]
    head = ["Trial", "Valid", *(["Fixed"] if graded else []), "Reached", *(label for _, label, _ in METRICS)]
    return table(head, rows)
