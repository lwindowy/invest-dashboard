"""Numerical parts of a company note. Keep the series, currency and reporting basis intact."""

from collections import Counter

import statement_scope
from filing_backup import number, period_gap
from review_prices import finite, positive, recent
from watch_sources import archive_link, cautions, valid_date

SERIES = (
    "revenue",
    "op_income",
    "ocf",
    "capex",
    "fcf",
    "net_income",
    "sbc",
    "buyback",
    "dividends",
    "rnd",
    "shares_diluted",
    "gross_profit",
    "interest_expense",
)
BALANCE = (
    "cash",
    "short_investments",
    "debt",
    "current_assets",
    "current_liabilities",
    "inventory",
    "receivables",
    "debt_due_1y",
    "debt_current",
    "total_assets",
    "total_liabilities",
    "equity",
    "equity_total",
)


def ratio(n, d, scale=100, precision=2):
    return round(n / d * scale, precision) if finite(n) and positive(d) else None


def growth(n, d):
    return round(100 * (n / d - 1), 2) if finite(n) and n >= 0 and positive(d) else None


def compact(obj):
    return {k: v for k, v in obj.items() if v is not None}


def sum_known(rows, key):
    if rows and all(finite(r.get(key)) for r in rows):
        return sum(r[key] for r in rows)


def consecutive(rows, n, low=75, high=105):
    return len(rows) == n and all(low <= period_gap(b["end"], a["end"]) <= high for a, b in zip(rows, rows[1:]))


def dated_rows(items, today, kind, *, shares=False, yahoo=False):
    """No synthetic Q4 from unrelated sources. Validate lengths for SEC standalone periods."""
    field = "date" if yahoo else "end"
    counts = Counter(x.get(field) for x in items)
    result = []
    lo, hi = (355, 375) if kind == "year" else (75, 105)
    for row in items:
        end = row.get(field)
        if (
            not valid_date(end, today)
            or counts[end] != 1
            or row.get("filed")
            and (not valid_date(row["filed"], today) or row["filed"] < end)
            or row.get("start")
            and (not valid_date(row["start"], today, 6000) or not lo <= period_gap(end, row["start"]) + 1 <= hi)
        ):
            continue
        out = compact({k: number(row.get(k)) for k in SERIES + BALANCE})
        if out.get("revenue", -1) < 0:
            continue
        out["end"] = end
        if row.get("derived"):
            out["derived"] = True
        if "capex" in out and yahoo:
            out["capex"] = -out["capex"]
        if out.get("capex", 0) < 0:
            out.pop("capex")
            out.pop("fcf", None)
        if "ocf" in out and "capex" in out:
            out["fcf"] = out["ocf"] - out["capex"]
        if not shares or not positive(out.get("shares_diluted")):
            out.pop("shares_diluted", None)
        for k in BALANCE + ("buyback", "dividends", "rnd", "sbc", "interest_expense"):
            if out.get(k, 0) < 0:
                out.pop(k)
        out.update(
            compact(
                dict(
                    margin=ratio(out.get("op_income"), out["revenue"]),
                    grossMargin=ratio(out.get("gross_profit"), out["revenue"]),
                    cashMargin=ratio(out.get("fcf"), out["revenue"]),
                    researchPct=ratio(out.get("rnd"), out["revenue"]),
                    investmentPct=ratio(out.get("capex"), out["revenue"]),
                    ocfMargin=ratio(out.get("ocf"), out["revenue"]),
                    perShare=ratio(out["revenue"], out.get("shares_diluted"), 1, 6),
                )
            )
        )
        result.append(out)
    return sorted(result, key=lambda r: r["end"])


def trends(rows):
    for i, row in enumerate(rows):
        matches = [q for q in rows[:i] if 355 <= period_gap(row["end"], q["end"]) <= 375]
        if len(matches) != 1:
            continue
        before = matches[0]
        row["base"] = before["end"]
        for name, key in (
            ("growth", "revenue"),
            ("dilution", "shares_diluted"),
            ("perGrowth", "perShare"),
            ("receivableGrowth", "receivables"),
            ("inventoryGrowth", "inventory"),
        ):
            if (v := growth(row.get(key), before.get(key))) is not None:
                row[name] = v
        for name, key in (
            ("marginDelta", "margin"),
            ("cashDelta", "fcf"),
            ("capexDelta", "capex"),
            ("grossDelta", "grossMargin"),
            ("researchDelta", "researchPct"),
            ("cashRateDelta", "ocfMargin"),
        ):
            if key in row and key in before:
                row[name] = round(row[key] - before[key], 2)
        if i and "growth" in row and "growth" in rows[i - 1] and consecutive(rows[i - 1 : i + 1], 2):
            row["acceleration"] = round(row["growth"] - rows[i - 1]["growth"], 2)


