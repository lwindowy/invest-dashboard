"""Dated price cross-sections. Freeze the directory before inspecting outcomes.

This is a sensitivity check, not a trading backtest. The equity value proxy uses
basic weighted shares. A split after the report or several classes may distort it.
"""
import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from statistics import median
from zoneinfo import ZoneInfo

import emerging
from trailing_value import relative, value_clue

ASOF = dt.date(2024, 12, 3)
PRICE = dt.date(2024, 12, 6)
DIRECTORY = "https://github.com/YevhenChementsov/node-update_frequency-test/blob/362a776919886ca9c250e8d5db02dc9150831762/downloads/company_tickers_exchange.json"
DAILY = "https://github.com/thecaliskan/stock-data/blob/3488ce2b766ec9611cf9e0b9273ac7f9cd56c131/stock/2024-12-06.json"


def identifiers(rows):
    listed = [(cik, t) for cik, _, t, market in rows if market in ("Nasdaq", "NYSE", "CBOE", "TXSE")]
    issuers = Counter(cik for cik, _ in listed)
    codes = Counter(t for _, t in listed)
    return {cik: t for cik, t in listed if issuers[cik] == 1 and codes[t] == 1 and re.fullmatch("[A-Z]{1,5}", t)}


def closes(data, price_date=PRICE):
    if data.get("status") != "OK" or data.get("resultsCount") != len(data["results"]):
        raise ValueError("Incomplete daily file")
    counts = Counter(x["T"] for x in data["results"])
    result = {}
    for x in data["results"]:
        if dt.datetime.fromtimestamp(x["t"] / 1000, ZoneInfo("America/New_York")).date() != price_date:
            raise ValueError("Check trading date")
        if counts[x["T"]] == 1 and math.isfinite(x["c"]) and x["c"] > 0:
            result[x["T"]] = x["c"]
    return result


def screen(rows, ids, prices, asof=ASOF, price_date=PRICE, instances=None):
    """Use reports available by the first Tuesday, prices from the next Friday."""
    if price_date != asof + dt.timedelta(days=3) or asof.weekday() != 1 or asof.day > 7:
        raise ValueError("expected first Tuesday and following Friday")
    stop = (asof.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    start = stop
    for _ in range(3):
        start = (start - dt.timedelta(days=1)).replace(day=1)
    universe, sector = {}, defaultdict(list)
    windows = [r for r in rows if r["filed"] <= asof and start <= r["end"] < stop
               and r["cik"] in ids and r["sales"] > 0]
    counts = Counter(r["cik"] for r in windows)
    for r in windows:
        if counts[r["cik"]] != 1:
            continue
        t = ids[r["cik"]]
        if instances is not None and instances.get((r["cik"], r["acc"], r["end"])) != t:
            continue
        sector[r["sic"]].append(t)
        x = {}
        if (t in prices and (r.get("shares") or 0) > 0 and (r.get("ttmRevenue") or 0) > 0):
            cap = prices[t] * r["shares"]
            x = dict(asof=str(price_date), ps=round(cap / r["ttmRevenue"], 3))
            if emerging.finite(r["ttmOp"]):
                x["margin"] = 100 * r["ttmOp"] / r["ttmRevenue"]
            if emerging.finite(r["ttmFCF"]):
                x["cashYield"] = round(100 * r["ttmFCF"] / cap, 3)
                if emerging.finite(r["ttmSbc"]) and r["ttmSbc"] >= 0:
                    x["ownerYield"] = round(100 * (r["ttmFCF"]-r["ttmSbc"]) / cap, 3)
        universe[t] = dict(cik=r["cik"], end=str(r["end"]), row=r, industry=r["sic"],
                           t=t, signal=r["signal"], book={"ttm": x})
    for t, entry in universe.items():
        row = entry["row"]
        symbols = [s for s in sector[row["sic"]] if s != t]
        peers = sorted(symbols, key=lambda p: (abs(universe[p]["row"]["sales"] - row["sales"]), p))[:8]
        basis = relative(entry, peers, universe)
        entry["basis"] = basis
        x = entry["book"]["ttm"]
        entry["clue"] = value_clue(row["signal"], row["clear"], x, basis)
        entry["priced"] = (all(emerging.finite(x.get(k)) for k in ("margin", "ps", "cashYield", "ownerYield"))
                           and "ps" in basis and "cashYield" in basis)
    return list(universe.values())


def experiment(rows, directory, quote_file, outcome):
    listed = json.loads(directory.read_text(encoding="utf-8"))
    if listed["fields"] != ["cik", "name", "ticker", "exchange"]:
        raise ValueError("Check directory layout")
    ids = identifiers(listed["data"])
    prices = closes(json.loads(quote_file.read_text(encoding="utf-8")))
    universe = screen(rows, ids, prices)
    history = defaultdict(list)
    for r in rows:
        history[r["cik"]].append(r)
    detected = [r for r in universe if r["signal"]]
    quality = [r for r in detected if r["row"]["clear"] == 8]
    priced = [r for r in quality if r["priced"]]
    candidates = [r for r in priced if r["clue"]]
    other = [r for r in priced if not r["clue"]]

    def stats(items):
        observed = [outcome(r["row"], history, 1) for r in items]
        usable = [x for x in observed if x]
        return dict(n=len(items), known=len(usable), success=sum(x["success"] for x in usable),
                    decline=sum(x["decline"] for x in usable),
                    growth=round(median(o["rate"] for o in usable), 2) if usable else None)
    details = []
    for r in candidates:
        x = r["book"]["ttm"]
        details.append(dict(t=r["t"], cik=r["cik"], end=r["end"], acc=r["row"]["acc"], filed=r["row"]["filed"],
                            annualAcc=r["row"]["annualAcc"], asof=PRICE, price=prices[r["t"]],
                            shares=r["row"]["shares"], sales=r["row"]["ttmRevenue"], ps=x["ps"],
                            fcf=x["cashYield"], owner=x["ownerYield"], relative=r["basis"], clue=r["clue"],
                            after=outcome(r["row"], history, 1)))
    return dict(asof=ASOF, quote=PRICE, directory=DIRECTORY, prices=DAILY, eligible=len(ids),
                population=len(universe), signals=len(detected), clear=len(quality), priced=len(priced),
                withPrice=stats(candidates), controls=stats(other), details=details)


EARLY = "https://github.com/khalidelassaad/sec-jupyter/blob/7b787b1506a1145c20f829a4a3cc7d249acdeaba/company_tickers.json"
EARLY_HASH = "5b652f8cd570b1bc95e4a8b7a44880644cfd0f57f75cfb7e258431938a21f89b"
LATER_HASH = "bcb86ef90b5eded21cc28984ade7f4d5930a39f01c23a312ab847a137ccd7f22"


def instances(folder):
    """Confirm an already-known ticker against the exact SEC 10-Q's XBRL filename.

    No fuzzy match, successor, current ticker mapping or backfill from later reports.
    """
    result = {}
    for f in sorted(folder.glob("202[3-6]q?.tsv.gz")):
        with gzip.open(f, "rt", encoding="utf-8", newline="") as stream:
            for r in csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE):
                match = re.fullmatch(r"([a-z]{1,5})-(\d{8})_htm\.xml", r["instance"], re.I)
                if r["form"] == "10-Q" and match and r["period"] == match[2]:
                    k = (int(r["cik"]), r["adsh"], dt.datetime.strptime(r["period"], "%Y%m%d").date())
                    if k in result:
                        raise ValueError("duplicate SEC filing")
                    result[k] = match[1].upper()
    return result


