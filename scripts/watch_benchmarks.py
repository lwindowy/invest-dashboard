"""Pre-committed comparisons for the next quarterly statement. No share-price or revenue forecast."""

from filing_backup import period_gap
from review_prices import finite, positive
from watch_case import amount
from watch_numbers import consecutive, growth
from watch_sources import iso, timestamp


def next_test(note):
    """Same quarter next year as the denominator. A contraction uses the prior sales level."""
    f = note["financial"]
    rows = f.get("quarters", [])[-5:]
    if not consecutive(rows, 5) or any(f.get(k) for k in ("blocked", "waiting", "mismatch", "newer", "aged")):
        return {}
    base, ref, *_, last = rows
    if (
        last.get("base") != base["end"]
        or last["end"] != f["end"]
        or not all(positive(q.get("revenue")) for q in (base, ref, last))
    ):
        return {}
    if not 355 <= period_gap(last["end"], base["end"]) <= 375:
        return {}
    # Keep full sales amounts as inputs and round only once, to the currency unit.
    factor = max(1, last["revenue"] / base["revenue"])
    if ref["revenue"] * factor < 1:
        return {}
    out = dict(
        end=f["end"],
        currency=f["currency"],
        kind=f["kind"],
        base=ref["end"],
        prior=ref["revenue"],
        growth=growth(last["revenue"], base["revenue"]),
        threshold=round(ref["revenue"] * factor),
        current=last["revenue"],
        denominator=base["revenue"],
    )
    if note.get("industry", {}).get("key") not in ("finance", "reit"):
        for k in ("margin", "fcf"):
            if finite(ref.get(k)):
                out[k] = ref[k]
    return out


def suitable(target, end):
    return 75 <= period_gap(end, target["end"]) <= 105 and 355 <= period_gap(end, target["base"]) <= 375


def guidance(note, target):
    """Management's own range remains independent from the trend comparison."""
    if target["currency"] != "USD":
        return {}
    matched = []
    for g in note.get("goals", {}).get("quarter", {}).get("latest", []):
        if not suitable(target, g["end"]) or g.get("conflict") or g.get("state") not in ("pending", "unknown"):
            continue
        latest = (g.get("revisions") or [g])[-1]
        if (
            not latest.get("url")
            or not latest.get("linked")
            or not positive(latest.get("low"))
            or not positive(latest.get("high"))
        ):
            continue
        lo, hi = latest["low"] * 1e6, latest["high"] * 1e6
        if lo >= hi:
            continue
        matched.append(
            dict(
                issued=latest["issued"],
                url=latest["url"],
                low=lo,
                high=hi,
                lowGrowth=growth(lo, target["prior"]),
                highGrowth=growth(hi, target["prior"]),
                position="above"
                if target["threshold"] > hi
                else "below"
                if target["threshold"] < lo
                else "within",
            )
        )
    return matched[0] if len(matched) == 1 else {}


def outcome(f, saved):
    """Do not score a benchmark set after close, a skipped quarter or a revised denominator."""
    saved_at = timestamp(saved["setAt"])
    q = f["quarters"][-1]
    end = q["end"]
    if (
        not saved_at
        or str(saved_at.date()) >= end
        or f["currency"] != saved["currency"]
        or not suitable(saved, end)
    ):
        return {}
    rows = f["quarters"][-5:]
    if not consecutive(rows, 5) or rows[-2]["end"] != saved["end"] or rows[0]["end"] != saved["base"]:
        return {}
    if (
        rows[0].get("revenue") != saved["prior"]
        or rows[-2].get("revenue") != saved["current"]
        or not finite(q.get("revenue"))
    ):
        return {}
    if len(f["quarters"]) >= 6 and f["quarters"][-6].get("revenue") != saved["denominator"]:
        return {}
    result = dict(
        setAt=saved["setAt"],
        end=end,
        threshold=saved["threshold"],
        actual=q["revenue"],
        gap=growth(q["revenue"], saved["threshold"]),
        currency=saved["currency"],
        priorSource=saved["kind"],
        source=f["kind"],
    )
    for key in ("fcf", "margin"):
        if finite(saved.get(key)) and rows[0].get(key) == saved[key] and finite(q.get(key)):
            result[key] = round(q[key] - saved[key], 2)
    return result


def compare(note, baseline, now):
    """Freeze on first observation. Re-evaluate only against that original benchmark."""
    f = note["financial"]
    old = baseline.get("nextTest") or {}
    end = f["end"]
    change = {}
    if old and old["end"] < end:
        baseline["previousTest"] = old
        baseline.pop("nextTest", None)
        baseline.pop("lastComparison", None)
        old = {}
    prior = baseline.get("previousTest") or {}
    if prior:
        actual = outcome(f, prior)
        if actual:
            note["priorTest"] = actual
            if baseline.get("lastComparison") != actual:
                c = actual["currency"]
                caption = "직전 분석의 매출 기준 대비"
                text = f"{caption} {actual['gap']:+.1f}% · 당시 기준 {amount(actual['threshold'], c)} · 실제 {amount(actual['actual'], c)}"
                change = dict(kind="benchmark", text=text)
                if url := (f.get("document") or {}).get("url"):
                    change["url"] = url
                baseline["lastComparison"] = actual
    current = next_test(note)
    if current:
        if old:
            # A correction or change of accounting basis is not a new pre-commitment.
            if any(
                current[k] != old[k] for k in ("currency", "end", "base", "prior", "current", "denominator")
            ):
                note["revisedTest"] = True
                return change
        else:
            old = baseline["nextTest"] = dict(current, setAt=iso(now))
        note["nextTest"] = dict(old, guidance=guidance(note, old))
    return change
