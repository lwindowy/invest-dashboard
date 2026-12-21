"""Alternative marks for missing observations, never an input to the screen.

The original return, denominator, flags and quarterly account are immutable.
A change of ticker or receipt of consideration requires more than one price.
See docs/market-validation.md for the limits of each separate assumption.
"""

import argparse
import csv
import json
import re
from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median

import market_outcomes as outcomes
import market_panel
import market_units
import numpy as np
from market_five import Joined
from market_prices import Market
from market_summary import write
from review_prices import positive

# Link the buyer named in a fixed common-stock package to a dated SEC identity.
# The name and the matching filings are both required. A price is not a match.
BUYERS = {
    "VICI": ("VICI", 1705696),
    "Chevron": ("CVX", 93410),
    "Columbia Banking System": ("COLB", 887343),
    "EQT": ("EQT", 33213),
    "Entegris": ("ENTG", 1101302),
    "NYCB": ("NYCB", 910073),
    "Smucker": ("SJM", 91419),
    "Patterson-UTI": ("PTEN", 889900),
    "Extra Space Storage": ("EXR", 1289490),
    "DNOW": ("DNOW", 1599617),
}
MIX = re.compile(
    r"(?:\$([0-9]+(?:\.[0-9]+)?) in cash (?:plus|and) )?([0-9]+(?:\.[0-9]+)?) shares of (.+) common stock"
)
LIMIT = 20


def package(row):
    m = MIX.fullmatch(row["terms"])
    if not m or m[3] not in BUYERS or not row["closed"] or not row["announced"]:
        return None
    t, c = BUYERS[m[3]]
    if row["payment"] != ("cash_and_stock" if m[1] else "stock") or row["announced"] > row["closed"]:
        return None
    cash, ratio = float(m[1] or "0"), float(m[2])
    if (
        not positive(ratio)
        or (m[1] and not positive(cash))
        or abs((date.fromisoformat(row["form25_date"]) - date.fromisoformat(row["closed"])).days) > 14
    ):
        return None
    return dict(
        kind="exchange",
        other=t,
        issuer=c,
        cash=cash,
        ratio=ratio,
        day=row["closed"],
        notice=row["form25_url"],
        name=m[3],
    )


def packages(path):
    valid = outcomes.settlements(path)
    results = {}
    with path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if not r["cik"].isdigit():
                continue
            key = (r["symbol"], int(r["cik"]))
            event = valid.get(key, {})
            if event.get("url") == r["form25_url"] and event.get("kind") == "terms" and (item := package(r)):
                results[key] = item
    return results


def between(a, b, days=180):
    return a <= b and date.fromisoformat(b) - date.fromisoformat(a) <= timedelta(days=days)


def comparable(values):
    if not len(values) or not np.all(np.isfinite(values) & (values > 0)):
        return False
    ratios = values[1:] / values[:-1]
    return bool(np.all((ratios >= 0.56) & (ratios <= 1.8)))


def switch_day(days, original, alternate, after, before):
    """Only one exact transition, no interpolation and no reuse of an old code."""
    a = max(LIMIT, bisect_left(days, str(date.fromisoformat(after) - timedelta(days=7))))
    b = min(len(days) - LIMIT + 1, bisect_right(days, before))
    dates = []
    for i in range(a, b):
        if not (original[i - 1] > 0 and alternate[i] > 0):
            continue
        if not (
            np.all(original[i - LIMIT : i] > 0)
            and np.all(alternate[i : i + LIMIT] > 0)
            and np.all(original[i : i + LIMIT] == 0)
            and np.all(alternate[i - LIMIT : i] == 0)
        ):
            continue
        if abs(alternate[i] / original[i - 1] - 1) <= 0.20:
            dates.append(i)
    return dates[0] if len(dates) == 1 else None


def switch_filings(row, chain, end, shares):
    t = row["t"]
    old = (row["filed"], t, row["acc"])
    new = []
    for day, code, acc in chain:
        if day <= row["filed"] or day > end or not code:
            continue
        last = new[-1] if new else old
        if outcomes.advance(last[0], 7) < day:
            return
        if code == t and not new:
            old = (day, code, acc)
            continue
        if new and code != new[0][1]:
            return
        new.append((day, code, acc))
    if len({x[0] for x in new}) < 2 or outcomes.advance(new[-1][0], 7) < end:
        return
    a, b = shares.get(old[2]), shares.get(new[0][2])
    if positive(a) and positive(b) and abs(b / a - 1) <= 0.15:
        return old, new[0], new[1], round((b / a - 1) * 100, 4)


