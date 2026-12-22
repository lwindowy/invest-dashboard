"""Non-overlapping quarterly accounts from immutable archived decisions.

This is an offline sensitivity study. No historical price result can affect
a rating, its weight or the subsequent list. All entry failures and unknown
terminal values remain visible, including for the broad-market controls.
"""

import argparse
import datetime as dt
import hashlib
import json
from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import fsum, isclose
from pathlib import Path

from market_compare import CONTROL_HASH, MASKS
from market_demand_inputs import DECISIONS
from market_outcomes import Outcomes, actions, observed, settlements
from market_panel import load
from market_prices import Market
from market_summary import COST, within, write
from market_units import load as units_from
from review_prices import finite

SLOTS = 20
COLUMNS = ["t", "cik", "acc", "mask", "status", "gain"]
SIMPLE = 16
ALL = 32
STRATEGIES = {**MASKS, "simple": SIMPLE, "all": ALL}
EXIT = {"reported", "cash", "cancel"}


def prepared(frozen, controls):
    source = controls.read_bytes()
    if hashlib.sha256(source).hexdigest() != CONTROL_HASH:
        raise ValueError("require the frozen matched lists")
    dates = json.loads(source)["main"]
    digest = hashlib.sha256()
    result = []
    for group, check in zip(load(frozen), dates, strict=True):
        digest.update(json.dumps(group, sort_keys=True, separators=(",", ":")).encode())
        if group["day"] != check["day"]:
            raise ValueError("mismatched dates")
        choices = {cik: flags for cik, flags, _, _ in check["rows"]}
        rows = []
        for x in group["obs"]:
            if "wait" in x:
                continue
            flags = choices.pop(x["cik"], 0)
            if bool(x.get("slot")) != bool(flags & 1) or bool(x.get("rank")) != bool(flags & 2):
                raise ValueError("mismatched original selection")
            mask = ALL | flags | (SIMPLE if within({"r": x}, "simple") else 0)
            rows.append((mask, {k: x[k] for k in ("cik", "t", "acc", "filed")}))
        if choices or len(rows) != check["total"] or len({r["cik"] for _, r in rows}) != len(rows):
            raise ValueError("incomplete list")
        result.append((group["day"], sorted(rows, key=lambda item: item[1]["cik"])))
    if digest.hexdigest() != DECISIONS or len(result) != 16:
        raise ValueError("use original quarterly decisions")
    return result


def observations(schedule, engine):
    market = engine.market
    days = market.days
    starts = [bisect_right(days, day) for day, _ in schedule]
    starts.append(bisect_left(days, "2026-03-10") + 1)
    periods = []
    for (day, rows), a, b in zip(schedule, starts[:-1], starts[1:], strict=True):
        if not 0 < a < b < len(days) or days[a - 1] != day:
            raise ValueError("missing decision day")
        prices = {}
        for t in ("SPY", "QQQ"):
            values = market.close[t][a : b + 1]
            if not (values > 0).all():
                raise ValueError("incomplete benchmark")
            prices[t] = observed(values)["gain"]
        audits = []
        for mask, x in rows:
            z = engine.result(x, a, b)
            audits.append([x["t"], x["cik"], x["acc"], mask, z["status"], z.get("gain")])
        periods.append(dict(day=day, start=days[a], end=days[b], prices=prices, rows=audits))
    return periods


def trade(balance, positions, target, cost):
    """Solve net = balance - cost * sum(abs(target * net - old)).

    For a long-only unlevered account the Lipschitz constant is at most
    the one-way fee rate. No rounding to whole shares or cents internally.
    """
    if (
        not 0 <= cost <= 0.01
        or not finite(balance)
        or balance < 0
        or any(not finite(w) or w < 0 for w in target.values())
        or fsum(target.values()) > 1 + 1e-12
        or any(not finite(v) or v < 0 for v in positions.values())
        or fsum(positions.values()) > balance + 1e-8
    ):
        raise ValueError("invalid account or target exposure")
    sells = fsum(v for k, v in positions.items() if k not in target)
    changes = [(w, positions.get(k, 0)) for k, w in target.items()]
    net = balance
    for _ in range(12):
        volume = sells + fsum(abs(w * net - old) for w, old in changes)
        new = balance - cost * volume
        if isclose(new, net, abs_tol=1e-12, rel_tol=1e-14):
            return new, volume
        net = new
    raise ValueError("fee calculation did not converge")


def plan(period, key):
    selected = [r for r in period["rows"] if r[3] & STRATEGIES[key]]
    n = len(selected)
    if key == "basket" and n > SLOTS:
        raise ValueError("too many positions")
    unit = 1 / (SLOTS if key == "basket" else n or 1)
    entered = [r for r in selected if r[4] != "entry"]
    result = {(t, cik): (unit, gain, status) for t, cik, _, _, status, gain in entered}
    if len(result) != len(entered):
        raise ValueError("duplicate holding")
    return result, n


