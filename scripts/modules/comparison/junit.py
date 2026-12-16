"""Reading pytest's junit XML. Pure."""

from __future__ import annotations

import xml.etree.ElementTree as ET


def junit_outcomes(xml: str) -> dict[str, bool]:
    """Each test's node id and whether it passed; a skipped test counts as passed, an error as failed."""
    out = {}
    for case in ET.fromstring(xml).iter("testcase"):
        parts = case.get("classname", "").split(".")
        # A classname is `tests.test_x` or `tests.test_x.TestClass`: the file is the longest prefix naming a module.
        cut = next((i for i in range(len(parts), 0, -1) if parts[i - 1].startswith("test_")), len(parts))
        node = "/".join(parts[:cut]) + ".py::" + "::".join([*parts[cut:], case.get("name", "")])
        out[node] = not any(child.tag in ("failure", "error") for child in case)
    return out
