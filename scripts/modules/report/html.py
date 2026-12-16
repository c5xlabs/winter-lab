"""Setting numbers and text as HTML. Pure."""

from __future__ import annotations

import html
from collections.abc import Iterable

# The roles every type has. An arm a type sets apart says what it is in its label.
ROLES = ("control", "twin", "treatment")


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def pct(n: int, of: int) -> str:
    return f"{100 * n / of:.0f}%" if of else "—"


def dollars(amount: float) -> str:
    """Two decimals, or four for the fractions of a cent a short trial costs."""
    return f"${amount:.2f}" if abs(amount) >= 0.1 else f"${amount:.4f}"


def note(text: str) -> str:
    return f'<p class="note">{text}</p>'


def table(head: Iterable[str], rows: Iterable[str], cls: str = "") -> str:
    ths = "".join(f'<th scope="col">{h}</th>' for h in head)
    body = f"<thead><tr>{ths}</tr></thead><tbody>{''.join(rows)}</tbody>"
    return f'<div class="scroll"><table class="{cls}">{body}</table></div>'


def arm_cell(arm: dict) -> str:
    role = f" <small>{esc(arm['role'])}</small>" if arm["role"] in ROLES and arm["role"] != arm["label"] else ""
    return f'<th scope="row">{esc(arm["label"])}{role}</th>'
