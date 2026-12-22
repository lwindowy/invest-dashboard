"""An additional, separately falsifiable sustained growth and price test.

Use net income after three years per $100 of *initial* revenue (equity
for financials). The denominator never contains a later share price, and
losses never need a fictitious positive starting P/E.
"""

from statistics import median

from market_basis import divide, keep
from review_prices import finite, positive

REQUIRED = 15
MIN_OBS = 20


def unit(row):
    return "equity" if row["family"] == "finance" else "sales"


def realized(row, later):
    """Signed USD earned in the final four quarters per $100 at the start."""
    if not later or row["cik"] != later["cik"] or row["family"] != later["family"]:
        return None
    return divide(later.get("net"), row.get(unit(row)))


def terms(row):
    """No exit multiple without five other profitable issuers in a like sector."""
    if row.get("wait") or row.get("reason") in ("mixed", "broad", "notice", "peers", "reit"):
        return None
    if row.get("family") not in ("finance", "business") or row["sic"] in ("6199", "6799", "6792", "6795"):
        return None
    peer = row.get("peer", {})
    pe = peer.get("pe")
    if not str(peer.get("code", "")).isdigit() or peer.get("peN", 0) < 5 or not positive(pe):
        return None
    start = divide(row.get("cap"), row.get(unit(row)), 1)
    if not positive(start) or not positive(row.get("price")) or not finite(row.get("dilution")):
        return None
    multiple = min(pe, 22 if row["family"] == "finance" else 32)
    if positive(row.get("pe")):
        multiple = min(1.25 * row["pe"], multiple)
    if not positive(multiple):
        return None
    dilution = max(0, row["dilution"])
    factor = ((1 + REQUIRED / 100) * (1 + dilution / 100)) ** 3
    need = 100 * start * factor / multiple
    if not positive(need) or round(need, 5) <= 0:
        return None
    return dict(
        unit=unit(row),
        start=start,
        need=round(need, 5),
        multiple=round(multiple, 5),
        dilution=round(dilution, 4),
    )


def comparison(row, results):
    """Compare with every matured signed result. Keep missing peers visible."""
    condition = terms(row)
    if not condition:
        return None
    total = len(results)
    known = sorted(x for x in results if finite(x))
    n = len(known)
    base = dict(**condition, n=total, known=n)
    if n < MIN_OBS or n * 5 < total * 3:
        return base
    need = condition["need"]
    achieved = sum(v >= need for v in known)
    middle = median(known)
    return keep(
        **base,
        median=round(middle, 5),
        q1=known[(n - 1) // 4],
        q3=known[(n - 1) * 3 // 4],
        reached=achieved,
        negative=sum(v <= 0 for v in known),
        supported=achieved * 3 >= n and achieved * 4 >= total,
        price=round(row["price"] * middle / need, 4) if positive(middle) else None,
    )


def signal(row):
    """Keep this experiment independent from the original selection and from orders."""
    g = row.get
    if g("wait") or g("reason") in {"mixed", "notice", "reit"} or g("family") not in ("finance", "business"):
        return False
    if row["sic"] in {"6199", "6799", "6792", "6795"} or not all(
        finite(g(k)) for k in ("growth", "prior", "perShare", "dilution")
    ):
        return False
    if g("growth") < 15 or g("prior") < 10 or g("perShare") < 10 or not -40 <= g("dilution") <= 10:
        return False
    if g("family") == "finance":
        return g("roe", -1) >= 7 and g("bookGrowth", -1) >= 0 and g("capitalRatio", -1) >= 5
    return positive(g("opMargin")) or g("improvement", -100) >= 3


def stage(row, check):
    """Fail closed on missing funding or valuation evidence."""
    if not signal(row):
        return None
    if row["family"] == "business":
        if row.get("liabilities", 0) > 85 or row.get("liquidity", 1) < 0.8 or row.get("sbcRate", 0) > 15:
            return "risk"
        if not finite(row.get("liabilities")) or not finite(row.get("fcf")):
            return "cash"
        if row["fcf"] <= 0:
            if row["fcf"] == 0 or not finite(row.get("runway")):
                return "cash"
            if row["runway"] < 24:
                return "risk"
    if not check or "supported" not in check:
        return "unknown"
    return "pass" if check["supported"] else "price"