def freeze(early, later):
    """Whitelist the actual files, never read a current or retrospectively corrected directory."""
    one, two = early.read_bytes(), later.read_bytes()
    if hashlib.sha256(one).hexdigest() != EARLY_HASH or hashlib.sha256(two).hexdigest() != LATER_HASH:
        raise ValueError("expected March 2023 and December 2024 directory snapshots")
    # No exchange filter for either list because the first snapshot has no exchange field.
    def unique(entries):
        ids, symbols = (Counter(x[i] for x in entries) for i in (0, 1))
        return {cik: t for cik, t in entries if ids[cik] == symbols[t] == 1 and re.fullmatch("[A-Z]{1,5}", t)}
    return (unique([(x["cik_str"], x["ticker"]) for x in json.loads(one).values()]),
            unique([(x[0], x[2]) for x in json.loads(two)["data"]]))


def summary(rows):
    known = [x["after"] for x in rows if x.get("after")]
    return dict(total=len(rows), known=len(known), success=sum(y["success"] for y in known),
                declines=sum(y["decline"] for y in known),
                growth=round(median(y["rate"] for y in known), 2) if known else None)


def market_outcome(check, source, reports, verified, prices):
    """Compare 52-week price moves only *after* selections have been frozen.

    As-stored closing prices are not a total return series. Require a same-CIK,
    same-symbol 10-Q with unchanged comparative basic shares. Do not infer
    successor tickers, splits, delisting returns, cash takeovers or dividends.
    """
    ticker, start = check["t"], check["quote"]
    finish = start + dt.timedelta(weeks=52)
    p, q = prices[start], prices[finish]
    if "SPY" not in p or "SPY" not in q or ticker not in p:
        raise ValueError("missing starting quote or index proxy")
    spy = 100 * (q["SPY"] / p["SPY"] - 1)
    base = dict(end=finish, startPrice=p[ticker], startSPY=p["SPY"], endSPY=q["SPY"], spy=round(spy, 2))
    follow = check["after"]
    if not follow or not start < follow["filed"] <= finish:
        return dict(base, missing="filing")
    report = reports[follow["acc"]]
    if (report["cik"] != source["cik"] or report["filed"] != follow["filed"]
            or verified.get((report["cik"], report["acc"], report["end"])) != ticker):
        return dict(base, missing="identity")
    if not (source["shares"] > 0 and source["shares"] == report.get("previousShares")):
        return dict(base, missing="basis")
    if ticker not in q:
        return dict(base, missing="close")
    change = 100 * (q[ticker] / p[ticker] - 1)
    return dict(base, endPrice=q[ticker], gain=round(change, 2), excess=round(change - spy, 2),
                beats=change > spy, loss=change < 0)


