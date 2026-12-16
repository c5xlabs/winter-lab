"""Laying a report's page out, and filling its figures. Pure."""

from __future__ import annotations

import re
from collections.abc import Callable

from modules.report.content import Data, ReportLayout
from modules.report.html import esc

SECTIONS = ("example", "questions")  # the template's places for a whole section of a type's own


def lay_out(template: str, data: Data, layout: ReportLayout) -> str:
    """A new page: the template with a place for each figure, and a placeholder for the prose beside it."""
    results = "\n\n".join(
        f'<article class="finding">\n<h3>{esc(slot.title)}</h3>\n'
        "<p>[[The finding: the claim in bold, the numbers behind it, what the trials that show it did.]]</p>\n"
        f"{_place(slot.figure)}\n</article>"
        for slot in layout.main
    )
    texts = {
        "experiment": data["experiment"],
        "kind": layout.title,
        "hypothesis": data["hypothesis"],
        "built": data["built"],
    }
    blocks = {
        "results": results,
        "more": "\n\n".join(_place(slot.figure, slot.title) for slot in layout.appendix),
        **{name: layout.sections.get(name, "") for name in SECTIONS},
    }
    for name, text in ({name: esc(text) for name, text in texts.items()} | blocks).items():
        template = template.replace("{{" + name + "}}", text)
    return template


def fill(page: str, draw: Callable[[str], str]) -> str:
    """The page with every figure drawn again, its prose as it was."""

    def drawn(m: re.Match) -> str:
        return f"<!-- figure:{m[1]} -->{draw(m[1])}<!-- /figure:{m[1]} -->"

    return re.sub(r"<!-- figure:([\w-]+) -->.*?<!-- /figure:\1 -->", drawn, page, flags=re.S)


def inline_svg(svg: str) -> str:
    """A drawn figure, without the declarations a page cannot hold."""
    drawing = re.sub(r"^\s*(<\?xml.*?\?>|<!DOCTYPE.*?>)\s*", "", svg, flags=re.S)
    return f'<div class="drawn">{drawing}</div>'


def _place(figure: str, title: str = "") -> str:
    head = f"<h3>{esc(title)}</h3>\n" if title else ""
    return f'<figure id="{figure}">\n{head}<!-- figure:{figure} --><!-- /figure:{figure} -->\n</figure>'
