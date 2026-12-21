"""Do remaining performance obligations lead the next quarter's sales?

The comparison uses each original filing once. Only direct quarterly sales
with the same accounting tag qualify. Annual totals never become Q4 sales.
"""
import json
from datetime import date
from pathlib import Path
from statistics import median

from demand_study import match_pairs
from research_signals import ACC, change
from review_prices import finite, positive, recent

TAG = "RevenueRemainingPerformanceObligation"
REVENUE = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues")
HISTORY = json.loads((Path(__file__).resolve().parents[1] / "config/performance_obligations.json").read_text())


def gap(a, b):
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def only(items):
    return items[0] if len(items) == 1 else None


def matches(docs, current, low, high):
    return only([d for d in docs if low <= gap(current["end"], d["end"]) <= high and d["filed"] < current["filed"]])


def growth(current, old):
    a, b = current.get("quarter"), (old or {}).get("quarter")
    # A discontinued operation or even a change in rounding can rebase sales.
    # Test acceleration only when the report's prior figure matches the original.
    if (a and b and b == current.get("prior") and a[0] == b[0] and a[0] in (0, 1)
            and positive(a[1]) and positive(b[1])):
        return change(a[1], b[1])


def compare(docs, today):
    """Reject duplicate endpoints, late comparatives and future filings."""
    rows = [d for d in docs if d["filed"] <= str(today) and ACC.fullmatch(d["acc"])
            and 0 <= gap(d["filed"], d["end"]) <= 150]
    unique = [d for d in rows if sum(x["end"] == d["end"] or x["acc"] == d["acc"] for x in rows) == 1]
    results = []
    for d in unique:
        old = matches(unique, d, 355, 375)
        if not old or not positive(old.get("rpo")) or not finite(d.get("rpo")) or d["rpo"] < 0:
            continue
        result = dict(end=d["end"], filed=d["filed"], acc=d["acc"], now=d["rpo"], before=old["rpo"],
                      previous=old["end"], oldAcc=old["acc"], oldFiled=old["filed"],
                      rate=change(d["rpo"], old["rpo"]), growth=growth(d, old))
        if result["growth"] is not None:
            result["gap"] = round(result["rate"]-result["growth"], 2)
            later = only([x for x in unique if 75 <= gap(x["end"], d["end"]) <= 105
                          and d["filed"] < x["end"] <= x["filed"]])
            if later and later.get("quarter") and later["quarter"][0] == d["quarter"][0]:
                prior = matches(unique, later, 355, 375)
                outcome = growth(later, prior)
                if outcome is not None and prior["filed"] < d["filed"]:
                    result.update(nextEnd=later["end"], nextFiled=later["filed"], nextAcc=later["acc"],
                                  nextOldAcc=prior["acc"], nextGrowth=outcome,
                                  change=round(outcome-result["growth"], 2))
        results.append(result)
    return sorted(results, key=lambda x: x["end"])


def build(row, original, live, receipt, today):
    """Only an exact accession can confirm a new result. Historical series never overwrite the scan."""
    if row.get("scopeConflict"):
        return []
    saved = HISTORY.get(row["t"], {})
    docs = []
    if saved.get("cik") == row["cik"]:
        docs = [d for d in saved["rows"] if d["end"] <= row["end"]]
        if any(x["acc"] != row["acc"] for x in docs if x["end"] == row["end"]):
            return []
        if any(x.get("quarter") and x["quarter"][1] != row["sales"] for x in docs if x["acc"] == row["acc"]):
            return []
    if (receipt and receipt.get("cik") == row["cik"] and receipt["acc"] == row["acc"] and receipt["filed"] <= str(today)
            and original["tag"] in REVENUE and not any(x["end"] == row["end"] for x in docs)):
        tag = REVENUE.index(original["tag"])
        docs.append(dict(acc=row["acc"], filed=receipt["filed"], end=row["end"],
                         quarter=[tag, row["sales"]], prior=[tag, original["base"]]))
    history = compare(docs, today)
    if isinstance(live, list) and len(live) == 9:
        cik, end, filed, tag, amount, prev, old_filed, acc, old = live
        if (cik == row["cik"] and end == row["end"] and tag == TAG and finite(amount) and amount >= 0
                and positive(old) and recent(filed, today, 150) and 0 <= gap(filed, end) <= 150
                and recent(prev, today, 525) and recent(old_filed, today, 525)
                and 0 <= gap(old_filed, prev) <= 150 and 355 <= gap(end, prev) <= 375
                and ACC.fullmatch(acc) and row["acc"] != acc):
            rate = change(amount, old)
            history = [p for p in history if p["end"] != end]
            history.append(dict(end=end, filed=filed, acc=row["acc"], now=amount, before=old, previous=prev,
                                oldAcc=acc, oldFiled=old_filed, rate=rate, growth=row["growth"],
                                gap=round(rate-row["growth"], 2), live=True))
    return history


def study(rows):
    """Share of faster subsequent growth, alongside missing outcomes and issuer counts."""
    groups = []
    for ahead in (True, False):
        cohort = [(r["cik"], p) for r in rows for p in r.get("obligations", [])
                  if "gap" in p and (p["gap"] > 0) == ahead]
        paired = [(cik, p["change"]) for cik, p in cohort if "change" in p]
        groups.append(dict(total=len(cohort), n=len(paired), companies=len({x for x, _ in paired}),
                           faster=sum(x > 0 for _, x in paired),
                           median=round(median(x for _, x in paired), 2) if paired else None))
    return groups


def paired_study(rows):
    """Same SIC, similar dates and growth. Match before checking either outcome.

    Keep every chosen accession pair so the UI can export failed matches too.
    An outcome must be later than both companies' initial filings.
    """
    samples = []
    for r in rows:
        sic = r.get("sic")
        if not isinstance(sic, str) or len(sic) != 4 or not sic.isdigit() or sic == "0000":
            continue
        for p in r.get("obligations", []):
            if "gap" not in p:
                continue
            end, filed = (date.fromisoformat(p[k]) for k in ("end", "filed"))
            samples.append((r["cik"], sic, filed.year, p["gap"], p.get("change"), end, p["growth"], filed, p))
    pairs = []
    differences = []
    for a, b in match_pairs(samples):
        left, right = a[-1], b[-1]
        pair = [left["acc"], right["acc"]]
        if (a[4] is not None and b[4] is not None and
                max(left["filed"], right["filed"]) < min(left["nextEnd"], right["nextEnd"])):
            difference = round(a[4]-b[4], 2)
            differences.append(difference)
            pair.append(difference)
        pairs.append(pair)
    return dict(pairs=pairs, n=len(differences), ahead=sum(x > 0 for x in differences),
                ties=differences.count(0), median=round(median(differences), 2) if differences else None)