class Review:
    def __init__(self, modern, units, chains, splits, shares, terms, exchanges):
        self.modern = modern
        self.units = units
        self.chains = chains
        self.splits = splits
        self.shares = shares
        self.terms = terms
        self.exchanges = exchanges

    def stable(self, t, cik, first, last):
        if first < market_units.BULK_END and self.units.get(t) != 1:
            return False
        return not any(n["date"] > first and (n.get("after") or "") < last for n in self.splits.get(cik, ()))

    def symbol(self, row, first, end, series):
        cik = row["cik"]
        filings = switch_filings(row, self.chains[cik], end, self.shares)
        if not filings or not self.stable(row["t"], cik, first, end):
            return
        old, new, evidence, change = filings
        nxt = new[1]
        prices = self.modern.close.get(nxt)
        orig = self.modern.close.get(row["t"])
        if prices is None or orig is None or self.terms.get((nxt, cik), {}).get("date", "9999") <= end:
            return
        days = self.modern.days
        at = switch_day(days, orig, prices, old[0], new[0])
        if at is None or not first < days[at] <= end or days[at + LIMIT - 1] > end:
            return
        pivot = days[at]
        # Keep the correct single-issue path from the vintage panel to the join.
        old_part = series.close[row["t"]][series.days.index(first) : series.days.index(pivot)]
        path = np.concatenate((old_part, prices[at : days.index(end) + 1]))
        if not comparable(path):
            return
        return dict(
            kind="symbol",
            day=pivot,
            other=nxt,
            issuer=cik,
            prior=old[2],
            next=new[2],
            again=evidence[2],
            shares=change,
            oldClose=float(orig[at - 1]),
            newClose=float(prices[at]),
            start=float(path[0]),
            last=float(path[-1]),
            gain=outcomes.observed(path)["gain"],
        )

    def exchange(self, row, first, end, series, item):
        t, cik = row["t"], row["cik"]
        closed = item["day"]
        buyer, c = item["other"], item["issuer"]
        if not first < closed <= end or buyer not in self.modern.close:
            return
        days = self.modern.days
        settle = bisect_left(days, closed)
        if settle >= len(days) or days[settle] > end or not between(closed, days[settle], 4):
            return
        at = days[settle]
        if not self.stable(t, cik, first, at) or not self.stable(buyer, c, closed, at):
            return
        chain = self.chains[c]
        prior = [x for x in chain if x[0] < closed and x[1] and between(x[0], closed)]
        after = [x for x in chain if x[0] >= closed and x[1] and between(closed, x[0])]
        if not prior or not after or prior[-1][1] != buyer or after[0][1] != buyer:
            return
        values = series.close[t]
        a, b = series.days.index(first), series.days.index(at)
        prices = values[a : b + 1]
        old = np.trim_zeros(prices, "b")
        if (
            len(prices) - len(old) > 5
            or not comparable(old)
            or np.any(values[b + 1 : series.days.index(end) + 1] > 0)
        ):
            return
        if not outcomes.continuous(self.chains[cik], t, row, series.days[a + len(old) - 1]):
            return
        price = float(self.modern.close[buyer][settle])
        total = item["cash"] + price * item["ratio"]
        if not positive(price) or abs(total / old[-1] - 1) > 0.05:
            return
        return dict(
            **item,
            prior=prior[-1][2],
            next=after[0][2],
            settled=at,
            oldDate=series.days[a + len(old) - 1],
            oldClose=float(old[-1]),
            newClose=price,
            start=float(old[0]),
            last=round(total, 7),
            gain=round(100 * (total / float(old[0]) - 1), 5),
        )

    def inspect(self, r, interval, series):
        t, c = r["t"], r["cik"]
        first, end = interval["start"], interval["end"]
        if t not in series.close or not positive(r.get("entry")):
            return
        if self.terms.get((t, c), {}).get("date", "9999") <= end:
            if item := self.exchanges.get((t, c)):
                return self.exchange(r, first, end, series, item)
            return
        return self.symbol(r, first, end, series)