def track(periods, key, *, cost=COST, missing=0, benchmark=None, omit=()):
    balance = peak = 100.0
    positions = {}
    ledger = []
    worst = 0.0
    for i, p in enumerate(periods):
        if i and periods[i - 1]["end"] != p["start"]:
            raise ValueError("non-contiguous trading days")
        if key in ("SPY", "QQQ"):
            active, n = {key: (1.0, p["prices"][key], "close")}, 1
        else:
            active, n = plan(p, key)
            if omit:
                active = {k: v for k, v in active.items() if k[1] not in omit}
        exposure = fsum(x[0] for x in active.values())
        if benchmark:
            active = {benchmark: (exposure, p["prices"][benchmark], "close")} if exposure else {}
            n = len(active)
        targets = {k: x[0] for k, x in active.items()}
        net, volume = trade(balance, positions, targets, cost)
        cash = net * (1 - exposure)
        positions = {}
        unknown = cleared = 0
        for k, (w, gain, status) in active.items():
            if gain is None:
                if status == "close" or status in EXIT:
                    raise ValueError("known settlement lacks a gain")
                unknown += 1
                gain = missing
            if not finite(gain) or gain < -100:
                raise ValueError("invalid gain")
            final = net * w * (1 + gain / 100)
            if status in EXIT:
                cash += final
                cleared += 1
            elif final:
                positions[k] = final
        after = cash + fsum(positions.values())
        if i == len(periods) - 1:
            after, close = trade(after, positions, {}, cost)
            volume += close
        peak = max(peak, after)
        worst = min(worst, after / peak - 1)
        ledger.append(
            dict(
                n=n,
                entered=len(active),
                unknown=unknown,
                exits=cleared,
                invested=round(100 * exposure, 6),
                amount=round(volume, 6),
                fees=round(cost * volume, 6),
                gain=round((after / balance - 1) * 100, 6) if balance else None,
                balance=round(after, 6),
            )
        )
        balance = after
    days = (dt.date.fromisoformat(periods[-1]["end"]) - dt.date.fromisoformat(periods[0]["start"])).days
    if days <= 0:
        raise ValueError("insufficient study period")
    return dict(
        value=round(balance, 6),
        annual=round(((balance / 100) ** (365.2425 / days) - 1) * 100, 6),
        drawdown=round(worst * 100, 6),
        periods=ledger,
    )


def contributors(periods, key):
    """Ex post, sum each issuer's gross contribution at the original weights.

    Leave each removed weight in cash even if the list was fully invested.
    Rankings are computed once, without an optimization over subsets.
    """
    impacts = defaultdict(float)
    symbols = {}
    for p in periods:
        active, _ = plan(p, key)
        for (t, cik), (w, gain, _) in active.items():
            if gain is not None:
                impacts[cik] += w * gain
                symbols[cik] = t
    biggest = sorted((c for c in impacts if impacts[c] > 0), key=lambda c: (-impacts[c], c))[:3]
    return dict(
        leaders=[[symbols[c], c, round(impacts[c], 6)] for c in biggest],
        exclude=track(periods, key, omit=biggest)["value"],
        single=track(periods, key, omit=biggest[:1])["value"],
    )


def run(periods):
    methods = {}
    for key in STRATEGIES:
        methods[key] = dict(
            flat=track(periods, key),
            loss=track(periods, key, missing=-100),
            gross=track(periods, key, cost=0),
            weighted=track(periods, key, benchmark="SPY"),
            influence=contributors(periods, key),
        )
    return dict(
        version=1,
        cost=COST,
        decisions=DECISIONS,
        controls=CONTROL_HASH,
        columns=COLUMNS,
        masks=STRATEGIES,
        quarters=periods,
        methods=methods,
        spy=track(periods, "SPY"),
        qqq=track(periods, "QQQ"),
    )


def export(frozen, controls, quotes, panel, sec, exits, units, output):
    schedule = prepared(frozen, controls)
    ids = {x["cik"] for _, items in schedule for _, x in items}
    filings, splits = actions(panel, sec, ids)
    engine = Outcomes(Market(quotes), filings, splits, settlements(exits), units_from(units))
    result = run(observations(schedule, engine))
    write(output, result)
    for k, methods in result["methods"].items():
        print(k, {t: j.get("value", j) for t, j in methods.items()})
    print("SPY", result["spy"]["value"], "QQQ", result["qqq"]["value"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("frozen", "controls", "quotes", "panel", "sec", "exits", "units", "output"):
        cli.add_argument(k, type=Path)
    export(**vars(cli.parse_args()))
