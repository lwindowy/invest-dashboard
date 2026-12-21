"""Reconcile a bulk-adjusted close with the units used by the dated filing.

The quotes through January 2024 were uploaded on February 2, 2024. Their
prices may *already* include later splits. Use only overlapping closes dated
no later than the first decision, and the two share counts actually available
by each decision. Never use a subsequent release to change a selection.

The independently captured March 2022 Close (not Adj Close) is an anchor,
not a security master or a survivorship filter. Unmatched securities stay
in the universe. The two series may share an upstream source.
"""

import argparse
import csv
import json
import re
from bisect import bisect_left
from fractions import Fraction
from pathlib import Path
from statistics import median

from market_prices import Market
from review_prices import positive

ANCHOR = "2022-03-10"
BULK_END = "2024-02-02"
REFERENCE = "https://github.com/wumiq/us_stock_eod/tree/9fa99a9b654210ad4a13b05b5d9fe97c8215186c"
MIN_DAYS = 15


def estimate(ratios):
    """Do not convert an unexplained spinoff or a ticker collision to a split."""
    if len(ratios) < MIN_DAYS:
        return None
    q = median(ratios)
    if not positive(q) or sum(abs(v / q - 1) <= 0.005 for v in ratios) < len(ratios) * 0.9:
        return 0
    if abs(q - 1) <= 0.005:
        return 1
    unit = Fraction(q).limit_denominator(1000)
    if min(unit.numerator, unit.denominator) > 1:
        # Historical quotes can be rounded to four decimals.
        unit = Fraction(1, round(1 / q)) if q < 1 else Fraction(round(q))
    if not unit or abs(q / float(unit) - 1) > 0.0002:
        return 0
    return float(unit)


def overlap(path, dates, series):
    values = {}
    with path.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            d = row["Date"]
            if d not in dates or d > ANCHOR:
                continue
            if d in values:
                return 0
            try:
                price, volume = float(row["Close"]), float(row["Volume"])
            except (ValueError, TypeError):
                continue
            ref = float(series[dates[d]])
            if positive(price) and positive(ref) and positive(volume):
                values[d] = price / ref
    return estimate(list(values.values()))


def build(quotes, directory, output):
    market = Market(quotes)
    dates = {d: i for i, d in enumerate(market.days) if d <= ANCHOR}
    data = {}
    for t, prices in market.close.items():
        if not re.fullmatch("[A-Z]{1,5}", t):
            continue
        path = directory / t[0] / (t + ".csv")
        if not path.is_file() or not any(prices[: len(dates)] > 0):
            continue
        q = overlap(path, dates, prices)
        if q is not None:
            data[t] = q
    if len(data) < 4000 or sum(x == 1 for x in data.values()) < 0.75 * len(data):
        raise ValueError("insufficient March overlap")
    output.write_text(json.dumps(dict(through=ANCHOR, source=REFERENCE, ratios=data), sort_keys=True))
    print(len(data), "overlap ratios,", sum(v == 0 for v in data.values()), "uncertain")


def load(path):
    archive = json.loads(path.read_bytes())
    if archive.get("through") != ANCHOR or archive.get("source") != REFERENCE:
        raise ValueError("wrong reference archive")
    return archive["ratios"]


def multiplier(q, row, anchor):
    """Translate the price into the latest *filed* unit of stock.

    An issuer can have already switched to the new share basis in the interim.
    Do not apply the scale twice. Ambiguous intermediate units fail closed.
    """
    if q is None or q == 1:
        return 1
    if not positive(q) or not anchor or anchor["cik"] != row["cik"] or anchor.get("t") != row["t"]:
        return None
    if not positive(anchor.get("shares")) or not positive(row.get("shares")):
        return None
    relative = row["shares"] / anchor["shares"]
    if 0.75 <= relative <= 1.25:
        return q
    if 0.75 <= relative / q <= 1.25:
        return 1
    return None


def basis_quotes(market, idx, inputs, initial, units):
    day = market.days[idx]
    if day < ANCHOR:
        raise ValueError("dates before the initial price anchor")
    quotes = market.at(idx)
    for t, row in inputs.items():
        if t not in quotes:
            continue
        quote = quotes[t]
        if day < BULK_END:
            q = units.get(t)
            factor = multiplier(q, row, initial.get(row["cik"]))
            if factor is None:
                quote["conflict"] = True
                continue
            if factor != 1:
                # Volume times price is already in dollars on either scale.
                quote["price"] = round(quote["price"] * factor, 6)
        # After the bulk load a new split may precede the next quarterly report.
        # The interval includes the decision but never tomorrow's entry price.
        start = bisect_left(market.days, row["filed"])
        if start > idx:
            continue
        path = market.close[t][max(0, start - 1) : idx + 1]
        good = path[path > 0]
        if len(good) > 1:
            moves = good[1:] / good[:-1]
            if ((moves < 0.56) | (moves > 1.8)).any():
                quote["conflict"] = True
    return quotes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("quotes", "directory", "output"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
