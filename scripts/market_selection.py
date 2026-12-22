"""Freeze quarterly decisions before loading any outcome, split notice or exit.

The complete research pool is saved, including rejects, unresolved records
and each benchmark's decision day. The later outcome pass cannot change who
was picked or use today's mapping to backfill survivors.
"""

import argparse
import gzip
import hashlib
import json
import re
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import inflection_panel
import market_panel
import market_screen
import market_units
from market_prices import Market

OLD = "https://github.com/franklinyin1/investment-analyzer/blob/670279175148a2e869e1348dd304f5d5407deb9f/useful-files/company-tickers.json"
OLD_HASH = "7ca8592df078ba62ce70b6729f0b44e7122c464374350479b4932e2cf290134e"


def directories(old, early, later):
    blob = Path(old).read_bytes()
    if hashlib.sha256(blob).hexdigest() != OLD_HASH:
        raise ValueError("expected November 2021 snapshot")
    rows = list(json.loads(blob).values())
    ids = Counter(x["cik_str"] for x in rows)
    names = Counter(x["ticker"] for x in rows)
    first = {
        x["cik_str"]: x["ticker"]
        for x in rows
        if ids[x["cik_str"]] == names[x["ticker"]] == 1 and re.fullmatch("[A-Z]{1,5}", x["ticker"])
    }
    second, third = inflection_panel.freeze(Path(early), Path(later))
    return {"2021-11-18": first, "2023-03-22": second, "2024-12-04": third}


def decisions(market):
    # First trading date on/after the tenth in each quarter's final month.
    # All 16 decisions precede the end of our consistent SEC cash flow source.
    return [bisect_left(market.days, f"{y}-{m:02}-10") for y in range(2022, 2026) for m in (3, 6, 9, 12)]


def freeze(history, registry, market, indices, units=None):
    latest = {}
    initial = None
    source = iter(history)
    row = next(source, None)
    for idx in indices:
        day = market.days[idx]
        while row and row["filed"] <= day:
            latest[row["cik"]] = row
            row = next(source, None)
        stamp = max(k for k in registry if k < day)
        codes = registry[stamp]
        inputs = {t: latest[cik] for cik, t in codes.items() if latest.get(cik, {}).get("t") == t}
        if initial is None:
            if units is not None and day != market_units.ANCHOR:
                raise ValueError("start the panel at the March anchor")
            initial = latest.copy()
        quotes = (
            market.at(idx) if units is None else market_units.basis_quotes(market, idx, inputs, initial, units)
        )
        rows = market_screen.run(inputs, quotes, day)
        # Never rely on a later price to filter the decision set, including
        # securities for which the very next trading session is missing.
        cohort = list(rows.values())
        yield dict(
            version=market_screen.VERSION,
            day=day,
            registry=stamp,
            directory=len(codes),
            coverage=dict(Counter(x["reason"] for x in cohort)),
            obs=cohort,
        )


def save(observations, quotes, old, early, later, output, units):
    registry = directories(old, early, later)
    market = Market(quotes)
    history = market_panel.load(observations)
    with gzip.open(output, "wt", encoding="utf8", compresslevel=2) as f:
        for sample in freeze(history, registry, market, decisions(market), market_units.load(units)):
            f.write(json.dumps(sample, allow_nan=False, separators=(",", ":")) + "\n")
            r = sample["obs"]
            print(
                sample["day"],
                len(r),
                sum("wait" not in x for x in r),
                sum("rank" in x for x in r),
                sum("slot" in x for x in r),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    for key in ("observations", "quotes", "old", "early", "later", "output"):
        parser.add_argument(key, type=Path)
    save(**vars(parser.parse_args()))
