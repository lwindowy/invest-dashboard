"""Daily research shortlist. Uses public SEC data only, never portfolio notes."""
import datetime as dt
import json
import math
from pathlib import Path
from statistics import median

from hidden import read

DAY_LIMIT = 20
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json"
SALES = "RevenueFromContractWithCustomerExcludingAssessedTax"


def core(r):
    return (r.get("tag") in (SALES, "Revenues") and r["base"] >= 10_000_000
            and r["growth"] >= 15 and r["prior"] is not None and r["prior"] >= 10
            and r["op"] is not None and r["old"] is not None
            and r["op"] > 0 and r["op"]/r["sales"] > r["old"]/r["base"])


def lane(r):
    if core(r):
        return "성장"
    if (r.get("tag") not in (SALES, "Revenues") or r["base"] < 10_000_000
            or None in (r["prior"], r["op"], r["old"]) or r["sales"] <= 0):
        return None
    if r["op"] < 0 and r["old"] < r["op"] and r["growth"] >= 10:
        return "적자 축소"
    if r["prior"] >= 15 and r["growth"] >= -10 and r["old"] > 0:
        return "둔화 점검"
    return None


def select_batch(remaining, retries):
    # First attempts before retries, then fill unused slots across categories.
    groups = {"성장": 12, "둔화 점검": 5, "적자 축소": 3}
    def rank(r):
        growth = r["prior"] if lane(r) == "둔화 점검" else r["growth"]
        return retries.get(r["acc"], ""), -min(growth,100), r["cik"]
    ordered = sorted(remaining, key=rank)
    selected = []
    for group, limit in groups.items():
        selected.extend([r for r in ordered if lane(r)==group and r["acc"] not in retries][:limit])
    return (selected + [r for r in ordered if r not in selected])[:DAY_LIMIT]


def metrics(r, facts):
    if int(facts["cik"]) != r["cik"]:
        raise ValueError("CIK mismatch")
    gaap = facts["facts"]["us-gaap"]
    end = dt.date.fromisoformat(r["end"])

    def value(tag, period="instant", year=0):
        unit = "shares" if tag.endswith("Basic") else "USD"
        values = []
        for x in gaap.get(tag, {}).get("units", {}).get(unit, []):
            if x["accn"] != r["acc"] or not math.isfinite(x["val"]):
                continue
            day = dt.date.fromisoformat(x["end"])
            if abs((end-day).days-365*year) > (10 if year else 0):
                continue
            days = (day-dt.date.fromisoformat(x.get("start", x["end"]))).days
            if period == "quarter" and not 79 <= days <= 101:
                continue
            if period == "instant" and days:
                continue
            if period == "ytd" and not 79 <= days <= 376:
                continue
            values.append((days, x["val"]))
        if not values:
            return None
        longest = max(values)[0]
        unique = {v for d, v in values if d == longest}
        return unique.pop() if len(unique) == 1 else None

    assets, debts = value("AssetsCurrent"), value("LiabilitiesCurrent")
    shares = "WeightedAverageNumberOfSharesOutstandingBasic"
    new, old = value(shares, "quarter"), value(shares, "quarter", 1)
    gross, prior = value("GrossProfit", "quarter"), value("GrossProfit", "quarter", 1)
    return dict(liquidity=assets/debts if assets is not None and debts and debts > 0 else None,
                cash=value("NetCashProvidedByUsedInOperatingActivities", "ytd"),
                dilution=100*(new/old-1) if new and old and min(new, old)>0 else None,
                margin=100*(gross/r["sales"]-prior/r["base"]) if gross is not None and prior is not None else None)


