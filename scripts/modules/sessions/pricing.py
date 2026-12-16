"""Pricing tokens for a harness that reports no cost."""

from __future__ import annotations

from collections.abc import Mapping


def price(
    usage: Mapping[str, Mapping[str, int]], prices: Mapping[str, Mapping[str, float]]
) -> tuple[float | None, list[str]]:
    """The cost of the priced models' tokens, and every model without a price, which makes the figure partial. `None`
    only when no model is priced."""
    cost, unpriced = 0.0, []
    for model, t in usage.items():
        if (p := prices.get(model)) is None:
            unpriced.append(model)
            continue
        cost += (
            t["input"] * p["input"]
            + t["cache_read"] * p["cache_read"]
            + t["cache_write"] * p["cache_write"]
            + (t["output"] + t["reasoning"]) * p["output"]
        ) / 1e6
    return (None if len(unpriced) == len(usage) else cost), unpriced
