"""Offline sensitivity check, step 1. No outcome files or current issuer identities.

Read the frozen quarterly inputs of the original study, plus prior public
reports for year-on-year sales and capex totals. A profile from 2026 cannot
be used to decide what the issuer was doing ten quarters earlier.
"""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict, deque
from pathlib import Path

import business_discovery
import market_demand_inputs
import market_panel

EARLIER = "a351a8e156cd9f56f4b12a373b4a4d7f48ecc46d297a2f53e8e7ba6ab0ab3941"
# Explicit allowlist. Excludes current labels, individual company profiles,
# analogs, legacy peer scores and anything following the decision date.
FIELDS = """
t cik sic acc end filed fp family wait growth prior annual acceleration perShare up
sales net op quarter base shares dilution opMargin improvement gross grossDelta
ttmMargin netMargin prevNet netGrowth prevMargin roe bookGrowth equity capitalRatio
capitalShift liquidity liabilities assets cash ocf fcf previousCash capex sbc
afterSbc sbcRate cashMargin conversion inventory receivables runway price dollars
cap pb ps pe cashYield ownerYield quarters
""".split()


def serialize(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def inputs(path, *, older):
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as source:
        for line in source:
            g = json.loads(line)
            digest.update(line if older else serialize(g))
            yield g
    if digest.hexdigest() != (EARLIER if older else market_demand_inputs.DECISIONS):
        raise ValueError("expected unchanged quarterly input")


def before(groups, panel):
    history = defaultdict(lambda: deque(maxlen=8))
    stream = iter(panel)
    latest = next(stream, None)
    last = ""
    for g in groups:
        day = g["day"]
        if day <= last:
            raise ValueError("disordered quarters")
        last = day
        while latest and latest["filed"] <= day:
            history[latest["cik"]].append(latest)
            latest = next(stream, None)
        data = {}
        for old in g["obs"]:
            r = {k: old[k] for k in FIELDS if k in old}
            prior = history[r["cik"]]
            if (
                r["filed"] > day
                or r["t"] in data
                or not prior
                or prior[-1]["filed"] != r["filed"]
                or prior[-1]["acc"] != r["acc"]
            ):
                raise ValueError("snapshot and original filing differ")
            r.update(market_demand_inputs.earlier(r, prior, day))
            data[r["t"]] = r
        report = dict(asof=day, rows=data)
        stats = business_discovery.apply(report, historical=True)
        decisions = []
        for r in data.values():
            if "wait" in r:
                continue
            b = r["business"]
            if (
                b.get("feed")
                or b.get("mix")
                or b.get("profile")
                or b.get("contract")
                or "supply" in b.get("lanes", [])
            ):
                raise ValueError("live evidence in historical selection")
            decisions.append(
                dict(
                    t=r["t"],
                    cik=r["cik"],
                    acc=r["acc"],
                    sic=r["sic"],
                    filed=r["filed"],
                    line=b["id"],
                    reason=b.get("stop"),
                    # No point-in-time RPO series. Do not serialize a
                    # rejection code for a test that was never observable.
                    checks={k: v for k, v in b["checks"].items() if k != "supply"} if "checks" in b else None,
                    lanes=b.get("lanes", []),
                    n=b.get("n"),
                    demand=b.get("demand"),
                    score=b.get("score"),
                )
            )
        yield dict(day=day, decisions=decisions, summary=stats)


def freeze(folder, output):
    def dates():
        yield from inputs(folder / "sealed.jsonl.gz", older=True)
        yield from inputs(folder / "frozen.jsonl.gz", older=False)

    groups = list(before(dates(), market_panel.load(folder / "panel.jsonl.gz")))
    if len(groups) != 20 or sum(len(g["decisions"]) for g in groups) != 21361:
        raise ValueError("incomplete historical population")
    with gzip.open(output, "wb") as f:
        for g in groups:
            f.write(serialize(g) + b"\n")
    print("20 sessions, 21,361 decisions", hashlib.sha256(gzip.decompress(output.read_bytes())).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    freeze(**vars(parser.parse_args()))
