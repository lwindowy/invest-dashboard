"""Test prospective bookkeeping with real archived quotes and delayed downloads.

This exercises strict dates, missing sessions, rounding, and restoration of the
first four closes for every basket. It fixes issuer identities for this test.
Do not use the artificial feed as a historical investment result. For that use
the separately matched issuer, exit and split histories in market_trials.py.
Run with PYTHONPATH=scripts and the two previously prepared input files.
"""

import argparse
import copy
import datetime as dt
import json
from pathlib import Path

import market_analogs
import market_panel
import market_potential
import market_refresh as mf
import market_track as mt
from market_prices import Market
from market_turns import classify


def replay(prices, frozen):
    quotes = Market(prices)
    tally = 0
    original_prior = small_prior = None
    transitions = changes = 0
    library = market_analogs.load()
    for gr in market_panel.load(frozen):
        day = gr["day"]
        # A missing sidecar must not change any entry/exit/filing event.
        ref = market_analogs.Reference(library, day)
        full = {r["t"]: r for r in gr["obs"]}
        for row in full.values():
            if row.get("wait"):
                continue
            if early := classify(row):
                row["early"] = early
            if market_potential.signal(row):
                prior = ref.inspect(row)
                row["step"] = market_potential.stage(row, (prior or {}).get("scale"))
        if original_prior:
            events = mt.changes(original_prior, full, day)
            assert events == mt.changes(small_prior, full, day)
            transitions += 1
            changes += len(events)
        original_prior = dict(asof=day, accounts=day, rows=full)
        saved = mf.checkpoint(original_prior, mf.overview(full))
        small_prior = mf.restore(json.loads(mf.encode(saved)))
        assert not mt.changes(small_prior, full, day)
        rows = {x["t"]: x for x in gr["obs"] if "slot" in x}
        if not rows:
            continue
        names = (*mt.BENCHMARKS, *rows)

        def polled(i):
            return {
                t: dict(price=float(quotes.close[t][i]))
                for t in names
                if t in quotes.close and quotes.close[t][i] > 0
            }

        def local(day):
            return dt.datetime.fromisoformat(day + "T18:00:00").replace(tzinfo=mt.NY)

        seq = quotes.days.index(day)
        original = mt.ledger({}, local(day), day, rows, polled(seq))
        tag = day[:7]
        baseline = copy.deepcopy(original)
        due = quotes.days[seq + 1]
        assert original[tag]["expected"] == due
        prev = {"asof": day, "rows": rows}
        history = mt.confirm_recovered(
            {quotes.days[i]: polled(i) for i in range(seq + 1, seq + 5)}, prev, rows, quotes.days[seq + 5]
        )
        assert history == mt.confirm_recovered(
            {quotes.days[i]: polled(i) for i in range(seq + 1, seq + 5)},
            small_prior,
            rows,
            quotes.days[seq + 5],
        )
        collected = mt.ledger(
            original, local(quotes.days[seq + 5]), quotes.days[seq + 5], rows, polled(seq + 5), history=history
        )
        mf.verify_observations(original, collected)
        first = mt.ledger(original, local(quotes.days[seq + 5]), quotes.days[seq + 5], rows, polled(seq + 5))
        assert all(v["stop"] == "late" for v in first[tag]["positions"].values())
        for i in range(seq + 1, len(quotes.days)):
            mt.update_cohort(baseline[tag], quotes.days[i], rows, polled(i))
            if i == seq + 5:
                assert baseline[tag] == collected[tag]
            if i % 60 == 0:
                mf.verify_observations(original, baseline)
        mf.verify_observations(original, baseline)
        e = baseline[tag]
        for t, p in e["positions"].items():
            if "start" in p:
                assert p["start"] == due and p["entry"] == quotes.close[t][seq + 1]
            for n, j in p.get("marks", {}).items():
                if "gain" in j:
                    k = quotes.days.index(j["day"])
                    assert (
                        abs(100 * (quotes.close[t][k] / quotes.close[t][seq + 1] - 1) - j["gain"]) < 0.00051
                    ), (t, j, 100 * (quotes.close[t][k] / quotes.close[t][seq + 1] - 1))
                    tally += 1
        print(day, len(rows), e["expected"], len(history), tally)
    print("all matured marks and delayed initial prices pass", tally)
    print("same alerts with only a compact prior", transitions, changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prices", type=Path)
    parser.add_argument("frozen", type=Path)
    replay(**vars(parser.parse_args()))
