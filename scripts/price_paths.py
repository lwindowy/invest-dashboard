"""Rebuild normalized weekly paths for the named historical examples only.

The paths are measured after filing. They are never inputs to selection,
ratios, comparison firms or the matched fundamental study.
"""
import argparse
import csv
from datetime import date, timedelta
import json
import math
from pathlib import Path


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def weeks(day):
    return day - timedelta(days=day.weekday())


def weekly(daily):
    """Last observed close of each week. No fill from an earlier week."""
    by_week = {}
    seen = set()
    for r in daily:
        day = date.fromisoformat(r["date"])
        value = float(r["close"])
        if day in seen or not positive(value):
            raise ValueError("unusable daily price")
        seen.add(day)
        monday = weeks(day)
        if monday not in by_week or by_week[monday][0] < day:
            by_week[monday] = (day, value)
    return {k: v[1] for k, v in by_week.items()}


def prepare(case, issuer, nvda, end):
    t = case["ticker"]
    start = date.fromisoformat(case["asof"])
    receipt = case["closes"][t]
    if (start.weekday() != 4 or issuer["cik"] != receipt["cik"] or issuer.get("splits") is None
            or issuer.get("currency") != "USD"):
        raise ValueError("unexpected issuer, date or split history")
    first = weeks(start)
    if start.year < 2020:
        if t != "NVDA" or start + timedelta(weeks=156) >= date(2021, 7, 20):
            raise ValueError("check historic split basis")
        daily = nvda
        basis = receipt["basis"]
    else:
        daily = {}
        for stamp, price in issuer["price_weekly"]:
            monday = date.fromisoformat(stamp)
            if monday in daily:
                raise ValueError("repeated week")
            daily[monday] = price
        basis = math.prod(split["ratio"] for split in issuer["splits"] if split["date"] > str(start))
    if (not positive(daily.get(first)) or not positive(basis)
            or abs(daily[first] * basis - receipt["raw"] * receipt["basis"]) > .0051):
        raise ValueError(f"unmatched case close {t} {start}")
    path = []
    for index in range(157):
        if start + timedelta(weeks=index) > end:
            break
        price = daily.get(first + timedelta(weeks=index))
        if not positive(price):
            raise ValueError(f"missing week in {t} {start}")
        path.append(round(100 * price / daily[first], 4))
    return path


def describe(index, start, end):
    """Price-only changes and peak-to-trough loss at weekly closing frequency."""
    if (len(index) != min(156, (end-start).days // 7) + 1 or index[0] != 100
            or not all(map(positive, index))):
        raise ValueError("invalid weekly coverage")
    result = {}
    for horizon in (52, 156):
        if len(index) <= horizon:
            continue
        top = high = low = 0
        worst = 0
        for i, current in enumerate(index[:horizon+1]):
            if current > index[top]:
                top = i
            change = current / index[top] - 1
            if change < worst:
                worst = change
                high, low = top, i
        value = index[horizon] - 100
        result[str(horizon)] = dict(gain=round(value, 2), drawdown=round(worst*100, 2),
                                    peak=high, trough=low, bottom=round(min(index[:horizon+1])-100, 2))
    return dict(periods=result, path=index)


def run(prices, financials, daily, out):
    from inflection_replay import END
    records = json.loads(prices.read_text(encoding="utf-8"))
    companies = json.loads(financials.read_text(encoding="utf-8"))["companies"]
    with daily.open(newline="", encoding="utf-8") as f:
        nvda = weekly(csv.DictReader(f))
    lines = []
    for item in records["examples"]:
        path = prepare(item, companies[item["ticker"]], nvda, END)
        describe(path, date.fromisoformat(item["asof"]), END)
        lines.append(dict(t=item["ticker"], asof=item["asof"], path=path))
    out.write_text("[\n" + ",\n".join(json.dumps(x, separators=(",", ":"), allow_nan=False)
                                        for x in lines) + "\n]\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("prices", "financials", "daily", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    run(args.prices, args.financials, args.daily, args.out)
