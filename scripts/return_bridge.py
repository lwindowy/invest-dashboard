"""Three-year, per-share hurdle. Units are percentages and multiples.

No presumption about management targets, future growth or probability.
'profit' uses total net income (not EPS), 'sales' uses revenue, 'equity'
uses book equity. 'margin' converts year-three sales to profits at the
specified net margin. A company cannot trade on a positive P/E at a loss.
"""

from math import isfinite


def valid(n, low, high):
    return type(n) in (int, float) and low <= n <= high and isfinite(n)


def project(*, mode, start, growth, dilution, multiple, hurdle=15, price=None, margin=None):
    if (
        mode not in ("profit", "sales", "equity", "margin")
        or not valid(start, 0.0001, 10000)
        or not valid(growth, -99, 300)
        or not valid(dilution, -50, 200)
        or not valid(multiple, 0.0001, 10000)
        or not valid(hurdle, 0, 100)
        or (price is not None and not valid(price, 0.000001, 1e10))
        or (mode == "margin" and not valid(margin, -100, 100))
    ):
        return None
    g, d, r = (1 + x / 100 for x in (growth, dilution, hurdle))
    goal = r**3
    per_share = (g / d) ** 3
    exit_ratio = multiple / start
    result = {}
    if price is not None:
        result["target"] = price * goal
    if mode == "margin":
        result["needMargin"] = 100 * goal / (per_share * exit_ratio)
        if margin <= 0:
            return result
        exit_ratio *= margin / 100
    units = per_share * exit_ratio
    need = 100 * (r * d / exit_ratio ** (1 / 3) - 1)
    result.update(
        total=100 * (units - 1),
        annual=100 * (units ** (1 / 3) - 1),
        need=need,
        gap=growth - need,
        double=100 * (d * (2 / exit_ratio) ** (1 / 3) - 1),
        limit=100 * (g * exit_ratio ** (1 / 3) / r - 1),
        needMultiple=multiple * goal / units,
        shareImpact=100 * (1 / d**3 - 1),
    )
    if price is not None:
        result.update(exit=price * units, present=price * units / goal)
    return result if all(isfinite(x) for x in result.values()) else None

