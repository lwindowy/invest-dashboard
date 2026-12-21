"""Attribution after the selection step, using later, comparable filings.

An accounting outcome is independent of whether the closing quote or a
settlement is known. A negative terminal profit is a failed growth hurdle,
not an omitted observation. Never infer a CAGR from a negative baseline.
"""

from collections import defaultdict
from datetime import date
from statistics import median

import market_potential
from market_basis import diff, keep, mid
from review_prices import finite, positive

LAST = "2026-09-30"


def index(history, ids):
    table = defaultdict(list)
    for row in history:
        if row["cik"] in ids and "2023-01-01" <= row["filed"] <= LAST:
            table[(row["cik"], row["fp"], row["family"])].append(
                {
                    k: row[k]
                    for k in ("cik", "family", "end", "acc", "filed", "net", "op", "sales", "ttmMargin", "fcf")
                    if k in row
                }
            )
    return table


def cagr(value, base):
    if positive(value) and positive(base):
        return round(100 * ((value / base) ** (1 / 3) - 1), 2)


def pair(row, data, end, *, years=3):
    start = date.fromisoformat(row["end"])
    hits = [
        sample
        for sample in data.get((row["cik"], row["fp"], row["family"]), [])
        if row["filed"] < sample["filed"] <= min(end, LAST)
        and sample["end"] <= sample["filed"]
        and abs((date.fromisoformat(sample["end"]) - start).days - years * 365.25) <= 12
    ]
    return hits[0] if len(hits) == 1 else None


def check(row, match):
    if not match or not finite(match.get("net")) or not finite(row.get("net")):
        return None
    base, actual = row["net"], match["net"]
    case = (row.get("model", {}).get("cases") or [{}, {}])[1]
    earnings = cagr(actual, base)
    comparable = (
        positive(base)
        and case.get("mode") == "profit"
        and finite(case.get("need"))
        and finite(case.get("growth"))
    )
    operating = row["family"] == "business"
    return keep(
        acc=match["acc"],
        filed=match["filed"],
        end=match["end"],
        status=("profit" if base > 0 else "turn") if actual > 0 else ("loss" if base > 0 else "negative"),
        income=earnings,
        scale=market_potential.realized(row, match),
        factor=round(actual / base, 6) if positive(base) else None,
        sales=cagr(match.get("sales"), row.get("sales")) if operating else None,
        margin=diff(match.get("ttmMargin"), row.get("ttmMargin")) if operating else None,
        cashPositive=match["fcf"] > 0 if operating and finite(match.get("fcf")) else None,
        # Use the actual comparison in dollars. Display rounding must not change the result.
        needed=case.get("need") if comparable else None,
        assumed=case.get("growth") if comparable else None,
        enough=actual >= base * (1 + case["need"] / 100) ** 3 if comparable else None,
        realized=actual >= base * (1 + case["growth"] / 100) ** 3 if comparable else None,
    )


def attach(trials, archive):
    relevant = [g for g in trials if g["months"] == 36]
    data = index(archive, {x["r"]["cik"] for g in relevant for x in g["records"]})
    for trial in relevant:
        for item in trial["records"]:
            row = item["r"]
            value = check(row, pair(row, data, trial["end"]))
            if value:
                item["observed"] = value


def evaluate(items):
    known = [(x["observed"], x["z"].get("gain")) for x in items if "observed" in x]
    profit = [o for o, _ in known if "enough" in o]
    both = [(o, z >= 100 * (1.15**3 - 1)) for o, z in known if "enough" in o and finite(z)]
    same = [o for o in profit if "income" in o]
    cash = [o for o, _ in known if "cashPositive" in o]
    return keep(
        n=len(items),
        linked=len(known),
        positive=sum(o["status"] in ("profit", "turn") for o, _ in known),
        becamePositive=sum(o["status"] == "turn" for o, _ in known),
        unprofitable=sum(o["status"] in ("turn", "negative") for o, _ in known),
        sales=mid([o.get("sales") for o, _ in known]),
        margin=mid([o.get("margin") for o, _ in known]),
        cash=len(cash),
        cashPositive=sum(o["cashPositive"] for o in cash),
        comparable=len(profit),
        reached=sum(o["enough"] for o in profit),
        assumed=sum(o["realized"] for o in profit),
        negative=sum(o["status"] == "loss" for o in profit),
        same=len(same),
        forecast=round(median(o["assumed"] for o in same), 2) if same else None,
        actual=round(median(o["income"] for o in same), 2) if same else None,
        both=len(both),
        bothYes=sum(o["enough"] and hit for o, hit in both),
        onlyStock=sum(not o["enough"] and hit for o, hit in both),
        onlyEarnings=sum(o["enough"] and not hit for o, hit in both),
        neither=sum(not o["enough"] and not hit for o, hit in both),
    )
