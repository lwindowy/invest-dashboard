"""Bounded, read-only quote coverage for the research queue. Never changes screen membership."""
import datetime as dt
import json
import math
import re
import time
from collections import defaultdict
from itertools import zip_longest
from pathlib import Path
from zoneinfo import ZoneInfo

SYMBOL = re.compile(r"[A-Z][A-Z0-9-]{0,9}")
BATCH = 24
GROUPS = json.loads((Path(__file__).resolve().parents[1] / "config/review_groups.json").read_text(encoding="utf-8"))
TARGETS = {t: g for g in GROUPS for t in g["targets"]}


def recent(date, today, days=7):
    try:
        return 0 <= (today - dt.date.fromisoformat(date)).days <= days
    except (ValueError, TypeError):
        return False


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def positive(value):
    return finite(value) and value > 0


def issuers(universe, mapping, today, *, filing_days=7):
    """Use a recent, unambiguous ticker/CIK pair. Do not infer an issuer from an accession prefix."""
    known, filings, sp = defaultdict(set), defaultdict(list), {}
    if recent(universe.get("fetched"), today, filing_days):
        for row in universe.get("rows", []):
            known[row["t"]].add(row["cik"])
            filings[row["t"]].append(row)
    if recent((mapping.get("universe") or {}).get("fetched"), today):
        for row in mapping["universe"]["rows"]:
            if row.get("cik"):
                known[row["t"]].add(row["cik"])
                sp[row["t"]] = row.get("i")
    ids = {}
    for t, numbers in known.items():
        if len(numbers) != 1 or not isinstance(t, str) or not SYMBOL.fullmatch(t):
            continue
        cik = next(iter(numbers))
        if type(cik) is int and cik > 0:
            ids[t] = cik
    return ids, {t: r[0] for t, r in filings.items() if len(r) == 1 and t in ids}, sp


def matches(entry, filing):
    return (filing is not None and entry.get("ticker") == filing["t"] and entry.get("acc") == filing["acc"]
            and entry.get("cik", filing["cik"]) == filing["cik"]
            and entry.get("end", filing["end"]) == filing["end"])


def comparison(ticker, ids, filings, sp, sic):
    """Choose the group without looking at multiples or availability of quotes."""
    group = TARGETS.get(ticker)
    if group and group["members"][ticker] == ids[ticker]:
        label = group["name"]
        basis = "사업 분야"
        symbols = [t for t, cik in group["members"].items() if ids.get(t) == cik]
    elif sp.get(ticker):
        label = sp[ticker]
        basis = "S&P 500 세부 업종"
        symbols = sorted(t for t in ids if sp.get(t) == label)
    else:
        code = sic.get(str(ids[ticker]))
        if not code or code == "0000":
            return dict(group=None, basis=None, peers=[])
        label = "SIC " + code
        basis = "SEC 업종"
        symbols = sorted(t for t in filings if sic.get(str(ids[t])) == code)
    seen = {ids[ticker]}
    peers = []
    for t in symbols:
        if ids[t] not in seen:
            peers.append(t)
            seen.add(ids[t])
    if len(peers) > 8:
        # A large industry is narrowed using revenue, never using the resulting valuation.
        sales = filings[ticker]["sales"]
        peers = sorted((t for t in peers if t in filings),
                       key=lambda t: (abs(filings[t]["sales"] - sales), t))[:8]
        basis += " · 분기 매출 근접순 최대 8곳"
    return dict(group=label, basis=basis, peers=peers)


def valid(row, today):
    return bool(row and not row.get("stale") and recent(row.get("asof"), today) and positive(row.get("price")))


def quote(ticker, cik, row, today, source):
    if not valid(row, today):
        return None
    out = dict(ticker=ticker, cik=cik, asof=row["asof"], price=row["price"], source=source)
    for key in ("fpe", "ps", "fcf_yield", "market_cap", "pe"):
        if finite(row.get(key)):
            out[key] = row[key]
    return out


