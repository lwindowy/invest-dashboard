"""Build as-of industry data from each of the primary study's 16 dated lists.

There is no forward price or accounting outcome in the input or output.
Reports unavailable on the decision day cannot enter a trailing comparison.
"""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict, deque
from datetime import date
from pathlib import Path

import market_demand
import market_panel
from market_basis import keep

DECISIONS = "fc903150692e1c2462ce092b5d56b4fa108754a4b29dab358a52ea17b0c56af2"


def earlier(row, history, day):
    if row["filed"] > day or row["family"] != "business" or row["quarters"] < 8:
        return {}
    end = date.fromisoformat(row["end"])
    matches = [
        x
        for x in history
        if x["cik"] == row["cik"]
        and x["family"] == row["family"]
        and x["fp"] == row["fp"]
        and x["filed"] < row["filed"]
        and 350 <= (end - date.fromisoformat(x["end"])).days <= 380
    ]
    if len(matches) != 1:
        return {}
    base = matches[0]
    return keep(salesBase=base.get("sales"), capexBase=base.get("capex"))


def evidence(groups, history):
    reports = defaultdict(lambda: deque(maxlen=8))
    stream = iter(history)
    first = next(stream, None)
    last = ""
    for group in groups:
        day = group["day"]
        if day <= last:
            raise ValueError("decision groups must be chronological")
        last = day
        while first and first["filed"] <= day:
            reports[first["cik"]].append(first)
            first = next(stream, None)
        inputs = []
        for row in group["obs"]:
            base = reports[row["cik"]]
            if not base or base[-1]["acc"] != row["acc"] or base[-1]["filed"] != row["filed"]:
                raise ValueError("different filing in replay")
            if "pulse" in row:
                raise ValueError("carry-over evidence")
            inputs.append(dict(row, **earlier(row, base, day)))
        thresholds = market_demand.compare(inputs, day)
        observations = [
            keep(cik=r["cik"], acc=r["acc"], pulse=r.get("pulse")) for r in inputs if not r.get("wait")
        ]
        yield dict(day=day, channels=thresholds, rows=observations)


def build(panel, frozen, output):
    groups = list(market_panel.load(frozen))
    originally = hashlib.sha256()
    for group in groups:
        originally.update(json.dumps(group, sort_keys=True, separators=(",", ":")).encode())
    if originally.hexdigest() != DECISIONS:
        raise ValueError("use the primary frozen observations")
    signal = hashlib.sha256()
    with gzip.open(output, "wb", compresslevel=2) as f:
        for g in evidence(groups, market_panel.load(panel)):
            line = json.dumps(g, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
            signal.update(line)
            f.write(line)
            print(
                g["day"], len(g["rows"]), sum(r.get("pulse", {}).get("phase") == "expanding" for r in g["rows"])
            )
    print("signal SHA-256", signal.hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("panel", "frozen", "output"):
        cli.add_argument(arg, type=Path)
    build(**vars(cli.parse_args()))
