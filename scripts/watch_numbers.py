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
        for k in BALANCE + ("buyback", "dividends", "rnd", "sbc"):
            if out.get(k, 0) < 0:
                out.pop(k)
        out.update(
            compact(
                dict(
                    margin=ratio(out.get("op_income"), out["revenue"]),
                    cashMargin=ratio(out.get("fcf"), out["revenue"]),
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
        for name, key in (("marginDelta", "margin"), ("cashDelta", "fcf"), ("capexDelta", "capex")):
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


def financial_picture(qs, years, today):
    trends(qs)
    trends(years)
    out = dict(years=years[-10:], quarters=qs[-20:], capital=capital(years))
    if not qs:
        return out
    last = qs[-1]
    out["end"] = last["end"]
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
    if "cash" in last and "short_investments" in last:
        out["liquid"] = last["cash"] + last["short_investments"]
    if "debt_due_1y" in last or "debt_current" in last:
        out["currentDebt"] = last.get("debt_due_1y", last.get("debt_current"))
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
        and cik != statement_scope.IREN
    ):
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
    if not qs and not ys:
        if cautions(docs, "", today):
            return dict(blocked="correction")
        return {}
    if not qs:
        kind, seen = "sec", fetched
    end = (qs or ys)[-1]["end"]
    if cautions(docs, end, today):
        return dict(blocked="correction", end=end)
    if not link and kind == "sec":
        link = next((d for d in docs if d["end"] == end and d["form"] in ("10-Q", "10-K", "20-F")), None)
    out = financial_picture(qs, ys, today)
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
        out.update(yearKind="sec", yearFetched=fetched)
    if link and archive_link(cik, link["acc"], link.get("url")):
        out["document"] = link
    return out


def valuation(stock, picture, today):
    """Never mix an ADR's quoted currency with another financial currency."""
    fund = stock.get("fund") or {}
    if (
        picture.get("blocked")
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
