"""Track the previously frozen 2020–21 decisions in a separate validation set.

Never use the price archive to select from a 2020 or 2021 quote sheet.
Anchor the start of the outcome path to the recorded, unadjusted price;
require the March bridge, matching issuer filings and no unknown price breaks.
"""

import argparse
import gzip
import hashlib
import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import market_checkup
import market_extension
import market_outcomes
import market_panel
import market_summary
import market_units
import market_vintages
import numpy as np
from market_prices import END, Market
from market_units import ANCHOR
from review_prices import positive

FINGERPRINT = "a351a8e156cd9f56f4b12a373b4a4d7f48ecc46d297a2f53e8e7ba6ab0ab3941"
HEADINGS = market_summary.HEADINGS[:-3] + ("m36", "m60")
PERIODS = (36, 60)
BASES = ("SPY", "QQQ")


def frozen(path):
    raw = gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest() != FINGERPRINT:
        raise ValueError("the published, frozen 2020–21 decision set is required")
    groups = [json.loads(line) for line in raw.splitlines()]
    if [g["day"] for g in groups] != list(market_vintages.SHEETS):
        raise ValueError("wrong vintage dates")
    return groups


def splice(old, days, new, start, ratio):
    """Match on the March overlap *and* the bridge date, in common units."""
    actual = old.get(ANCHOR)
    if not positive(ratio) or not positive(actual) or not positive(float(new[start])):
        return None
    if abs(actual / float(new[start]) / ratio - 1) > 0.003:
        return None
    extended = np.array([old.get(d, 0) / ratio for d in days], dtype=np.float64)
    return np.concatenate((extended, new[start:]))


class Joined:
    def __init__(self, modern, past, tickers, units):
        first = min(market_vintages.SHEETS)
        spy = market_extension.series(past, "SPY")
        qqq = market_extension.series(past, "QQQ")
        before = sorted(d for d in set(spy) & set(qqq) if first <= d < ANCHOR)
        anchor = modern.days.index(ANCHOR)
        self.days = before + modern.days[anchor:]
        self.close = {}
        self.units = units
        for t in sorted(set(tickers) | set(BASES)):
            if t not in modern.close or not positive(units.get(t)):
                continue
            old = market_extension.series(past, t, set(before) | {ANCHOR})
            path = splice(old, before, modern.close[t], anchor, units[t])
            if path is not None:
                self.close[t] = path
        if not set(BASES) <= self.close.keys() or not set(market_vintages.SHEETS) <= set(before):
            raise ValueError("missing benchmark or decision day")
        if any(np.any(self.close[t] <= 0) for t in BASES):
            raise ValueError("missing benchmark value")


def identity(day_close, dated_price):
    if not positive(day_close) or not positive(dated_price):
        return False
    # Historical closes saved in March 2022 can reflect a subsequent
    # forward/reverse split. Demand a match on an integer unit. A non-simple
    # distribution, ambiguous symbol or unexplained spinoff stays unlinked.
    factor = dated_price / day_close
    return (
        min(
            abs(factor - 1),
            abs(factor / max(1, round(factor)) - 1),
            abs(factor * max(1, round(1 / factor)) - 1),
        )
        <= 0.003
    )


def track(row, engine, i, last):
    market = engine.market
    t = row["t"]
    series = market.close.get(t)
    if series is None:
        return None, dict(status="unlinked")
    initial = float(series[i])
    historical = initial * market.units[t]
    if not identity(historical, row["price"]):
        return None, dict(status="basis")
    following = float(series[i + 1])
    if not positive(following):
        return None, dict(status="entry")
    if not 0.56 <= following / initial <= 1.8:
        return None, dict(status="break")
    # The decision-day share basis is used only to display a reconstructed
    # next-day entry. Portfolio results use price ratios along the joined path.
    entry = round(row["price"] * following / initial, 5)
    return entry, engine.result(row, i + 1, last)


def trial(group, engine, months):
    market = engine.market
    i = market.days.index(group["day"])
    first = i + 1
    start = market.days[first]
    last = bisect_left(market.days, market_outcomes.advance(start, months))
    if last >= len(market.days):
        raise ValueError("immature vintage")
    benchmarks = {t: market_outcomes.observed(market.close[t][first : last + 1]) for t in BASES}
    rows = []
    for row in group["obs"]:
        if row.get("wait"):
            continue
        entry, z = track(row, engine, i, last)
        rows.append(dict(r=row, z=z, entry=entry, **row["selection"]))
    result = dict(
        day=group["day"], start=start, end=market.days[last], benchmarks=benchmarks, records=rows, months=months
    )
    market_summary.annotate(result)
    if any(r.get("early") != r["r"]["selection"].get("early") for r in rows):
        raise ValueError("signal changed after freezing")
    return result


def coverage(group):
    rows = group["obs"]
    return dict(
        day=group["day"],
        registry=group["registry"],
        listed=group["directory"],
        sheet=group["sheet"],
        paired=len(rows),
        waits=dict(Counter(x["wait"] for x in rows if "wait" in x)),
        supplemental=sum("cashSupplement" in x and "wait" not in x for x in rows),
    )


def build(sealed, panel, past, quotes, scales, sec, exits, output):
    groups = frozen(sealed)
    rows = [x for g in groups for x in g["obs"] if "wait" not in x]
    units = market_units.load(scales)
    market = Joined(Market(quotes), past, {x["t"] for x in rows}, units)
    ids = {x["cik"] for x in rows}
    filings, splits = market_outcomes.actions(panel, sec, ids, begin=min(x["filed"] for x in rows))
    engine = market_outcomes.Outcomes(market, filings, splits, market_outcomes.settlements(exits), units)
    trials = [trial(g, engine, p) for g in groups for p in PERIODS]
    market_checkup.attach(trials, market_panel.load(panel))
    summary = dict(
        version=market_summary.VERSION,
        asof=END,
        fee=100 * market_summary.COST,
        vintage=FINGERPRINT,
        coverage=[coverage(g) for g in groups],
        horizons={p: market_summary.horizon([t for t in trials if t["months"] == p]) for p in PERIODS},
    )
    audit = market_summary.audit(trials, headings=HEADINGS)
    audit["vintage"] = FINGERPRINT
    if len(audit["rows"]) != len(rows) or any(
        h["groups"]["all"]["n"] != len(rows) for h in summary["horizons"].values()
    ):
        raise ValueError("a selected or unselected historical observation was dropped")
    output.mkdir(parents=True, exist_ok=True)
    market_summary.write(output / "market-vintages.json", summary)
    market_summary.write(output / "market-vintage-records.json", audit)
    for p, h in summary["horizons"].items():
        print(p, h["outcomes"])
        for key in ("basket", "candidate", "discountTurn", "room", "simple", "all"):
            g = h["groups"][key]
            print(key, *[g.get(k) for k in ("n", "known", "mean", "excess", "five", "half", "exits")])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("sealed", "panel", "past", "quotes", "scales", "sec", "exits", "output"):
        cli.add_argument(k, type=Path)
    build(**vars(cli.parse_args()))
