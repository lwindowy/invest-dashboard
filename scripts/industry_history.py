"""Prospective research log independent of the weekly approval process.

Freeze the first priced observation per issuer and fiscal quarter. Both groups use
the same growth and data availability tests. Keep an independent first look
per issuer including those triggering neither screen. Never infer investment returns.
"""
import datetime as dt

import emerging

from review_prices import finite
from signal_study import anniversary

VERSION = 1


def observe(prior, scan, filings, today):
    if (prior.get("version", VERSION) != VERSION or prior.get("asOf", "") > str(today)
            or scan["day"] != str(today)):
        raise ValueError("산업별 비교 기록 버전 또는 날짜 확인 필요")
    if not scan["fresh"]:
        return prior
    samples = prior.get("samples", {}).copy()
    outcomes = prior.get("outcomes", {}).copy()
    for r in scan["rows"]:
        t, v = r["t"], r["value"]
        key = f'{r["cik"]}/{r["end"]}'
        if (key in samples or not r["growthPass"] or "cheap" not in v
                or r["status"] == "special" or r["industry"] == "업종 미확인"):
            continue
        q = scan["quotes"][t]
        samples[key] = dict(day=str(today), due=str(anniversary(today)), ticker=t, cik=r["cik"],
                            industry=r["industry"], end=r["end"], acc=r["acc"], tag=filings[t]["tag"],
                            sales=r["sales"], growth=r["growth"], margin=r["financial"].get("opMargin"),
                            price=q["price"], quoteDate=q["asof"], fpe=q["fpe"], group=v["group"],
                            peers=v["peers"], median=v["median"], cheap=v["cheap"], status=r["status"],
                            risks=r.get("risks", []), missing=r.get("missing", []))
    by_cik = {r["cik"]: r for r in filings.values()}
    for key, old in samples.items():
        fact = by_cik.get(old["cik"])
        if (key in outcomes or not fact or fact.get("scopeConflict") or fact["tag"] != old["tag"] or old["acc"] == fact["acc"]
                or old["day"] >= str(today) or not finite(fact["sales"]) or fact["sales"] < 0):
            continue
        end = dt.date.fromisoformat(fact["end"])
        if end > today or abs((end - dt.date.fromisoformat(old["end"])).days - 365) > 10:
            continue
        margin = 100 * fact["op"] / fact["sales"] if finite(fact.get("op")) and fact["sales"] > 0 else None
        outcomes[key] = dict(seen=str(today), acc=fact["acc"], end=fact["end"], sales=fact["sales"], margin=margin)
    # Keep unpriced inflections distinct from the growth + P/E cohort.
    signals = prior.get("signals", {}).copy()
    reviews = prior.get("signalReviews", {}).copy()
    for r in scan["rows"]:
        t = r["t"]
        key = f'{r["cik"]}/{r["end"]}'
        if not r.get("signal") or key in signals or t not in filings:
            continue
        if r["signal"] == "mix" and (r.get("book", {}).get("mix") or {}).get("archived"):
            continue  # An archived segment breakdown cannot start a live prospective sample.
        signals[key] = dict(day=str(today), ticker=t, cik=r["cik"], signal=r["signal"],
                            end=r["end"], tag=filings[t]["tag"], sales=r["sales"], acc=r["acc"],
                            growth=r["growth"], margin=r["financial"].get("opMargin"))
    for key, old in signals.items():
        fact = by_cik.get(old["cik"])
        if (not fact or key in reviews or fact.get("scopeConflict") or old["day"] >= str(today)
                or fact["tag"] != old["tag"] or old["acc"] == fact["acc"]
                or not finite(fact.get("sales")) or not finite(fact.get("op"))):
            continue
        end = dt.date.fromisoformat(fact["end"])
        if end > today or abs((end - dt.date.fromisoformat(old["end"])).days - 365) > 10:
            continue
        reviews[key] = dict(seen=str(today), acc=fact["acc"], end=fact["end"], sales=fact["sales"], op=fact["op"])
    return dict(version=VERSION, asOf=str(today), samples=samples, outcomes=outcomes,
                signals=signals, signalReviews=reviews, **capture(prior, scan["rows"], filings, today))


def capture(prior, rows, filings, today):
    """Forward test of the 3-year capture study, never seeded from historical examples.

    Observation dates are the dashboard's first successful reviews, not filing dates.
    Store the first recheck and the first subsequent detection separately, so repeated
    failures, a missed quarter and a company never rechecked remain distinguishable.
    """
    first = prior.get("firstLook", {}).copy()
    reviewed = prior.get("firstReturn", {}).copy()
    later = prior.get("firstDetection", {}).copy()
    outcomes = prior.get("thirdYear", {}).copy()
    day = str(today)

    def snapshot(r):
        # Use only the same observable operating rules as the frozen history.
        # Product mix, archive supplements and prices do not enter this experiment.
        return dict(day=day, ticker=r["t"], end=r["end"], acc=r["acc"], sales=r["sales"],
                    base=r["base"], prior=r.get("prior"), op=r["op"], old=r["old"],
                    growth=emerging.growth_rule(r), signal=emerging.signal(r))

    for item in rows:
        f = filings.get(item["t"])
        sic = str(item.get("sic") or "")
        if (not f or item["cik"] != f["cik"] or item["acc"] != f["acc"] or f.get("scopeConflict")
                or f["end"] > day or not sic.isdigit() or not 0 < int(sic) < 9000 or 6000 <= int(sic) < 6800
                or not all(finite(f.get(k)) for k in ("sales", "base", "growth", "op", "old"))
                or f["sales"] < 0 or f["base"] <= 0):
            continue
        key = str(f["cik"])
        if key not in first:
            if emerging.capture_eligible(f):
                first[key] = dict(snapshot(f), sic=sic, tag=f["tag"],
                                  due=str(anniversary(anniversary(anniversary(today)))))
            continue
        start = first[key]
        if (day <= start["day"] or f["tag"] != start["tag"] or f["acc"] == start["acc"]
                or f["end"] <= start["end"]):
            continue
        seen = dict(day=day, acc=f["acc"], end=f["end"], ticker=f["t"])
        if (not start["growth"] and not start["signal"] and key not in later
                and (today - dt.date.fromisoformat(start["day"])).days <= 365):
            reviewed.setdefault(key, seen)
            candidate = snapshot(f)
            if candidate["growth"] or candidate["signal"]:
                later[key] = candidate
        elapsed = (dt.date.fromisoformat(f["end"]) - dt.date.fromisoformat(start["end"])).days
        if abs(elapsed - 3 * 365) <= 11:
            outcomes.setdefault(key, dict(seen, sales=f["sales"], op=f["op"]))
    return dict(firstLook=first, firstReturn=reviewed, firstDetection=later, thirdYear=outcomes)