def decide(r, m, industry):
    checks = [
        ("cash", lambda v: v > 0, "누적 영업현금흐름"),
        ("liquidity", lambda v: v >= 1.2, "유동비율"),
        ("dilution", lambda v: v <= 10, "주식 수 증가율"),
        ("margin", lambda v: v >= -2, "매출총이익률 변화"),
    ]
    for key, bound, title in [("liquidity", lambda x: x < .9, "유동비율 0.9 미만"),
                              ("dilution", lambda x: x > 20, "주식 수 증가 20% 초과"),
                              ("margin", lambda x: x < -6, "매출총이익률 6%p 초과 하락")]:
        if m[key] is not None and bound(m[key]):
            return "보류", title
    missing = [title for key, _, title in checks if m[key] is None]
    if len(industry) < 3:
        missing.append("업종 비교 표본")
    if missing:
        return "자료 부족", " · ".join(missing)+" 미확인"
    gap = r["growth"]-median(industry)
    weak = [title for key, test, title in checks if not test(m[key])]
    if gap < 10:
        weak.append("업종 대비 성장")
    if not weak and core(r):
        return "정성 검토", "재무 통과 · 경쟁우위와 가격 검증 필요"
    # Recheck only one weak financial metric. A sector-wide downturn may also depress growth.
    risks = sum(not test(m[key]) for key, test, _ in checks)
    if (risks > 1
            or (m["cash"] <= 0 and m["liquidity"] < 2) or gap < -10):
        return "보류", " · ".join(weak)+" 점검 필요"
    return "조건부 검토", " · ".join(weak or [lane(r)])+" · 원인과 회복 근거 필요"


def run(data, previous, universe, today, get=read, reviews=None):
    day = today.isoformat()
    prior = (previous or {}).get("dailyReview", {})
    monday = (today-dt.timedelta(days=today.weekday())).isoformat()
    picks = [p for p in (previous or {}).get("discoveries", []) if monday <= p["date"] <= day]
    data["discoveries"] = picks
    state = data["dailyReview"] = dict(prior)
    if universe.get("fetched") != day or not universe.get("rows"):
        state["paused"] = "최신 SEC 자료 대기"
        return []
    state.pop("paused", None)
    pool = universe["rows"]
    sic = universe.get("sic", {})
    candidates = {r["acc"]: r for r in pool if lane(r) and
                  0 <= (today-dt.date.fromisoformat(r["end"])).days <= 150}
    done = state["done"] = {k:v for k,v in prior.get("done", {}).items() if k in candidates}
    if prior.get("date") != day:
        state.update(date=day, results=[])
    remaining = [r for k,r in candidates.items() if k not in done]
    retries = state["retry"] = {k:v for k,v in prior.get("retry", {}).items() if k in candidates}
    remaining = select_batch(remaining, retries)
    for r in remaining[:max(0,DAY_LIMIT-len(state["results"]))]:
        item = dict(ticker=r["t"], acc=r["acc"], lane=lane(r))
        try:
            m = metrics(r, get(FACTS % r["cik"]))
            code = sic.get(str(r["cik"]))
            peers = [x["growth"] for x in pool if code and sic.get(str(x["cik"])) == code
                     and x["cik"] != r["cik"] and x.get("tag") == r["tag"]
                     and abs((dt.date.fromisoformat(x["end"])-dt.date.fromisoformat(r["end"])).days)<=31]
            status, reason = decide(r,m,peers)
            item.update(status=status, reason=reason, metrics=m)
            done[r["acc"]] = status
            retries.pop(r["acc"], None)
        except Exception:
            retries[r["acc"]] = day
            item.update(status="수집 실패", reason="다음 심사 때 재시도")
        state["results"].append(item)
    state["remaining"] = len(candidates)-len(done)
    state["queue"] = [dict(ticker=r["t"],acc=k) for k,r in candidates.items() if done.get(k)=="정성 검토"]
    state["conditional"] = [dict(ticker=r["t"],acc=k) for k,r in candidates.items()
                            if done.get(k)=="조건부 검토"]
    if reviews is None:
        reviews = json.loads(Path(__file__).with_name("research_reviews.json").read_text())
    notices = []
    for review in reviews:
        r = candidates.get(review["acc"])
        conditional = done.get(review["acc"])=="조건부 검토"
        if (not r or (not conditional and done.get(review["acc"])!="정성 검토")
                or (conditional and not (review.get("cause") and review.get("recovery")))
                or review.get("status")!="approved"
                or review.get("ticker")!=r["t"] or not monday<=review["date"]<=day
                or not all(review.get(k) for k in ("reason","counter","valuation","invalidate"))
                or not review.get("source","").startswith("https://www.sec.gov/Archives/edgar/data/%s/"%r["cik"])
                or any(p["ticker"]==r["t"] for p in picks) or len(picks)>=3):
            continue
        picks.append(review)
        notices.append(review)
        data["alerts"].insert(0,dict(id=day+":discovery:"+r["acc"],kind="기업 발굴",level="info",
            ticker=r["t"],title=r["t"]+" · 새 검토 후보",detail=review["reason"],at=data["generated_at"]))
    return notices
