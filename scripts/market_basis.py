"""Common quarterly inputs for the dated replay and the current research screen.

Amounts in USD, ratios in percent except multiples. No inferred quarters,
earnings forecasts, replacement zeroes or forward fills here. The caller
reconciles Q4 against the annual statements and checks identities and dates.
"""

from datetime import date
from statistics import median

from review_prices import finite, positive


def keep(**values):
    return {k: v for k, v in values.items() if v is not None}


def divide(x, y, scale=100):
    if finite(x) and positive(y) and finite(n := scale * (x / y)):
        return round(n, 5)


def change(x, y):
    if (q := divide(x, y)) is not None:
        return round(q - 100, 4)


def diff(x, y):
    if finite(x) and finite(y):
        return round(x - y, 4)


def mid(values, n=1):
    usable = [v for v in values if finite(v)]
    if len(usable) >= n:
        return round(median(usable), 4)


def consecutive(points):
    ends = [date.fromisoformat(row["end"]) for row in points]
    return all(75 <= (b - a).days <= 105 for a, b in zip(ends, ends[1:])) and all(
        350 <= (b - a).days <= 380 for a, b in zip(ends, ends[4:])
    )


def total(points, name, n=4):
    if len(points) == n and consecutive(points) and all(finite(x.get(name)) for x in points):
        return sum(x[name] for x in points)


def family(sic):
    # A property fund's book assets and GAAP net income are not NAV and FFO.
    if sic == "6798":
        return "reit"
    # 6199 mixes digital-asset businesses, data centres and lenders. It
    # cannot be compared with commercial banks. Keep its own peer set.
    if ("6000" <= sic < "6400" and sic not in {"6199", "6324", "6282"}) or sic[:2] == "67":
        return "finance"
    return "business"


def basis(sic, qs):
    """Accept only one continuous run ending at the latest known quarter."""
    if not qs:
        return {}
    points = qs[-9:]
    while len(points) > 1 and not consecutive(points):
        points = points[1:]
    q = points[-1]
    a = points[-5] if len(points) >= 5 else {}
    b = points[-2] if len(points) >= 2 else {}
    c = points[-6] if len(points) >= 6 else {}
    for x in points:
        if x.get("revenue", 0) < 0:
            raise ValueError("negative revenue")
    last, prev = points[-4:], points[-8:-4]

    def rate(x, key):
        return divide(x.get(key), x.get("revenue"))

    def delta(key):
        return diff(rate(q, key), rate(a, key))

    def yoy(field):
        return change(q.get(field), a.get(field))

    def trailing(field):
        return total(last, field)

    def annual(field):
        return change(trailing(field), total(prev, field))

    sales = trailing("revenue")
    profit = trailing("net_income")
    op = trailing("op_income")
    shares = q.get("shares_diluted")
    equity = q.get("equity")
    kind = family(sic)
    key = "revenue" if kind == "business" else "net_income"
    growth = yoy(key)
    prior = change(b.get(key), c.get(key))
    per = change(divide(q.get(key), shares), divide(a.get(key), a.get("shares_diluted")))
    rates = (
        [change(x.get(key), y.get(key)) for x, y in zip(points[-4:], points[-8:-4])] if len(points) >= 8 else []
    )
    gross = rate(q, "gross_profit")
    operating = rate(q, "op_income")
    ocf, capex, sbc = (trailing(k) for k in ("ocf", "capex", "sbc"))
    fcf = diff(ocf, capex)
    old_fcf = diff(total(prev, "ocf"), total(prev, "capex"))
    liabilities = q.get("total_liabilities")
    assets = q.get("total_assets")
    yr = annual(key)
    inv = yoy("inventory")
    ar = yoy("receivables")
    return keep(
        end=q["end"],
        quarters=len(points),
        family=kind,
        growth=growth,
        prior=prior,
        annual=yr,
        acceleration=diff(growth, prior),
        perShare=per,
        up=sum(x > 0 for x in rates) if rates and all(finite(x) for x in rates) else None,
        sales=sales,
        net=profit,
        op=op,
        quarter=q.get(key),
        base=a.get(key),
        shares=shares,
        dilution=yoy("shares_diluted"),
        opMargin=operating,
        improvement=delta("op_income"),
        gross=gross,
        grossDelta=delta("gross_profit"),
        ttmMargin=divide(op, sales),
        netMargin=divide(profit, sales),
        prevNet=total(prev, "net_income"),
        netGrowth=annual("net_income"),
        prevMargin=divide(total(prev, "net_income"), total(prev, "revenue")),
        roe=divide(profit, equity),
        bookGrowth=yoy("equity"),
        equity=equity,
        capitalRatio=divide(equity, assets),
        capitalShift=diff(divide(equity, assets), divide(a.get("equity"), a.get("total_assets"))),
        liquidity=divide(q.get("current_assets"), q.get("current_liabilities"), 1),
        liabilities=divide(liabilities, assets),
        assets=assets,
        cash=q.get("cash"),
        debt=q.get("debt"),
        netDebt=diff(q.get("debt"), q.get("cash")),
        ocf=ocf,
        fcf=fcf,
        previousCash=old_fcf,
        capex=capex,
        sbc=sbc,
        afterSbc=diff(fcf, sbc),
        sbcRate=divide(sbc, sales),
        cashMargin=divide(fcf, sales),
        conversion=divide(ocf, profit),
        buyback=trailing("buyback"),
        dividends=trailing("dividends"),
        research=trailing("rnd"),
        inventory=inv,
        receivables=ar,
        runway=divide(q.get("cash"), -fcf, 12) if finite(fcf) and fcf < 0 else None,
    )


def priced(data, quote):
    """Use the same price × latest quarterly weighted shares proxy in both runs.

    An independently observed market cap can block a bad observation. It
    does not silently replace the historical proxy in a multiple.
    """
    p = quote.get("price")
    shares = data.get("shares")
    if not positive(p) or not positive(shares):
        return {}
    cap = p * shares
    if not finite(cap) or cap > 1e15:
        return {}
    market = quote.get("market")
    return keep(
        cap=round(cap, 2),
        pe=divide(cap, data.get("net"), 1),
        ps=divide(cap, data.get("sales"), 1),
        pb=divide(cap, data.get("equity"), 1),
        cashYield=divide(data.get("fcf"), cap),
        ownerYield=divide(data.get("afterSbc"), cap),
        marketDiff=change(cap, market),
    )
