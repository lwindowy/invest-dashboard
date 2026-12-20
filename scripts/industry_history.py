"""Prospective research log independent of the weekly approval process.

Freeze the first priced observation per issuer and fiscal quarter. Both groups use
the same growth and data availability tests. Never infer investment returns.
"""
import datetime as dt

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
        if (key in outcomes or not fact or fact["tag"] != old["tag"] or old["acc"] == fact["acc"]
                or old["day"] >= str(today) or not finite(fact["sales"]) or fact["sales"] < 0):
            continue
        end = dt.date.fromisoformat(fact["end"])
        if end > today or abs((end - dt.date.fromisoformat(old["end"])).days - 365) > 10:
            continue
        margin = 100 * fact["op"] / fact["sales"] if finite(fact.get("op")) and fact["sales"] > 0 else None
        outcomes[key] = dict(seen=str(today), acc=fact["acc"], end=fact["end"], sales=fact["sales"], margin=margin)
    return dict(version=VERSION, asOf=str(today), samples=samples, outcomes=outcomes)
