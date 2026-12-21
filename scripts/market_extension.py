"""Ancillary 2015–2021 closing-price check of the accounting-only signal.

The March 2022 archive cannot reconstruct delisted securities. Every
accounting observation is retained in the denominator, including those
without an unambiguous identity, legacy price history or later filings.
This sample never enters the main screen or the principal return study.
"""

import argparse
import csv
import datetime as dt
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path

from market_business import cohorts, snapshots
from market_outcomes import advance
from market_panel import load
from market_summary import summarize, write
from review_prices import positive

SOURCE = "https://github.com/wumiq/us_stock_eod/tree/9fa99a9b654210ad4a13b05b5d9fe97c8215186c"
CUT = "2022-03-25"


def symbols(panel):
    import duckdb

    rows = (
        duckdb.connect()
        .execute(
            """SELECT adsh, ending, instance, submitted FROM read_parquet(?)
      WHERE submitted<='2022-03-25'""",
            [str(panel)],
        )
        .fetchall()
    )
    codes = {}
    for acc, end, name, submitted in rows:
        match = re.fullmatch(r"([a-z]{1,5})[-_]?(\d{8})(?:[_x-]?10-?[kq])?(?:_htm)?\.xml", name or "", re.I)
        if match:
            try:
                actual = dt.date.fromisoformat(match[2])
            except ValueError:
                continue
            if abs((actual - end).days) <= 7 and actual <= submitted:
                codes[acc] = match[1].upper()
    return codes


def series(directory, t, dates=None):
    path = directory / t[0] / (t + ".csv")
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig") as file:
        for r in csv.DictReader(file):
            day = r["Date"]
            if day > "2022-03-25" or day < "2015-06-10" or dates is not None and day not in dates:
                continue
            if day in out:
                return {}
            try:
                close = float(r["Close"])
                if positive(close) and positive(float(r["Volume"])):
                    out[day] = close
            except (TypeError, ValueError):
                continue
    return out


def confirm(history, symbols, t, start, end):
    # Require two known reports plus a chain over the entire horizon.
    known = [r for r in history if r["filed"] < start]
    if not t or len(known) < 2 or any(symbols.get(r["acc"]) != t for r in known[-2:]):
        return False
    last = identity = known[-1]["filed"]
    for row in history:
        if start <= row["filed"] <= end:
            symbol = symbols.get(row["acc"])
            # Inline XBRL was introduced during this period. Some intervening
            # documents only have a generic accession filename. Require a
            # continuous CIK filing chain and exact matches at both endpoints.
            if (symbol and symbol != t) or row["filed"] > advance(last, 7):
                return False
            last = row["filed"]
            if symbol:
                identity = row["filed"]
    return end <= advance(identity, 7)


def brief(rows):
    totals = summarize(rows)
    return {
        k: totals[k]
        for k in (
            "n",
            "known",
            "issuers",
            "mean",
            "median",
            "excess",
            "tech",
            "loss",
            "half",
            "twice",
            "five",
            "ten",
            "floor",
        )
        if k in totals
    }


def build(panel, enriched, directory):
    codes = symbols(enriched)
    companies = snapshots(load(panel))
    spy, qqq = series(directory, "SPY"), series(directory, "QQQ")
    days = sorted(set(spy) & set(qqq))
    periods = {}
    for year in range(2015, 2021):
        start = days[bisect_left(days, f"{year}-06-11")]
        for n in (1, 3, 5):
            if year + n <= 2021:
                periods[year, n] = (start, days[bisect_left(days, advance(start, n * 12))])
    dates = {d for z in periods.values() for d in z}
    observations = [(y, r, s, h, codes.get(r["acc"])) for y, r, s, h in cohorts(companies) if y < 2021]
    counts = Counter((year, t) for year, _, _, _, t in observations)
    prices = {t: series(directory, t, dates) for t in {v[-1] for v in observations} if t}
    out = defaultdict(list)
    for year, r, s, h, t in observations:
        for years in (1, 3, 5):
            if (year, years) not in periods:
                continue
            start, end = periods[year, years]
            item = dict(
                day=start, r=r, SPY=100 * (spy[end] / spy[start] - 1), QQQ=100 * (qqq[end] / qqq[start] - 1)
            )
            if counts[year, t] != 1 or not confirm(h, codes, t, start, end):
                z = dict(status="identity")
            elif not {start, end} <= prices[t].keys():
                z = dict(status="absent")
            else:
                z = dict(status="close", gain=100 * (prices[t][end] / prices[t][start] - 1))
            out[years].append(dict(item, z=z, turn=s))
    return dict(
        cut=CUT,
        source=SOURCE,
        periods={
            n: dict(
                all=brief(rows),
                early=brief([x for x in rows if x["turn"]]),
                simple=brief([x for x in rows if x["r"]["growth"] >= 15 and x["r"]["prior"] >= 10]),
                status=dict(Counter(x["z"]["status"] for x in rows)),
            )
            for n, rows in out.items()
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "enriched", "directory", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = build(args.panel, args.enriched, args.directory)
    write(args.output, result)
    print(result["periods"][5])
