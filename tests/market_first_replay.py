"""Replay the operations of the first-comparison ledger on real tapes.

Only a check of observation dates, prices, identity binding, eligibility and
first-hit bookkeeping. Filed identity checks are held fixed between the 16
decision dates, so this is not an alternative investment study.
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import market_panel
import market_refresh as refresh
import market_track as mt
from market_prices import Market


def replay(prices, frozen):
    quotes = Market(prices)
    reference = json.loads(
        (Path(__file__).resolve().parents[1] / "site/studies/market-records.json").read_bytes()
    )
    lookup = {}
    first = {}
    later = {}
    for vals in sorted(reference["rows"], key=lambda x: x[0]):
        r = dict(zip(reference["columns"], vals, strict=True))
        c = r["cik"]
        lookup[(c, r["day"])] = r
        decision = bool(r["rank"] or r["stage"] == "relative" or r["step"] == "pass")
        original = first.setdefault(c, (r["day"], r["t"], decision, r["acc"]))
        if not original[2] and decision and original[1] == r["t"]:
            later.setdefault(c, r["day"])
    assert len(lookup) == 18463 and len(first) == 1870
    seen = {}
    groups = iter(market_panel.load(frozen))
    g = next(groups)
    current = {}
    names = set(mt.BENCHMARKS)
    positions = {}
    for i, day in enumerate(quotes.days):
        if not positions and day < g["day"]:
            continue
        if g and g["day"] == day:
            current = {r["t"]: dict(r) for r in g["obs"]}
            for t, x in current.items():
                if "wait" in x:
                    continue
                archived = lookup.pop((x["cik"], day))
                if archived.get("stage"):
                    x["early"] = {"stage": archived["stage"]}
                x["step"] = archived.get("step")
            now = dt.datetime.fromisoformat(day + "T18:00:00").replace(tzinfo=mt.NY)
            before = positions
            positions = mt.ledger(positions, now, day, current, quotes.at(i), "initial")
            refresh.verify_firsts(
                {"initialLedger": before},
                {"generated": now.isoformat(timespec="seconds"), "asof": day, "initialLedger": positions},
                current,
            )
            names.update(t for t in current if "wait" not in current[t])
            g = next(groups, None)
        else:
            prices_now = {
                t: {"price": float(quotes.close[t][i])}
                for t in names
                if t in quotes.close and quotes.close[t][i] > 0
            }
            for run in positions.values():
                mt.update_cohort(run, day, current, prices_now)
    assert not lookup
    refresh.verify_observations({}, positions, initial=True)
    checks = 0
    captured = {}
    for group in positions.values():
        expected = quotes.days.index(group["observed"]) + 1
        for x in group["selected"]:
            t, c = x["t"], x["cik"]
            assert c not in seen
            seen[c] = (group["observed"], t, bool(x["flags"] & 15), x["acc"])
            if t in group["later"]:
                captured[c] = group["later"][t]["observed"]
            p = group["positions"][t]
            if p.get("entry"):
                assert p["entry"] == quotes.close[t][expected] and quotes.days[expected] == p["start"]
            for j in p.get("marks", {}).values():
                if "gain" in j:
                    offset = quotes.days.index(j["day"])
                    change = 100 * (quotes.close[t][offset] / quotes.close[t][expected] - 1)
                    assert abs(change - j["gain"]) < 0.00051
                    checks += 1
    assert first == seen and later == captured
    print(
        "first-eligible issuer, subsequent qualification, dated marks verified",
        len(seen),
        len(captured),
        checks,
    )
    assert checks > 1000


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prices", type=Path)
    parser.add_argument("frozen", type=Path)
    replay(**vars(parser.parse_args()))
