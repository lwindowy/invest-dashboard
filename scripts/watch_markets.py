"""Dated peer observations and explicit sensitivities. No price targets or screen decisions."""

from collections import Counter
from statistics import median

from review_prices import finite, positive, recent
from watch_numbers import compact, ratio


def observations(screen, today):
    if not screen or not recent(screen.get("fetched"), today, 7) or screen.get("stale"):
        return {}
    rows = screen.get("rows") or []
    counts = Counter(x["ticker"] for x in rows)
    return {
        x["ticker"]: dict(x, fetched=screen["fetched"])
        for x in rows
        if counts[x["ticker"]] == 1
        and not x.get("stale")
        and recent(x.get("asof"), today, 7)
        and x["asof"] <= screen["fetched"]
        and positive(x.get("market_cap"))
    }


def screen_quote(t, pool, item, picture):
    """Use the US large-cap screener only with independent issuer and currency evidence."""
    x = pool.get(t, {})
    if (
        item["market"] != "us"
        or not item.get("cik")
        or not x
        or picture.get("currency") != "USD"
        or not positive(x.get("price"))
        or x.get("currency", "USD") != "USD"
    ):
        return {}
    return dict(
        ticker=t,
        price=x["price"],
        asof=x["asof"],
        currency="USD",
        screen=True,
        fund=dict(
            currency="USD",
            fetched=x["fetched"],
            market_cap=x["market_cap"],
            per=x.get("pe"),
            forward_per=x.get("fpe"),
            psr=x.get("ps"),
            industry=x.get("industry"),
        ),
    )


def listed_peers(t, industry, pool, rows):
    if not industry:
        return []
    # One ticker per issuer. Share classes can be missing from the XBRL universe.
    aliases = {"GOOGL": "GOOG", "FOXA": "FOX", "NWSA": "NWS"}

    def key(symbol):
        main = aliases.get(symbol, symbol)
        return rows.get(main, {}).get("cik") or main

    seen = {key(t)}
    peers = []
    for ticker, x in sorted(pool.items()):
        other = key(ticker)
        if (
            other in seen
            or x.get("industry") != industry
            or ticker == t
            or aliases.get(ticker, ticker) == aliases.get(t, t)
        ):
            continue
        seen.add(other)
        peers.append(x)
    return peers


def context(value, stock, row, rows, pool, today, quotes):
    """Avoid comparing cash yields calculated by different methods."""
    if not value:
        return
    if stock.get("screen"):
        value["source"] = "screen"
    if recent(stock.get("asof"), today, 7) and positive(stock.get("price")):
        value.update(price=stock["price"], asof=stock["asof"])
    if value["currency"] != "USD" or not value.get("asof") or value.get("retained"):
        return
    t = stock["ticker"]
    basis = row.get("value") or {}
    own = stock.get("fund") or {}
    q = quotes.get(t) or pool.get(t) or {}
    if q.get("asof") != value["asof"] or q.get("cik", row.get("cik")) != row.get("cik"):
        q = {}
    comparisons = []
    for k, field, orig in (
        ("forward_per", "fpe", "median"),
        ("psr", "ps", "salesBasis"),
        ("screenYield", "fcf_yield", "cashBasis"),
    ):
        val = value.get(k) if k != "screenYield" else q.get(field)
        if not finite(val) or (k != "screenYield" and val <= 0):
            continue
        # Keep the existing dated peer set and the exact numerator used to build it.
        series = basis.get(orig)
        ids = basis.get("peers" if k == "forward_per" else "dated") or []
        middle = series.get("median") if isinstance(series, dict) else series
        count = series.get("count") if isinstance(series, dict) else len(ids)
        if (
            finite(middle)
            and len(ids) == count
            and count >= 3
            and finite(q.get(field))
            and abs(q[field] - val) <= 0.055
            and basis.get("group")
        ):
            comparisons.append(
                dict(
                    metric=k,
                    n=count,
                    group=basis["group"],
                    me=q[field],
                    median=middle,
                    peers=ids,
                    basis="group",
                    last=value["asof"],
                )
            )
            continue
        industry = own.get("industry")
        same_day = {s: x for s, x in pool.items() if x["asof"] == value["asof"]}
        peers = listed_peers(t, industry, same_day, rows)
        peers = [x for x in peers if finite(x.get(field)) and (k == "screenYield" or positive(x[field]))]
        if len(peers) < 3:
            continue
        comparisons.append(
            dict(
                metric=k,
                n=len(peers),
                group=industry,
                me=val,
                basis="screen",
                median=round(median(x[field] for x in peers), 2),
                peers=[x["ticker"] for x in peers],
                first=min(x["asof"] for x in peers),
                last=max(x["asof"] for x in peers),
            )
        )
    if comparisons:
        value["comparisons"] = comparisons
    for item in comparisons:
        middle, me = item["median"], item["me"]
        if item["metric"] == "screenYield":
            item["gap"] = round(me - middle, 2)
        elif positive(middle):
            item["gap"] = round(100 * (me / middle - 1), 1)


def cases(picture, value, *, special=False):
    """Three-year changes in equity per diluted share. Scenarios are editable examples.

    Start at market cap/TTM income or sales. Separate operational performance,
    share-count growth and the terminal multiple. Never annualize a partial year.
    """
    trailing = picture.get("ttm") or {}
    if (
        not positive(trailing.get("revenue"))
        or not positive(value.get("market_cap"))
        or value.get("currency") != picture.get("currency")
        or picture.get("newer")
        or picture.get("mismatch")
        or picture.get("aged")
        or picture.get("waiting")
        or picture.get("blocked")
        or special
    ):
        return {}
    earnings = trailing.get("net_income")
    profitable = positive(earnings)
    # Net losses cannot support an earnings multiple. A sales multiple is
    # illustrative; cash needed before reaching breakeven is not modelled.
    if not finite(earnings):
        return {}
    method = "profit" if profitable else "sales"
    start = value["market_cap"] / (earnings if profitable else trailing["revenue"])
    if not 0.01 <= start <= 1000:
        return {}
    last = picture["quarters"][-1]
    hist = last.get("dilution")
    diluted = round(min(30, max(0, hist)), 1) if finite(hist) else 0
    examples = []
    for growth, factor in [(-5, 0.7), (10, 1), (25, 1.3)]:
        mult = round(start * factor, 4)
        result = project(start, growth, diluted, mult)
        examples.append(dict(growth=growth, dilution=diluted, multiple=mult, **result))
    return compact(
        dict(
            method=method,
            start=round(start, 6),
            examples=examples,
            dilution=hist,
            currentMargin=ratio(earnings, trailing["revenue"]),
            base=trailing["end"],
        )
    )


def project(start, growth, dilution, multiple):
    if (
        not positive(start)
        or not positive(multiple)
        or not finite(growth)
        or not finite(dilution)
        or min(growth, dilution) <= -100
    ):
        return {}
    units = ((1 + growth / 100) / (1 + dilution / 100)) ** 3 * multiple / start
    # Compound growth needed for a 10% annual per-share return at this terminal multiple.
    needed = (1 + dilution / 100) * 1.10 * (start / multiple) ** (1 / 3) - 1
    return dict(
        change=round((units - 1) * 100, 1),
        annual=round((units ** (1 / 3) - 1) * 100, 1),
        need=round(needed * 100, 1),
    )