def market_summary(items):
    tracked = [x["market"] for x in items if "gain" in x["market"]]
    missing = Counter(x["market"]["missing"] for x in items if "missing" in x["market"])
    return dict(total=len(items), known=len(tracked), missing=dict(missing),
                beats=sum(x["beats"] for x in tracked), losses=sum(x["loss"] for x in tracked),
                median=round(median(x["gain"] for x in tracked), 2) if tracked else None,
                excess=round(median(x["excess"] for x in tracked), 2) if tracked else None)


def markets(rows, firsts):
    """Pre-specified controls on the very same dates, including unobserved follow-ups."""
    dates = {r["quote"] for r in rows if r["clue"]}
    return dict(passing=market_summary([r for r in rows if r["clue"]]),
                other=market_summary([r for r in rows if not r["clue"]]),
                sameDate=market_summary([r for r in rows if not r["clue"] and r["quote"] in dates]),
                firstPassing=market_summary([r for r in firsts if r["clue"]]),
                firstOther=market_summary([r for r in firsts if not r["clue"]]))


def rolling(rows, directory, original, sub, prices, outcome):
    """Quarterly periods up to 2025-04, with at least 150 days for the one-year report.

    All points are selected without reading follow-up results. Include all qualified issuers
    that could be fully priced, on both sides of the value threshold.
    """
    early, later = freeze(original, directory)
    verified = instances(sub)
    history = defaultdict(list)
    for r in rows:
        history[r["cik"]].append(r)
    market = {}

    def quotes(date):
        if date not in market:
            data = json.loads((prices / f"thecaliskan-{date}.json").read_text(encoding="utf-8"))
            if data.get("adjusted") is not True:
                raise ValueError("daily series flag differs from original files")
            market[date] = closes(data, date)
        return market[date]

    batches, checks = [], []
    for i in range(9):
        year, month = divmod(5 + 3 * i, 12)
        first = dt.date(2023 + year, month + 1, 1)
        asof = first + dt.timedelta(days=(1-first.weekday()) % 7)
        quote = asof + dt.timedelta(days=3)
        ids = later if asof >= ASOF else early
        records = screen(rows, ids, quotes(quote), asof, quote, verified)
        if not records:
            raise ValueError(f"missing filing period {asof}")
        signals = [r for r in records if r["signal"]]
        clear = [r for r in signals if r["row"]["clear"] == 8]
        priced = [r for r in clear if r["priced"]]
        batches.append(dict(asof=asof, quote=quote, population=len(records), signals=len(signals),
                            clear=len(clear), priced=len(priced), passing=sum(bool(r["clue"]) for r in priced)))
        for r in sorted(priced, key=lambda x: x["cik"]):
            f, x, v = r["row"], r["book"]["ttm"], r["basis"]
            profits = v["profitable"]
            strict = (value_clue(r["signal"], f["clear"], x, profits) or "below"
                      if "ps" in profits and "cashYield" in profits else None)
            checks.append(dict(cik=r["cik"], t=r["t"], asof=asof, quote=quote, end=r["end"], filed=f["filed"],
                               acc=f["acc"], annual=f["annualAcc"], ps=x["ps"], cash=x["cashYield"],
                               owner=x["ownerYield"], peerPS=v["ps"]["median"], peerCash=v["cashYield"]["median"],
                               gap=v["ps"]["gap"], peers=v["peers"], clue=r["clue"],
                               profitable=profits["peers"], strict=strict))
    lookup = {r["acc"]: r for r in rows}
    firsts = {}
    for x in checks:
        source = lookup[x["acc"]]
        x["after"] = outcome(source, history, 1)
        quotes(x["quote"] + dt.timedelta(weeks=52))
        x["market"] = market_outcome(x, source, lookup, verified, market)
        firsts.setdefault(x["cik"], x)

    def groups(records):
        return dict(passing=summary([x for x in records if x["clue"]]),
                    other=summary([x for x in records if not x["clue"]]),
                    stable=summary([x for x in records if x["clue"] == "stable"]))
    return dict(early=EARLY, later=DIRECTORY, prices=DAILY.rsplit("/", 1)[0].replace("/blob/", "/tree/"),
                periods=batches, rows=checks, first=groups(firsts.values()), all=groups(checks),
                markets=markets(checks, firsts.values()),
                profitable=groups([dict(x, clue=x["strict"] if x["strict"] != "below" else None)
                                   for x in checks if x["strict"]]))
