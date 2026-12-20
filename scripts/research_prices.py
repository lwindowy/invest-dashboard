"""Dated cross-checks for an offline research snapshot. Never update approval prices.

Only the small intersection with matching SEC names, exchange, statements,
share counts and two contemporaneous closes is stored. This utility reads no
remote code. The two public files can share upstream providers.
"""
import argparse
import csv
import datetime as dt
import json
import math
import re
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

DAY = "2026-12-18"
DAILY = "thecaliskan/stock-data@3488ce2b766ec9611cf9e0b9273ac7f9cd56c131/stock/2026-12-18.json"
CAPS = "iamping/us-stock-data@412da9d30dbbff3f9f53e08dba77ea16f4f7fe8e/data/us_rs_list.csv"
EXCHANGES = {"NYSE": {"NYQ"}, "Nasdaq": {"NCM", "NGM", "NMS"}}


def name(s):
    s = re.sub(r"[^A-Z0-9 ]", "", s.upper()).strip()
    return re.sub(r" (CORPORATION|CORP|INCORPORATED|INC|LTD|LIMITED)$", "", " ".join(s.split()))


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def entry(r, ref, daily, quote):
    """The vendor market cap must be plausible relative to filed basic shares."""
    t = r["t"]
    if (not ref or r["acc"] != ref["acc"] or r["cik"] != ref["cik"] or r.get("scopeConflict")
            or r["end"] != ref["end"] or ref["filed"] > DAY or not ref.get("ttm")
            or r["sales"] != ref["now"].get("revenue") or not positive(ref["now"].get("shares"))):
        return None
    if (not daily or not quote or not name(r.get("name") or "") or t != daily.get("T") or t != quote.get("Ticker")
            or name(r["name"]) != name(quote.get("Company Name") or "")
            or quote.get("Exchange") not in EXCHANGES.get(r.get("exchange"), {})):
        return None
    try:
        cap, close = float(quote["Market Cap"]), float(quote["Close"])
        day = dt.datetime.fromtimestamp(daily["t"] / 1000, ZoneInfo("America/New_York")).date()
    except (ValueError, TypeError, OverflowError, KeyError, OSError):
        return None
    if (str(day) != DAY or not all(positive(x) for x in (cap, close, daily.get("c")))
            or abs(close - daily["c"]) > .0051 or abs(cap / close / ref["now"]["shares"] - 1) > .10):
        return None
    return dict(t=t, cik=r["cik"], acc=r["acc"], asof=DAY, price=daily["c"], market_cap=cap)


def unique(rows, key):
    counts = Counter(r[key] for r in rows)
    return {r[key]: r for r in rows if counts[r[key]] == 1}


def convert(snapshot, reference, day_file, list_file, output):
    facts = unique(json.loads(reference.read_text(encoding="utf-8")), "cik")
    rows = json.loads(snapshot.read_text(encoding="utf-8"))["rows"]
    prices = json.loads(day_file.read_text(encoding="utf-8"))
    if prices.get("status") != "OK" or prices.get("resultsCount") != len(prices["results"]):
        raise ValueError("daily price file incomplete")
    closes = unique(prices["results"], "T")
    with list_file.open(encoding="utf-8-sig", newline="") as f:
        caps = unique(list(csv.DictReader(f)), "Ticker")
    records = [entry(r, facts.get(r["cik"]), closes.get(t), caps.get(t)) for t, r in sorted(unique(rows, "t").items())]
    known = [r for r in records if r]
    output.write_text("[\n" + ",\n".join(json.dumps(r, separators=(",", ":"), allow_nan=False)
                                        for r in known) + "\n]\n", encoding="utf-8")
    print(len(known), "matching prices and market caps")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("snapshot", "reference", "daily", "caps", "output"):
        p.add_argument("--" + field, type=Path, required=True)
    args = p.parse_args()
    convert(args.snapshot, args.reference, args.daily, args.caps, args.output)
