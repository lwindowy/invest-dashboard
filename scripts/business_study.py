"""Offline step 2. Join the sealed business decisions to the original outcomes.

These are sensitivity checks on the parts of the rules observable at each
filing date. Do not fit the rules here or infer contemporary business mix.
"""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median

import business_taxonomy as lines
from review_prices import finite

DECISIONS = "bde96023b6010f6d2524d733bf1ef536794fda53f0b45e7f645e80ed9028e5b3"
ARCHIVES = {
    "validation": "0c136d3efd4c0a97ef7ef7ce741fc1afb6904d6c485e57aa8eb4af5a1c75ec50",
    "vintages": "c5fb714f507364500616795ffe28f632e4f8890ff239a061f93daaa754a2d41a",
    "vintage-records": "bb06fa9747ac956dc4b673260bc9fb3e0b70d096e18920631a4f78626c0de960",
    "records": "84ac6e73ffffa7d1d8827b14e56f86d7d91001f1461b8805f0f8241f62befef9",
}
LANES = ("value", "early", "turn")
GROUPS = (*LANES, "any", "original", "all")
FIELDS = ("day", "t", "cik", "acc", "filed", "sic", "line", "n", "checks", "original", "growth")
UNRESOLVED = {"entry", "absent", "identity", "terms", "split", "basis", "unlinked", "break", "conflict"}
SETTLED = {"reported", "cash", "cancel"}


def decisions(path):
    content = gzip.decompress(path.read_bytes())
    if hashlib.sha256(content).hexdigest() != DECISIONS:
        raise ValueError("unverified business decisions")
    result = {}
    for line in content.splitlines():
        page = json.loads(line)
        for r in page["decisions"]:
            k = page["day"], r["cik"]
            passed = [key for key in LANES if (r["checks"] or {}).get(key) == "pass"]
            if k in result or r["filed"] > k[0] or passed != r["lanes"]:
                raise ValueError("invalid frozen decision")
            result[k] = r
    return result


def read(folder, name):
    data = (folder / f"market-{name}.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != ARCHIVES[name]:
        raise ValueError(f"unverified outcome inputs {name}")
    return json.loads(data)


def join(pending, r):
    b = pending.pop((r["day"], r["cik"]), None)
    if not b or any(b[k] != r[k] for k in ("t", "acc", "filed", "sic")):
        raise ValueError("issuer or filing mismatch")
    if (r["rank"] is not None) != (r["status"] == "candidate"):
        raise ValueError("original choice mismatch")
    return dict(
        r,
        line=b["line"],
        n=b["n"],
        checks=[b["checks"][key] for key in LANES] if b["checks"] else b["reason"],
        original=r["rank"] is not None,
        lanes=b["lanes"],
    )


def group(rows, key):
    if key == "all":
        return rows
    if key == "original":
        return [r for r in rows if r["original"]]
    if key == "any":
        return [r for r in rows if r["lanes"]]
    return [r for r in rows if key in r["lanes"]]


def summarize(rows, field, benchmarks):
    gains, diff, paths = [], [], Counter()
    for r in rows:
        obs = r[field]
        if isinstance(obs, str) and obs in UNRESOLVED:
            paths[obs] += 1
            continue
        if (
            not isinstance(obs, list)
            or len(obs) not in (2, 3)
            or not finite(obs[0])
            or obs[0] < -100
            or len(obs) == 3
            and obs[2] not in SETTLED
        ):
            raise ValueError("invalid or immature outcome")
        paths[obs[2] if len(obs) == 3 else "close"] += 1
        gains.append(obs[0])
        diff.append(obs[0] - benchmarks[r["day"]]["spy"])
    n, missing = len(rows), len(rows) - len(gains)
    return dict(
        n=n,
        known=len(gains),
        issuers=len({r["cik"] for r in rows}),
        mean=round(mean(gains), 3) if gains else None,
        median=round(median(gains), 3) if gains else None,
        excess=round(mean(diff), 3) if gains else None,
        loss=sum(x < 0 for x in gains),
        half=sum(x <= -50 for x in gains),
        five=sum(x >= 400 for x in gains),
        wins=sum(x > 0 for x in diff),
        floor=round((sum(gains) - 100 * missing) / n, 3) if n else None,
        paths=dict(paths),
    )


def horizon(rows, n, stats):
    field = "m" + n
    bench = {
        x["day"]: dict(start=x["start"], end=x["end"], spy=x["benchmarks"]["SPY"]["gain"])
        for x in stats["series"]
    }
    if any((r["day"] in bench) != (r[field] is not None) for r in rows):
        raise ValueError("inconsistent maturity")
    due = [r for r in rows if r["day"] in bench]
    groups, first = {}, {}
    for key in GROUPS:
        picks = group(due, key)
        groups[key] = summarize(picks, field, bench)
        earliest = {}
        for r in sorted(picks, key=lambda x: x["day"]):
            earliest.setdefault(r["cik"], r)
        first[key] = summarize(list(earliest.values()), field, bench)
    for name, original in (("all", "all"), ("original", "candidate")):
        if any(groups[name][k] != stats["groups"][original][k] for k in ("n", "known", "half", "loss")):
            raise ValueError("outcomes mismatch with original")
    return dict(benchmarks=bench, groups=groups, first=first, pending=len(rows) - len(due))


def encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def generate(frozen, folder):
    pending = decisions(frozen)
    meta = dict(version=1, decisions=DECISIONS, asof="2026-11-12", fee=0.25)
    result = dict(meta, studies={})
    artifacts = {}
    codes = set()
    for era, name, source in (("recent", "records", "validation"), ("older", "vintage-records", "vintages")):
        raw = read(folder, name)
        report = read(folder, source)
        if raw["asof"] != report["asof"] or any(report[k] != meta[k] for k in ("asof", "version", "fee")):
            raise ValueError("inconsistent study versions")
        rows = [join(pending, dict(zip(raw["columns"], x, strict=True))) for x in raw["rows"]]
        codes.update(r["line"] for r in rows)
        periods = {n: horizon(rows, n, h) for n, h in report["horizons"].items()}
        fields = [*FIELDS, *("m" + n for n in periods)]
        detail = dict(meta, era=era, fields=fields, rows=[[r[k] for k in fields] for r in rows])
        artifacts[f"business-{era}.json"] = encode(detail)
        result["studies"][era] = dict(n=len(rows), periods=periods)
    if pending:
        raise ValueError("unmatched decisions")
    catalog = lines.taxonomy()[0]
    result["catalog"] = {k: [catalog[k]["sector"], catalog[k]["industry"]] for k in sorted(codes)}
    artifacts["business-validation.json"] = encode(result)
    for filename, payload in artifacts.items():
        (folder / filename).write_bytes(payload)
        print(filename, len(payload))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("frozen", type=Path)
    p.add_argument("folder", type=Path)
    generate(**vars(p.parse_args()))