def dossiers(folder, older):
    report, audit = ("vintages", "vintage-records") if older else ("validation", "records")
    src, records = (json.loads((folder / f"market-{file}.json").read_bytes()) for file in (report, audit))
    n = 60 if older else 36
    h = src["horizons"][str(n)]
    if src["asof"] != records["asof"] or records["controls"] != src["controls"]:
        raise ValueError("different research versions")
    series = {s["day"]: s for s in h["series"]}
    group = [dict(zip(records["columns"], row, strict=True)) for row in records["rows"]]
    result = []
    for x in group:
        raw = x.get("m" + str(n))
        if raw is None:
            continue
        p = series[x["day"]]
        x["gain"] = raw[0] if isinstance(raw, list) else None
        x["gap"] = raw if isinstance(raw, str) else None
        x["index"] = p["benchmarks"]["SPY"]["gain"]
        x["union"] = bool(x.get("rank") or x.get("stage") == "relative" or x.get("step") == "pass")
        result.append(x)
    if len(result) != h["groups"]["all"]["n"]:
        raise ValueError("different validation membership")
    return result, series


def summarize(rows, field):
    priced = [(r[field], r["index"]) for r in rows if r[field] is not None]
    returns = [gain for gain, _ in priced]
    return dict(
        total=len(rows),
        known=len(returns),
        five=sum(g >= 400 for g in returns),
        half=sum(g <= -50 for g in returns),
        mean=round(mean(returns), 4) if priced else None,
        median=round(median(returns), 4) if priced else None,
        excess=round(mean(v - i for v, i in priced), 4) if priced else None,
    )


def analyse(inputs, series, review):
    rows, dates = inputs
    results = []
    for x in rows:
        x["alternative"] = x["gain"]
        if x["gap"] not in ("identity", "absent", "terms"):
            continue
        interval = dates[x["day"]]
        item = review.inspect(x, interval, series)
        if not item:
            continue
        # Where the March overlap is one, both studies quote the same unit.
        # A mismatch is never resolved by substituting a different entry price.
        if abs(x["entry"] / item["start"] - 1) > 0.003:
            continue
        x["alternative"] = item["gain"]
        results.append(
            dict(
                **item,
                t=x["t"],
                cik=x["cik"],
                acc=x["acc"],
                decision=x["day"],
                union=x["union"],
                basket=bool(x.get("slot")),
                entryDay=interval["start"],
                end=interval["end"],
                gap=x["gap"],
            )
        )
    groups = {}
    for label, test in (
        ("all", lambda x: True),
        ("union", lambda x: x["union"]),
        ("basket", lambda x: x.get("slot")),
    ):
        subset = [r for r in rows if test(r)]
        groups[label] = dict(base=summarize(subset, "gain"), extended=summarize(subset, "alternative"))
    return dict(groups=groups, events=sorted(results, key=lambda x: (not x["union"], x["decision"], x["t"])))


def build(panel, past, quotes, scales, sec, exits, folder, output):
    latest = dossiers(folder, False)
    early = dossiers(folder, True)
    exchanges = packages(exits)
    ids = {r["cik"] for r in latest[0] + early[0] if r["gap"]} | {s["issuer"] for s in exchanges.values()}
    chains, splits = outcomes.actions(panel, sec, ids, begin="2019-05-01")
    shares = {r["acc"]: r.get("shares") for r in market_panel.load(panel) if r["cik"] in ids}
    modern = Market(quotes)
    units = market_units.load(scales)
    old = Joined(modern, past, {x["t"] for x in early[0] if x["gap"] in ("terms", "absent", "identity")}, units)
    check = Review(modern, units, chains, splits, shares, outcomes.settlements(exits), exchanges)
    groups = {"36": analyse(latest, modern, check), "60": analyse(early, old, check)}
    write(output, dict(version=1, periods=groups))
    for n, h in groups.items():
        print(n, len(h["events"]), sorted(set((x["t"], x["other"]) for x in h["events"])))
        print(h["groups"]["union"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("panel", "past", "quotes", "scales", "sec", "exits", "folder", "output"):
        cli.add_argument(key, type=Path)
    build(**vars(cli.parse_args()))
