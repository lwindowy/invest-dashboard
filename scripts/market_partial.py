"""Unranked issuer notes for a verified filing with an incomplete quarter.

Do not fix data for the watch note or the main screen by assuming missing
sales, a sign on spending, or an annual share count for a standalone quarter.
"""

import watch_sources
from market_basis import consecutive, divide, keep
from review_prices import finite

FLOWS = (
    "revenue",
    "op_income",
    "net_income",
    "gross_profit",
    "ocf",
    "capex",
    "sbc",
    "buyback",
    "dividends",
    "rnd",
    "interest_expense",
)


def quarter(q, seq, year):
    if not year or len(seq) != 4 or not consecutive(seq) or year["filed"] != q["filed"]:
        return None
    out = dict(q)
    for key in FLOWS:
        if (
            not finite(year.get(key))
            or not all(finite(x.get(key)) for x in seq)
            or sum(x[key] for x in seq) != year[key]
        ):
            out.pop(key, None)
    # A contradictory sales total invalidates this whole quarter. When sales
    # are not reported on either period, require a separate net income tie.
    if "revenue" not in out and (
        "revenue" in year or any("revenue" in x for x in seq) or "net_income" not in out
    ):
        return None
    if "ocf" not in out or "capex" not in out:
        out.pop("fcf", None)
    return out


def recover(raw, ticker, cik, docs, today):
    watch_sources.match(raw, ticker, cik)
    checks = raw.get("checks") or {}
    end = checks.get("latest_quarter_end")
    report = watch_sources.current_document(docs)
    if (
        not watch_sources.valid_date(end, today, 150)
        or checks.get("reconciles") != "ok"
        or checks.get("revenue") != "ok"
        or raw.get("currency", "USD") != "USD"
        or not report
        or report["end"] != end
        or watch_sources.cautions(docs, end, today)
    ):
        return None
    latest = [q for q in raw["quarterly"] if q.get("period_end") == end]
    if len(latest) != 1:
        return None
    last = latest[0]
    if (
        last.get("form") not in ("10-Q", "10-K", "10-K (derived from YTD)")
        or last.get("filed") != report["date"]
        or report["form"] != ("10-Q" if last["form"] == "10-Q" else "10-K")
        or sum(d["form"] == report["form"] and d["end"] == end and d["date"] == report["date"] for d in docs)
        != 1
    ):
        return None
    if last.get("revenue") is None:
        reason = "noSales"
    elif finite(last.get("capex")) and last["capex"] < 0:
        reason = "outlay"
    elif last.get("form") == "10-K":
        reason = "annualQuarter"
    else:
        return None
    qs = watch_sources.periods(raw, "quarterly", today, allow_partial=True)
    ys = watch_sources.periods(raw, "annual", today, allow_partial=True)
    annual = {x["end"]: x for x in ys}
    valid = []
    for i, q in enumerate(qs):
        if q.get("derived"):
            seq = qs[i - 3 : i + 1] if i >= 3 else []
            if not seq or any(x.get("derived") for x in seq[:3]):
                continue
            q = quarter(q, seq, annual.get(q["end"]))
            if not q:
                continue
        valid.append(q)
    if (
        not valid
        or valid[-1]["end"] != end
        or valid[-1]["filed"] != report["date"]
        or not any(k in valid[-1] for k in ("cash", "net_income", "ocf", "op_income"))
    ):
        return None
    return dict(
        cik=cik,
        currency="USD",
        quarterly=valid,
        annual=ys[-10:],
        doc=report,
        checked=str(today),
        splits=[],
        partial=reason,
    )


def burn(values, qs):
    if values.get("family") != "business" or not qs:
        return {}
    cash = values.get("cash")
    fcf = values.get("fcf")
    ocf = values.get("ocf")
    investments = qs[-1].get("short_investments")
    if not finite(investments) or investments < 0:
        investments = None
    use = fcf if finite(fcf) else ocf
    spending = finite(use) and use < 0
    return keep(
        cash=cash,
        investments=investments,
        months=divide(cash, -use, 12) if spending else None,
        withInvestments=divide(cash + investments, -use, 12)
        if spending and finite(cash) and finite(investments)
        else None,
        basis="fcf" if finite(fcf) else "ocf" if finite(ocf) else None,
        current=use,
        research=values.get("research"),
    )