def capital(years):
    if not consecutive(years[-3:], 3, 350, 380):
        return {}
    span = years[-3:]
    out = compact(
        {k: sum_known(span, k) for k in ("ocf", "capex", "fcf", "sbc", "buyback", "dividends", "revenue")}
    )
    out.update(start=span[0]["end"], end=span[-1]["end"])
    if {"fcf", "buyback", "dividends"} <= out.keys():
        out["remaining"] = out["fcf"] - out["buyback"] - out["dividends"]
    for name, key in (("growth", "revenue"), ("dilution", "shares_diluted"), ("perGrowth", "perShare")):
        if (v := growth(span[-1].get(key), span[0].get(key))) is not None:
            out[name] = v
    return out


def operating_comparison(qs):
    """Compare the same quarter one year apart. Never equate sales with orders."""
    last = qs[-1]
    base = next((q for q in qs if q["end"] == last.get("base")), None)
    if not base:
        return {}

    # Stock-to-flow days use both opening and closing balances. If one is
    # absent or an interval crosses a gap, leave the estimate out.
    def snapshot(q):
        out = {
            k: q[k] for k in ("grossMargin", "margin", "ocfMargin", "investmentPct", "researchPct") if k in q
        }
        i = qs.index(q)
        if not i or not consecutive(qs[i - 1 : i + 1], 2):
            return out
        before = qs[i - 1]
        days = period_gap(q["end"], before["end"])
        cost = q["revenue"] - q["gross_profit"] if "gross_profit" in q else None
        for field, key, flow in (
            ("receivables", "collection", q["revenue"]),
            ("inventory", "inventoryDays", cost),
        ):
            if field in before and field in q and positive(flow):
                out[key] = ratio((before[field] + q[field]) / 2, flow, days, 1)
        return out

    past, current = snapshot(base), snapshot(last)
    pairs = [
        dict(key=k, prior=past[k], current=v, change=round(v - past[k], 2))
        for k, v in current.items()
        if k in past
    ]
    return dict(base=base["end"], end=last["end"], rows=pairs) if pairs else {}


def financial_picture(qs, years, today):
    trends(qs)
    trends(years)
    out = dict(years=years[-10:], quarters=qs[-20:], capital=capital(years))
    if not qs:
        return out
    last = qs[-1]
    out["end"] = last["end"]
    out["efficiency"] = operating_comparison(qs)
    out["aged"] = not recent(last["end"], today, 150)
    if len(qs) >= 2 and consecutive(qs[-2:], 2):
        last.update(compact(dict(sequential=growth(last["revenue"], qs[-2]["revenue"]))))
    streak = 0
    for i in range(len(qs) - 1, -1, -1):
        if qs[i].get("growth", 0) <= 0 or (i < len(qs) - 1 and not consecutive(qs[i : i + 2], 2)):
            break
        streak += 1
    if "growth" in last:
        out["growthStreak"] = streak
    out.update(
        compact(
            dict(
                currentRatio=ratio(last.get("current_assets"), last.get("current_liabilities"), 1),
                sbcPct=ratio(last.get("sbc"), last["revenue"]),
                capexPct=ratio(last.get("capex"), last["revenue"]),
                rndPct=ratio(last.get("rnd"), last["revenue"]),
            )
        )
    )
    if "cash" in last and "debt" in last:
        out["cashLessDebt"] = last["cash"] - last["debt"]
    if "cash" in last and "short_investments" in last and "current_assets" in last:
        liquid = last["cash"] + last["short_investments"]
        if liquid <= last["current_assets"]:
            out["liquid"] = liquid
        else:
            out["overlap"] = True
    if "debt_due_1y" in last or "debt_current" in last:
        out["currentDebt"] = last.get("debt_due_1y", last.get("debt_current"))
        if positive(out["currentDebt"]) and "cash" in last:
            out["debtCoverage"] = ratio(last["cash"], out["currentDebt"], 1)
    window = qs[-4:]
    if consecutive(window, 4):
        trailing = compact(
            {
                k: sum_known(window, k)
                for k in ("revenue", "op_income", "net_income", "ocf", "fcf", "capex", "sbc")
            }
        )
        trailing.update(start=window[0]["end"], end=last["end"])
        if trailing.get("fcf", 0) < 0 and "cash" in last and not out["aged"]:
            # Cash only. No short-term investments, new facilities or assumed borrowing.
            out["months"] = round(12 * last["cash"] / abs(trailing["fcf"]), 1)
        if "sbc" in trailing and "fcf" in trailing:
            trailing["afterSbc"] = trailing["fcf"] - trailing["sbc"]
        out["ttm"] = trailing
    return out


