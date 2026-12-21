"""Supplement the reproducible screen with live, explicitly dated evidence.

Reported executive events, performance against guidance and order growth
are not known point-in-time across the historical sample. They never
change the backtested score. All joins require a matching SEC issuer ID.
"""

from collections import defaultdict
from datetime import date

import market_analogs
import market_potential
import market_recovery
from market_basis import divide, keep
from market_turns import classify
from review_prices import finite, positive, recent
from watch_sources import ACC


def reconcile(facts, scan, previous=None):
    """Block scope disagreements on the identical issuer, period and accession.

    A total and a segment may both be valid observations. Never choose the
    higher growth rate. One missing source cannot clear an unresolved warning
    about the same filing or let a questionable figure enter a peer multiple.
    """
    linked = {r["t"]: r for r in scan.get("rows", [])}
    prior = (previous or {}).get("rows", {})
    result = {}
    for t, raw in facts.items():
        row = result[t] = dict(raw)
        if row["family"] != "business":
            continue
        other = linked.get(t, {})
        stored = prior.get(t, {})

        def same(r):
            return all(row.get(k) and r.get(k) == row[k] for k in ("cik", "acc", "end"))

        differences = dict(stored.get("discrepancy", {})) if same(stored) else {}
        if same(other):
            trailing = (other.get("book") or {}).get("ttm") or {}
            comparisons = dict(
                quarter=other.get("sales"),
                base=other.get("base"),
                sales=trailing.get("revenue"),
                op=trailing.get("op_income"),
                net=trailing.get("net_income"),
                ocf=trailing.get("ocf"),
                capex=trailing.get("capex"),
                fcf=trailing.get("fcf"),
            )
            for key, observed in comparisons.items():
                value = raw.get(key)
                if not finite(observed) or not finite(value):
                    continue
                if abs(value - observed) > max(1_000_000, 0.025 * max(abs(value), abs(observed))):
                    differences[key] = observed
                else:
                    differences.pop(key, None)
        if differences:
            row["discrepancy"] = differences
    return result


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
    funds = row.get("funding", {})
    if funds.get("base", 0) < 0:
        alerts.append("shortfall")
    if row.get("equipmentPending"):
        alerts.append("scope")
    if row.get("discrepancy"):
        alerts.append("discrepancy")
    return alerts


def enrich(rows, scan, today):
    source = {r["t"]: r for r in (scan.get("rows") or [])}
    groups = defaultdict(list)
    reference = market_analogs.Reference(market_analogs.load(), str(today))
    for t, r in rows.items():
        if not r.get("discrepancy") and (analog := reference.inspect(r, examples=True)):
            r["reference"] = analog
        if not r.get("discrepancy") and not r.get("partial") and (turn := classify(r)):
            r["early"] = turn
        if stage := market_potential.stage(r, r.get("reference", {}).get("scale")):
            r["step"] = stage
        if info := supplement(r, source.get(t, {}), scan.get("themes", []), today):
            r["evidence"] = info
        if warnings := attention(r):
            r["attention"] = warnings
        if profile := market_recovery.profile(r):
            r["recovery"] = profile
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
