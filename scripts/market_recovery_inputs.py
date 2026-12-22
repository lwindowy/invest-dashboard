"""Freeze loss-making company profiles before joining outcomes."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from market_pairs import originals
from market_recovery import profile


def snapshot(panels):
    result = {}
    for group in panels:
        day = group["day"]
        sampled = []
        for row in sorted(group["obs"], key=lambda x: x["cik"]):
            if row["filed"] > day:
                raise ValueError("filing was not available on decision day")
            if value := profile(row):
                sampled.append([row["cik"], row["acc"], value])
        result[day] = sampled
    return result


def build(recent, vintage, output):
    data = {}
    for key, panels in originals(recent, vintage):
        data[key] = snapshot(panels)
        print(key, Counter(v["level"] for day in data[key].values() for _, _, v in day))
    raw = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    output.write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("recent", "vintage", "output"):
        cli.add_argument(field, type=Path)
    build(**vars(cli.parse_args()))
