"""Supplement the reproducible screen with live, explicitly dated evidence.

Reported executive events, performance against guidance and order growth
are not known point-in-time across the historical sample. They never
change the backtested score. All joins require a matching SEC issuer ID.
"""

from collections import defaultdict
from datetime import date

import market_analogs
import market_potential
from market_basis import divide, keep
from market_turns import classify
from review_prices import finite, positive, recent
from watch_sources import ACC


def guidance(row, day):
    checked = {}
    for key, info in (row.get("execution") or {}).items():
        if key not in ("quarter", "year") or not recent(info.get("last"), day, 550):
            continue
        cols = ("above", "inside", "below", "n", "cuts", "missing", "pending", "total")
        if not all(type(info.get(k)) is int and info[k] >= 0 for k in cols):
            continue
        if sum(info[k] for k in ("above", "inside", "below")) != info["n"] or not info["n"]:
            continue
        checked[key] = {k: info[k] for k in (*cols, "last")}
    return checked


def supplement(item, source, themes, day):
    if item["cik"] != source.get("cik") or not recent(source.get("end"), day, 180):
        return {}
    evidence = {"end": source["end"], "acc": source["acc"]}
    mg = source.get("management", {})
    book = source.get("book", {})
    evidence["themes"] = [
        themes[i] for i in source.get("themes", []) if type(i) is int and 0 <= i < len(themes)
    ]
    if goals := guidance(source, day):
        evidence["goals"] = goals
    if mg.get("trades") and recent(mg.get("eventDate"), day, 90):
        evidence.update(
            trades={k: mg["trades"].get(k) for k in ("buy", "sell", "plan")}, tradesDate=mg["eventDate"]
        )
    pay = book.get("pay", {})
    if positive(pay.get("total")) and recent(pay.get("filed"), day, 550) and ACC.fullmatch(pay.get("acc", "")):
        evidence["pay"] = {
            k: pay[k] for k in ("total", "name", "equity", "end", "filed", "acc", "metric") if k in pay
        }
    receipt = book.get("proxyReceipt", {})
    if (
        receipt.get("form") == "DEF 14A"
        and recent(receipt.get("date"), day, 550)
        and ACC.fullmatch(receipt.get("acc", ""))
    ):
        evidence["proxy"] = {k: receipt[k] for k in ("date", "acc")}
    if recent(book.get("tradeDay"), day, 120):
        samples = [
            {k: v[k] for k in ("role", "date", "filed", "value", "code", "mentionsPlan", "acc") if k in v}
            for v in book.get("tradeExamples", [])
            if v["code"] in ("P", "S") and recent(v.get("filed"), day, 150) and ACC.fullmatch(v.get("acc", ""))
        ]
        if samples:
            evidence["tradeExamples"] = samples[:3]
    drivers = book.get("drivers", {})
    if item["acc"] == source["acc"] and recent(drivers.get("filed"), day, 180) and drivers.get("lines"):
        evidence["division"] = dict(
            axis=drivers.get("axis"),
            lines=[
                {k: v[k] for k in ("name", "points", "growth", "weight") if k in v}
                for v in drivers["lines"][:4]
            ],
        )
    obs = [
        o
        for o in source.get("obligations", [])
        if recent(o.get("end"), day, 210)
        and recent(o.get("filed"), day, 210)
        and finite(o.get("rate"))
        and ACC.fullmatch(o.get("acc", ""))
    ]
    if obs:
        last = max(obs, key=lambda x: x["end"])
        evidence["order"] = {
            k: last[k] for k in ("rate", "now", "end", "previous", "filed", "acc", "growth", "gap") if k in last
        }
    return {k: v for k, v in evidence.items() if v}


def annual_capital(item):
    """Comparable annual totals only. Missing buybacks or awards stay missing."""
    data = item.get("years") or []
    if len(data) != 3:
        return {}
    if any(
        not 350 <= (date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days <= 380
        for a, b in zip(data, data[1:])
    ):
        return {}

    def total(i):
        if all(finite(x[i]) for x in data):
            return sum(x[i] for x in data)

    fcf = (total(1) - total(2)) if finite(total(1)) and finite(total(2)) else None
    return keep(
        start=data[0][0],
        end=data[-1][0],
        ocf=total(1),
        capex=total(2),
        fcf=fcf,
        buyback=total(3),
        sbc=total(4),
        dividends=total(5),
        investment=divide(total(2), total(1)),
    )


def attention(row):
    codes = {k for event in row.get("events", []) for k in event["codes"]}
    alerts = sorted(codes & {"4.01", "4.02", "3.01", "2.06", "1.02", "1.03"})
    info = row.get("evidence", {})
    guide = info.get("goals", {}).get("quarter")
    if guide and guide["n"] >= 3 and guide["below"] * 2 >= guide["n"]:
        alerts.append("miss")
    if info.get("order", {}).get("rate", 0) <= -15 and row.get("growth", 0) > 10:
        alerts.append("orders")
    return alerts


def enrich(rows, scan, today):
    source = {r["t"]: r for r in (scan.get("rows") or [])}
    groups = defaultdict(list)
    reference = market_analogs.Reference(market_analogs.load(), str(today))
    for t, r in rows.items():
        if analog := reference.inspect(r, examples=True):
            r["reference"] = analog
        if turn := classify(r):
            r["early"] = turn
        if stage := market_potential.stage(r, r.get("reference", {}).get("scale")):
            r["step"] = stage
        if info := supplement(r, source.get(t, {}), scan.get("themes", []), today):
            r["evidence"] = info
        if warnings := attention(r):
            r["attention"] = warnings
        if cap := annual_capital(r):
            r["capital"] = cap
        if "wait" not in r:
            for i in (2, 3, 4):
                groups[r["family"], r["sic"][:i]].append(r)
    for r in rows.values():
        code = r.get("peer", {}).get("code", "")
        if code.isdigit():
            r["comparables"] = [
                p["t"]
                for p in sorted(groups[r["family"], code], key=lambda p: (abs(p["cap"] - r["cap"]), p["t"]))
                if p["t"] != r["t"]
            ][:5]
    return {
        k: {a: v[a] for a in ("n", "total", "positive", "ahead", "rate", "sales", "start", "end") if a in v}
        for k, v in (scan.get("demand", {}).get("groups") or {}).items()
        if recent(v.get("end"), today, 180) and v.get("n", 0) >= 5
    }
