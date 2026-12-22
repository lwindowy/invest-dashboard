"""Offline third pass: join frozen decisions to outcomes. No new selections."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from market_outcomes import HORIZONS, Outcomes, actions, settlements
from market_panel import load
from market_prices import Market
from market_units import load as load_units


def trials(rows, engine):
    for sample in rows:
        for n in HORIZONS:
            group = engine.trial(sample, n)
            if group is None:
                continue
            # Publish one record for every eligible observation, including
            # those whose subsequent prices or filing identities are missing.
            yield group


def run(frozen, quotes, panel, sec, exits, output, units):
    market = Market(quotes)
    ids = {r["cik"] for co in load(frozen) for r in co["obs"] if "wait" not in r}
    filings, splits = actions(panel, sec, ids)
    engine = Outcomes(market, filings, splits, settlements(exits), load_units(units))
    digest = hashlib.sha256()
    for s in load(frozen):
        digest.update(json.dumps(s, sort_keys=True, separators=(",", ":")).encode())
    print(len(ids), "issuers, frozen input sha256", digest.hexdigest(), flush=True)
    counts = Counter()
    with gzip.open(output, "wt", encoding="utf8", compresslevel=2) as data:
        for group in trials(load(frozen), engine):
            counts.update(x["z"]["status"] for x in group["records"])
            data.write(json.dumps(group, allow_nan=False, separators=(",", ":")) + "\n")
    print(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", type=Path, required=True)
    for key in ("frozen", "quotes", "panel", "sec", "exits", "output"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