def equipment_basis(book, today):
    """The USD mirror omits IREN's hardware. Accept only an independently verified statement.

    An unknown new filing must neither inherit the old adjustment nor present
    its narrower cash-flow amount as total capital expenditure.
    """
    scope = statement_scope
    doc = book.get("doc") or {}
    if (
        book.get("cik") != scope.IREN
        or book.get("currency") != "USD"
        or doc.get("form") != "10-Q"
        or doc.get("acc") != scope.Q1
        or doc.get("date") != scope.COMPARATIVE[0]
        or doc.get("end") != "2026-09-30"
        or not archive_link(scope.IREN, doc["acc"], doc.get("url"))
        or doc["date"] > str(today)
    ):
        return {}
    verified = dict(book)
    observed = set()
    for kind in ("quarterly", "annual"):
        fixed = []
        for row in book.get(kind, []):
            end = row["end"]
            if end > "2026-09-30" or end < "2024-06-30":
                continue
            if kind == "annual":
                if not end.endswith("-06-30"):
                    return {}
                start = f"{int(end[:4]) - 1}-07-01"
            else:
                month = {"03-31": "01", "06-30": "04", "09-30": "07", "12-31": "10"}.get(end[5:])
                if not month:
                    return {}
                start = f"{end[:4]}-{month}-01"
                if end in scope.CONSOLIDATED:
                    if row.get("revenue") != scope.CONSOLIDATED[end][1]:
                        return {}
                    observed.add(end)
            total, hardware, _ = scope.capex(scope.IREN, start, end, row.get("capex"), today)
            x = dict(row)
            # The mirror's debt total includes liabilities outside the
            # borrowing definition of this dashboard. Do not splice them.
            for k in ("capex", "fcf", "debt", "debt_due_1y", "debt_current"):
                x.pop(k, None)
            if total is not None and hardware is not None:
                x["capex"] = total
                if finite(x.get("ocf")):
                    x["fcf"] = x["ocf"] - total
                if kind == "quarterly" and end == doc["end"]:
                    verified["equipment"] = hardware
            fixed.append(x)
        verified[kind] = fixed
    return verified if set(scope.CONSOLIDATED) <= observed else {}


def capital_quality(f, *, special=False):
    """Use one series, a full year of flows and matching opening/closing balances."""
    qs = f.get("quarters", [])[-5:]
    flows = f.get("ttm") or {}
    if not consecutive(qs, 5) or flows.get("end") != qs[-1]["end"] or qs[-1].get("base") != qs[0]["end"]:
        return {}
    start, end = qs[0], qs[-1]
    if not 355 <= period_gap(end["end"], start["end"]) <= 375:
        return {}
    result = {}

    # The sum of liabilities and consolidated equity must reconcile at
    # both dates. A minority interest cannot support a parent P/B or ROE.
    def reconciled(q):
        assets = q.get("total_assets")
        owed = q.get("total_liabilities")
        eq = q.get("equity_total", q.get("equity"))
        return (
            positive(assets)
            and finite(owed)
            and owed >= 0
            and positive(eq)
            and eq <= assets
            and abs(assets - owed - eq) <= assets * 0.001
        )

    if reconciled(start) and reconciled(end):
        assets = (start["total_assets"] + end["total_assets"]) / 2
        result.update(
            assetGrowth=growth(end["total_assets"], start["total_assets"]),
            roa=ratio(flows.get("net_income"), assets),
        )
        if not special:
            result["turnover"] = ratio(flows.get("revenue"), assets, 1)
        if all(
            positive(q.get("equity")) and q.get("equity_total", q["equity"]) == q["equity"]
            for q in (start, end)
        ):
            result.update(
                equity=end["equity"],
                equityPct=ratio(end["equity"], end["total_assets"]),
                roe=ratio(flows.get("net_income"), (start["equity"] + end["equity"]) / 2),
            )
    if not special:
        interest = sum_known(qs[1:], "interest_expense")
        if positive(interest) and finite(flows.get("op_income")):
            result.update(interest=interest, coverage=ratio(flows["op_income"], interest, 1))
        for key in ("cash", "debt"):
            if finite(end.get(key)) and finite(start.get(key)):
                result[key + "Change"] = end[key] - start[key]
        if (
            "cashChange" in result
            and finite(flows.get("ocf"))
            and finite(flows.get("capex"))
            and flows.get("fcf") == flows["ocf"] - flows["capex"]
        ):
            result.update(free=flows["fcf"], other=result["cashChange"] - flows["fcf"])
    result = compact(result)
    return dict(result, start=start["end"], end=end["end"], special=special) if result else {}


