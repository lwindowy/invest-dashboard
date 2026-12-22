"""Long-run accounting check, independent of today's survivors or today's prices.

Annual June observations, follow the same CIK and reporting season.
No price, index or portfolio return is inferred from a business outcome.
"""

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median

from industry_scan import industry
from market_basis import change, keep
from market_panel import load
from market_summary import avg
from market_turns import signal
from review_prices import finite, positive, recent

LAST = "2026-09-30"


def metric(r):
    return "net" if r["family"] == "finance" else "sales"


def eligible(r, on):
    if (
        not recent(r["end"], on, 150)
        or r["filed"] > str(on)
        or r["filed"] < r["end"]
        or r["quarters"] < 6
        or r["family"] == "reit"
        or r["sic"] == "6770"
        or industry(r["sic"]) in ("기타", "업종 미확인")
        or not all(finite(r.get(k)) for k in ("growth", "prior", "perShare", "dilution"))
        or abs(r["dilution"]) > 40
    ):
        return False
    if r["family"] == "finance":
        return positive(r.get("net")) and r.get("equity", 0) >= 25e6 and finite(r.get("capitalRatio"))
    return (
        r.get("base", 0) >= 10e6
        and r.get("sales", 0) >= 40e6
        and finite(r.get("op"))
        and finite(r.get("opMargin"))
    )


def follow(r, history, years):
    target = date.fromisoformat(r["end"])
    if str(target.replace(year=target.year + years, day=min(target.day, 28))) > LAST:
        return None
    later = [
        p
        for p in history
        if p["cik"] == r["cik"]
        and p["fp"] == r["fp"]
        and p["family"] == r["family"]
        and r["filed"] < p["filed"] <= LAST
        and abs((date.fromisoformat(p["end"]) - target).days - 365.25 * years) <= 12
    ]
    if len(later) != 1:
        return None
    end = later[0]
    field = metric(r)
    amount = end.get(field)
    value = change(amount, r[field])
    operation = end.get("net" if field == "net" else "op")
    if value is None or not finite(operation):
        return None
    return dict(
        growth=round(value, 2),
        hit=amount >= r[field] * 1.15**years and operation > 0,
        fail=(value <= -30 or operation < 0 and value < 0),
        filed=end["filed"],
        acc=end["acc"],
        end=end["end"],
    )


def summarize(results):
    known = [x for x in results if x is not None]
    return keep(
        n=len(results),
        known=len(known),
        success=sum(z["hit"] for z in known),
        fail=sum(z["fail"] for z in known),
        median=avg([z["growth"] for z in known], median),
    )


def snapshots(history):
    # Keep all paths by permanent issuer ID. No ticker-related admission.
    companies = defaultdict(list)
    keys = {
        "cik",
        "t",
        "name",
        "filed",
        "acc",
        "end",
        "fp",
        "sic",
        "family",
        "quarters",
        "growth",
        "prior",
        "perShare",
        "dilution",
        "equity",
        "net",
        "sales",
        "base",
        "op",
        "opMargin",
        "improvement",
        "roe",
        "capitalRatio",
        "capitalShift",
        "liabilities",
        "liquidity",
        "bookGrowth",
    }
    for r in history:
        companies[r["cik"]].append({k: v for k, v in r.items() if k in keys})
    return companies


def cohorts(companies):
    for year in range(2015, 2026):
        stamp = date(year, 6, 10)
        for history in companies.values():
            current = next((x for x in reversed(history) if x["filed"] <= str(stamp)), None)
            if not current or not eligible(current, stamp):
                continue
            yield year, current, signal(current), history


def study(companies):
    counts = defaultdict(list)
    seasons = defaultdict(list)
    groups = defaultdict(list)
    ids = set()
    for year, r, turn, history in cohorts(companies):
        ids.add(r["cik"])
        types = ["all"]
        if turn:
            types += ["early", turn]
        if r["growth"] >= 15 and r["prior"] >= 10:
            types.append("simple")
        for years in (1, 3, 5):
            if year + years > 2026:
                continue
            later = follow(r, history, years)
            for category in types:
                counts[years, category].append(later)
            if turn:
                seasons[years, year].append(later)
            groups[years, industry(r["sic"]), "early" if turn else "other"].append(later)
    return dict(
        issuers=len(ids),
        asof=LAST,
        periods={
            n: dict(
                sets={name: summarize(values) for (years, name), values in counts.items() if years == n},
                series={y: summarize(values) for (years, y), values in seasons.items() if years == n},
                sectors={
                    s: {key: summarize(groups[n, s, key]) for key in ("early", "other")}
                    for s in sorted({s for y, s, k in groups if y == n})
                },
            )
            for n in (1, 3, 5)
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = study(snapshots(load(args.panel)))
    args.output.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    print(report["issuers"], report["periods"][5]["sets"])
