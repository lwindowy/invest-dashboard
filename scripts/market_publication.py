"""Small listing plus independently downloadable issuer details.

The combined, hashed cache is kept for the collector. The browser pays only
for the list and relevant buckets, never paginates by fetching remote stocks.
"""

import json
from collections import defaultdict

import business_discovery
from market_sources import LISTING
from review_prices import recent

BUCKETS = 32
INDEX = "market-list.json"
FIELDS = (
    "t",
    "cik",
    "name",
    "industry",
    "sic",
    "family",
    "reason",
    "status",
    "slot",
    "rank",
    "acc",
    "wait",
    "partial",
    "score",
    "coverage",
    "growth",
    "pe",
    "ps",
    "pb",
    "opMargin",
    "roe",
    "cashYield",
    "attention",
    "tags",
    "early",
    "step",
    "recovery",
)


def sp_reference(path, today):
    """Contemporary map coverage only. Not an input to scores, aliases or history."""
    try:
        universe = json.loads(path.read_bytes())["universe"]
        stamp = universe["fetched"]
        rows = universe["rows"]
        if not recent(stamp, today, 14) or len(stamp) != 10 or not (450 <= len(rows) <= 550):
            return
        companies = {}
        for item in rows:
            ticker, cik = item["t"], item["cik"]
            if not LISTING.fullmatch(ticker) or type(cik) is not int or not 0 < cik < 10**10:
                return
            companies[ticker] = cik
        if len(companies) == len(rows) == len(set(companies.values())):
            return dict(fetched=stamp, entries=companies)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return


def concise(r):
    item = {k: r[k] for k in FIELDS if k in r}
    if business := r.get("business"):
        item["business"] = business_discovery.concise(business)
        if business.get("lanes"):
            for k in ("perShare", "prior", "improvement"):
                if k in r:
                    item[k] = r[k]
    if r.get("discrepancy"):
        item.pop("growth", None)
    if r.get("step") and "net" in r:
        item["startLoss"] = r["net"] <= 0
    if pulse := r.get("pulse"):
        item["pulse"] = {k: v for k, v in pulse.items() if k != "peers"}
        item["pulse"]["breadth"] = pulse["peers"]["phase"]
    for name, keys in (
        ("peer", ("pe",)),
        ("gaps", ("pe",)),
        ("evidence", ("themes",)),
        ("reference", ("grade", "reached", "known")),
    ):
        v = r.get(name, {})
        if fragment := {k: v[k] for k in keys if k in v}:
            item[name] = fragment
    if (r.get("step") or r.get("recovery")) and (scale := r.get("reference", {}).get("scale")):
        item["scale"] = {k: scale[k] for k in ("known", "reached", "need", "median", "unit", "n") if k in scale}
    if cases := r.get("model", {}).get("cases"):
        item["case"] = {k: cases[1][k] for k in ("mode", "need", "growth", "gap") if k in cases[1]}
    return item


def files(report, fingerprint):
    parts = defaultdict(dict)
    index = {}
    for t, r in report["rows"].items():
        parts[r["cik"] % BUCKETS][t] = r
        index[t] = concise(r)
    common = dict(
        version=report["version"], asof=report["asof"], generated=report["generated"], digest=fingerprint
    )
    for i in sorted(parts):
        yield f"market-detail-{i:02}.json", dict(common, bucket=i, rows=parts[i])
    yield (
        INDEX,
        dict(
            common,
            accounts=report["accounts"],
            excluded=report["excluded"],
            demand=report["demand"],
            channels=report.get("channels", {}),
            skipped=report.get("skipped", {}),
            spReference=report.get("spReference"),
            business=report.get("business"),
            rows=index,
        ),
    )


def verify(folder, report, meta, encode):
    if meta.get("buckets") != BUCKETS:
        raise ValueError("unknown market detail version")
    for name, value in files(report, meta["digest"]):
        path = folder / name
        if not path.is_file() or path.read_bytes() != encode(value):
            raise ValueError(f"불완전한 전 산업 배포 파일 {name}")