def domestic_shares(qs, stock, today):
    """Use the same quarterly KRW series for both observations. Never infer shares from EPS."""
    fund = stock["fund"]
    last = qs[-1]
    peers = [q for q in qs[:-1] if 355 <= period_gap(last["end"], q["end"]) <= 375]
    if len(peers) != 1:
        return "period"
    base = peers[0]
    window = stock.get("splitWindow") or {}
    if (
        not valid_date(window.get("end"), today, 10)
        or not valid_date(window.get("start"), today, 760)
        or period_gap(base["end"], window["start"]) < 105
        or window["end"] < last["end"]
        or type(window.get("tradingDays")) is not int
        or window["tradingDays"] < 250
    ):
        return "split"
    sources = {r["date"]: r for r in fund["quarters"] if r.get("date")}
    pair = []
    for q in (base, last):
        record = sources[q["end"]]
        count, eps, net = (number(record.get(k)) for k in ("avgDiluted", "eps", "commonIncome"))
        if not positive(count) or not eps or not net or count > 1e12:
            return "missing"
        # Allow at most a 0.5% difference. Preferred-share allocations or
        # rounding can explain it, but an unverified denominator cannot be used.
        if abs(count * eps - net) > abs(net) * 0.005:
            return "income"
        pair.append((q, count))
    for q, count in pair:
        q.update(shares_diluted=count, perShare=ratio(q["revenue"], count, 1, 6))
    return "checked"