def from_info(t, cik, info, today):
    if (info.get("symbol") != t or info.get("currency") != "USD"
            or not positive(info.get("regularMarketTime"))):
        return None
    date = dt.datetime.fromtimestamp(info["regularMarketTime"], ZoneInfo("America/New_York")).date()
    row = dict(asof=str(date), price=info.get("regularMarketPrice"), fpe=info.get("forwardPE"),
               ps=info.get("priceToSalesTrailing12Months"), pe=info.get("trailingPE"), market_cap=info.get("marketCap"))
    cap, cash = info.get("marketCap"), info.get("freeCashflow")
    if info.get("financialCurrency") == "USD" and positive(cap) and finite(cash):
        row["fcf_yield"] = 100 * cash / cap
    return quote(t, cik, row, today, "종목 요약")


def samples(data, universe, mapping, today):
    ids, filings, sp = issuers(universe, mapping, today)
    sic = universe.get("sic", {}) if universe.get("sicQuarter") == universe.get("quarter") else {}
    review = data.get("dailyReview", {})
    records = {}
    for entry in review.get("queue", []) + review.get("conditional", []):
        t = entry["ticker"]
        f = filings.get(t)
        if t in records or not matches(entry, f) or not recent(f["end"], today, 150):
            continue
        group = comparison(t, ids, filings, sp, sic)
        records[t] = dict(cik=f["cik"], end=f["end"], acc=f["acc"],
                          peerIds={x: ids[x] for x in group["peers"]}, **group)
    return ids, records


def build(data, universe, mapping, screen, previous, today, client):
    ids, groups = samples(data, universe, mapping, today)
    candidates = list(groups)
    peers = zip_longest(*(g["peers"] for g in groups.values()))
    symbols = list(dict.fromkeys(candidates + [t for batch in peers for t in batch if t]))
    screener = {r["ticker"]: r for r in screen.get("rows", [])} if not screen.get("stale") else {}
    last = previous.get("reviewPrices") or {}
    day = str(today)
    attempts = last.get("attempts", {}) if last.get("day") == day else {}
    pending, rows, counts, history = [], {}, {}, {}
    for t in symbols:
        cik = ids[t]
        old = last.get("quotes", {}).get(t) or {}
        if old.get("ticker") != t or old.get("cik") != cik:
            old = {}
        if old and positive(old.get("price")) and recent(old.get("asof"), today):
            history[t] = old
        current = quote(t, cik, screener.get(t), today, "스크리너")
        if current and current["asof"] >= history.get(t, {}).get("asof", ""):
            rows[t] = current
            continue
        if valid(old, today) and old.get("checked") == day:
            rows[t] = old
            continue
        counts[t] = attempts.get(t, 0)
        if counts[t] < 2:
            pending.append(t)

    # Process untried names first. Existing Yahoo responses never cost a second network request.
    started = time.monotonic()
    calls = 0
    cache = getattr(client, "cache", {})
    for t in sorted(pending, key=lambda k: (k not in cache, counts[k])):
        if t not in cache:
            if (client.stopped or calls >= BATCH or time.monotonic() - started >= 35):
                break
            calls += 1
        counts[t] += 1
        try:
            item = from_info(t, ids[t], client.info(t), today)
            if item and item["asof"] >= history.get(t, {}).get("asof", ""):
                rows[t] = dict(item, checked=day)
        except Exception:
            continue

    for t in symbols:
        if t not in rows and not mapping.get("stale"):
            px = mapping.get("closes", {}).get(t)
            if px and px.get("cik") == ids[t] and px.get("asof", "") >= history.get(t, {}).get("asof", ""):
                q = quote(t, ids[t], px, today, "S&P 500 일봉")
                if q:
                    rows[t] = q
        if t not in rows and t in history:
            rows[t] = dict(history[t], stale=True)
    # A historical map has only a market cap and a batch date. It is never an individual quote.
    if not mapping.get("stale") and recent(mapping.get("asof"), today):
        listed = {r["t"]: r.get("cik") for r in (mapping.get("universe") or {}).get("rows", [])}
        for row in mapping.get("rows", []):
            if len(row) >= 5 and row[0] in groups and listed.get(row[0]) == ids[row[0]] and positive(row[4]):
                groups[row[0]]["market"] = dict(cap=row[4], asof=mapping["asof"])
    return dict(day=day, targets=groups, quotes=rows, attempts=counts, requested=calls,
                stopped=client.stopped if pending else None)
