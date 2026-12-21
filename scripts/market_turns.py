"""Exploratory early-change screen, separate from the frozen earnings hurdle.

Derived after the first 2022–25 replay. Its accounting-only conditions also
run on older issuer records where coverage of prices and cash is poor.
No specific ticker, industry winner, forward consensus or outcome is used.
"""

from market_basis import finite, positive


def signal(row):
    """Only statement evidence. Values are annual changes against the same quarter."""
    g = row.get
    if g("quarters", 0) < 6 or not all(finite(g(k)) for k in ("growth", "prior", "dilution", "perShare")):
        return None
    if abs(row["dilution"]) > 40 or row["dilution"] > 15:
        return None
    now, prior, per = row["growth"], row["prior"], row["perShare"]
    if row["family"] == "finance":
        if (
            positive(g("base"))
            and g("equity", 0) >= 25e6
            and now >= 15
            and per >= 10
            and prior < now
            and g("bookGrowth", -100) >= 0
            and g("capitalRatio", 0) >= 5
            and g("capitalShift", -100) >= -1
            and g("roe", 0) >= 7
        ):
            return "capital"
        return None
    if (
        row["family"] != "business"
        or g("base", 0) < 10e6
        or g("sales", 0) < 40e6
        or not all(finite(g(k)) for k in ("opMargin", "improvement", "liabilities"))
        or row["liabilities"] > 85
        or g("liquidity", 1) < 0.8
    ):
        return None
    margin, change = row["opMargin"], row["improvement"]
    # Demand reappears after contraction, losses narrow toward break-even,
    # or an otherwise profitable business keeps its margin through a slump.
    if prior <= 0 < now and now - prior >= 10 and per > 0 and change >= 2 and margin >= 0:
        return "rebound"
    if now >= 10 and per >= 5 and change >= 3 and -10 <= margin and (margin - change <= 0 or g("net", 1) <= 0):
        return "breakeven"
    if now < 0 and now - prior >= 5 and now >= -25 and change >= 2 and margin >= 10 and positive(g("net")):
        return "trough"
    if now >= 20 and per >= 15 and now - prior >= 10 and margin >= 5 and change >= 0:
        return "step"
    return None


def classify(row):
    """A second, explicit price and cash check. Missing evidence is visible."""
    code = signal(row)
    if not code:
        return None
    finance = row["family"] == "finance"
    basis = "pb" if finance else "ps"
    gaps = row.get("gaps", {})
    gap = gaps.get(basis)
    if row.get("wait") or row.get("reason") in {"mixed", "broad", "peers"} or not finite(gap):
        stage = "unpriced"
    elif (
        row.get("sbcRate", 0) > 15
        or row.get("runway", 1000) < 12
        or row.get("dilution", 0) > 10
        or row.get("afterSbc", 0) < 0
    ):
        stage = "risk"
    elif not finance and not positive(row.get("fcf")):
        stage = "cash"
    elif gap > 0 and (not finance and gaps.get("cashYield", -100) < 1 or finance):
        stage = "premium"
    else:
        stage = "relative"
    return dict(code=code, stage=stage)