def financials(item, stock, company, fetched, today):
    """Pick a whole set of homogeneous quarters. Falling back is explicit."""
    feed = item.get("feed") or {}
    docs = feed.get("docs", [])
    mirror = feed.get("backup") or {}
    cik = item.get("cik")
    fund = stock.get("fund") or {}
    unit = "KRW" if item["market"] == "kr" else "USD"
    if item.get("conflict"):
        return {"blocked": "identity"}
    if company and (company.get("cik") != cik or company.get("currency") != unit):
        return {"blocked": "currency" if company.get("cik") == cik else "identity"}
    if not company and fund.get("currency") and fund["currency"] != unit:
        return {"blocked": "currency"}
    direct = company if company and recent(fetched, today, 210) else {}

    def extract(book):
        shares = isinstance(book.get("splits"), list)
        return (
            dated_rows(book.get("quarterly", []), today, "quarter", shares=shares),
            dated_rows(book.get("annual", []), today, "year", shares=shares),
        )

    qs, ys = extract(direct)
    kind, seen = ("sec", fetched) if qs else ("yahoo", fund.get("fetched"))
    link = None
    if (
        mirror
        and mirror.get("cik") == cik
        and recent(mirror.get("checked"), today, 14)
        and mirror["currency"] == unit
    ):
        if cik == statement_scope.IREN:
            mirror = equipment_basis(mirror, today)
        mq, my = extract(mirror)
        if mq and (not qs or mq[-1]["end"] > qs[-1]["end"]):
            qs, ys = mq, my
            kind, seen, link = "public", mirror["checked"], mirror["doc"]
    if (
        not qs
        and fund.get("currency") == unit
        and recent(fund.get("fetched"), today, 14)
        and cik != statement_scope.IREN
    ):
        qs = dated_rows(fund.get("quarters") or [], today, "quarter", yahoo=True)
        if not ys and qs and item["market"] == "kr" and recent(fund.get("annualFetched"), today, 45):
            ys = dated_rows(fund.get("annual") or [], today, "year", yahoo=True)
    # Compare amendments against the quarter we can actually display. When
    # a feed disappears, an older 10-K/A must not invalidate a newer 10-Q.
    candidate = dict(quarters=qs, end=qs[-1]["end"]) if qs else {}
    retained = preserve(item, candidate, docs, today)
    if retained.get("waiting") or retained.get("blocked"):
        return retained
    if not qs and not ys:
        if cautions(docs, "", today):
            return dict(blocked="correction")
        return {}
    if not qs and direct:
        kind, seen = "sec", fetched
    end = (qs or ys)[-1]["end"]
    if cautions(docs, end, today):
        return dict(blocked="correction", end=end)
    if not link and kind == "sec":
        link = next((d for d in docs if d["end"] == end and d["form"] in ("10-Q", "10-K", "20-F")), None)
    basis = None
    if kind == "yahoo" and qs and item["market"] == "kr":
        basis = domestic_shares(qs, stock, today)
    out = financial_picture(qs, ys, today)
    if basis:
        out["shareCheck"] = basis
    out.update(
        kind=kind,
        currency=unit,
        fetched=seen,
        retained=bool(
            seen != str(today)
            or (kind == "sec" and company.get("stale"))
            or (kind == "yahoo" and (fund.get("stale") or stock.get("stale")))
        ),
    )
    if kind == "yahoo" and ys:
        if item["market"] == "kr":
            out.update(yearKind="yahoo", yearFetched=fund.get("annualFetched"))
        else:
            out.update(yearKind="sec", yearFetched=fetched)
    if link and archive_link(cik, link["acc"], link.get("url")):
        out["document"] = link
    if cik == statement_scope.IREN and qs:
        adj = next(
            (x for x in company.get("scopeNotes", []) if x.get("end") == end and x.get("kind") == "quarterly"),
            {},
        )
        hardware = mirror.get("equipment") if kind == "public" else adj.get("hardware")
        if finite(hardware) and finite(qs[-1].get("capex")):
            out["equipment"] = hardware
        elif end >= "2024-06-30" and not finite(qs[-1].get("capex")):
            out["equipmentPending"] = True
    return out


def preserve(item, picture, docs, today):
    """A temporary gap cannot publish an older quarter as a new result."""
    old = (item.get("report") or {}).get("financial") or {}
    end = old.get("end")
    if (
        picture.get("blocked")
        or not old.get("quarters")
        or old.get("blocked")
        or old.get("mismatch")
        or not valid_date(end, today, 365)
        or old["quarters"][-1].get("end") != end
        or old.get("currency") != ("USD" if item["market"] == "us" else "KRW")
        or end <= (picture.get("end") if picture.get("quarters") else "")
        or item.get("conflict")
        or item["market"] == "us"
        and not item.get("cik")
    ):
        return picture
    if cautions(docs, end, today):
        return dict(blocked="correction", end=end)
    return dict(old, retained=True, waiting=True, aged=not recent(end, today, 150))


def valuation(stock, picture, today):
    """Never mix an ADR's quoted currency with another financial currency."""
    fund = stock.get("fund") or {}
    if (
        picture.get("blocked")
        or picture.get("waiting")
        or picture.get("mismatch")
        or not recent(fund.get("fetched"), today, 7)
        or fund.get("currency") != stock.get("currency")
        or not positive(fund.get("market_cap"))
    ):
        return {}
    out = compact({k: number(fund.get(k)) for k in ("market_cap", "per", "forward_per", "psr", "forward_eps")})
    out.update(
        fetched=fund["fetched"],
        currency=fund["currency"],
        retained=bool(stock.get("stale") or fund.get("stale") or fund["fetched"] != str(today)),
    )
    trailing = picture.get("ttm") or {}
    if not picture.get("aged") and not picture.get("newer") and picture.get("currency") == out["currency"]:
        out.update(
            compact(
                dict(
                    cashYield=ratio(trailing.get("fcf"), out["market_cap"]),
                    salesMultiple=ratio(out["market_cap"], trailing.get("revenue"), 1),
                )
            )
        )
    return out
