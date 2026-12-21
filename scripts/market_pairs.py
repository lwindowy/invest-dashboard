"""Freeze comparable issuers before joining any later price path.

The two input cohorts were already analysed for returns. This is a supplemental
sensitivity check, never a new rule chosen from its outcome.
"""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import market_analogs
import market_panel
from market_demand_inputs import DECISIONS
from market_five import frozen
from market_potential import stage
from market_turns import classify
from review_prices import finite, positive

MAX_RATIO = 4
NEIGHBORS = 3


def voters(row, prior):
    existing = row.get("selection")
    if existing is not None:
        early, step = existing.get("early"), existing.get("step")
    else:
        early = classify(row)
        note = prior.inspect(row)
        step = stage(row, (note or {}).get("scale"))
    flags = (
        bool(row.get("slot")),
        bool(row.get("rank")),
        (early or {}).get("stage") == "relative",
        step == "pass",
    )
    if flags[0] and not flags[1]:
        raise ValueError("a basket member is not a candidate")
    return sum((1 << i) for i, x in enumerate(flags) if x)


def stratum(r):
    if not (positive(r.get("cap")) and finite(r.get("net")) and len(r["sic"]) == 4):
        raise ValueError("matched comparison requires the dated size and income")
    return r["family"], r["sic"][:2], r["net"] > 0


def matches(row, pool):
    cap = row["cap"]
    keep = []
    for other in pool:
        if other["cik"] == row["cik"] or stratum(other) != stratum(row):
            continue
        ratio = max(other["cap"] / cap, cap / other["cap"])
        if ratio <= MAX_RATIO:
            keep.append((ratio, other["cik"], other["cap"]))
    keep.sort()
    if len(keep) < NEIGHBORS:
        return []
    if len(set(cik for _, cik, _ in keep)) != len(keep):
        raise ValueError("more than one record per control")
    # Store rounded values only after ordering by the original observations.
    return [[cik, round(other)] for _, cik, other in keep[:NEIGHBORS]]


def inputs(group, library):
    day = group["day"]
    data = [x for x in group["obs"] if not x.get("wait")]
    if len({x["cik"] for x in data}) != len(data) or not all(x["filed"] <= day for x in data):
        raise ValueError("a duplicate issuer or a post-selection filing was included")
    prior = market_analogs.Reference(library, day)
    flags = {x["cik"]: voters(x, prior) for x in data}
    pools = defaultdict(list)
    for x in data:
        if not flags[x["cik"]]:
            pools[stratum(x)].append(x)
    rows = []
    for x in sorted(data, key=lambda a: a["cik"]):
        if bits := flags[x["cik"]]:
            rows.append([x["cik"], bits, round(x["cap"]), matches(x, pools[stratum(x)])])
    return dict(day=day, total=len(data), rows=rows)


def originals(recent, vintage):
    groups = list(market_panel.load(recent))
    digest = hashlib.sha256()
    for group in groups:
        digest.update(json.dumps(group, sort_keys=True, separators=(",", ":")).encode())
    if digest.hexdigest() != DECISIONS:
        raise ValueError("unexpected observations")
    return (("main", groups), ("vintage", frozen(vintage)))


def build(recent, vintage, output):
    library = market_analogs.load()
    result = {}
    for name, panels in originals(recent, vintage):
        result[name] = [inputs(g, library) for g in panels]
        rows = [x for g in result[name] for x in g["rows"]]
        print(name, len(rows), sum(bool(x[3]) for x in rows))
    raw = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    output.write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("recent", "vintage", "output"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
