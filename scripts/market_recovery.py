"""Study losses before profit valuation becomes meaningful.

All conditions reuse existing operating, funding and peer thresholds. The
profile is for investigation only. It cannot change a score, label or ledger.
"""

from market_basis import keep
from review_prices import finite, positive

GROUPS = ("preProfit", "improving", "funded", "belowSales")


def all_known(*values):
    """A known failure prevails. Incomplete evidence cannot become a pass."""
    if any(v is False for v in values):
        return False
    if all(v is True for v in values):
        return True


def enough(n, limit):
    if finite(n):
        return n >= limit


def capped(n, limit):
    if finite(n):
        return n <= limit


def profile(row):
    if (
        row.get("reason") != "loss"
        or row.get("family") != "business"
        or not finite(row.get("net"))
        or row["net"] > 0
        or row.get("wait")
        or row.get("partial")
        or row.get("discrepancy")
        or set(row.get("attention", ())) & {"1.03", "4.02"}
    ):
        return
    g = row.get
    sales = all_known(enough(g("growth"), 8), enough(g("perShare"), 5))
    margin = None
    if positive(g("opMargin")) or enough(g("improvement"), 3):
        margin = True
    elif finite(g("opMargin")) and finite(g("improvement")):
        margin = False
    funding = None
    if finite(g("fcf")):
        funding = True if g("fcf") >= 0 else enough(g("runway"), 24)
    funds = all_known(funding, capped(g("dilution"), 10), capped(g("liabilities"), 85))
    peers = g("peer", {})
    multiple = peers.get("ps")
    comparison = None
    if (
        peers.get("psN", 0) >= 5
        and str(peers.get("code", "")).isdigit()
        and positive(multiple)
        and positive(g("ps"))
    ):
        comparison = g("ps") <= multiple
    level = 0
    for passed in (sales is True and margin is True, funds, comparison):
        if passed is not True:
            break
        level += 1
    return keep(
        level=level,
        sales=sales,
        margin=margin,
        funds=funds,
        price=comparison,
        perShare=g("perShare"),
        opMargin=g("opMargin"),
        improvement=g("improvement"),
        fcf=g("fcf"),
        runway=g("runway"),
        liabilities=g("liabilities"),
        peer=multiple if comparison is not None else None,
    )
