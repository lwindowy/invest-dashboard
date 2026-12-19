"""Daily research shortlist. Uses public SEC data only, never portfolio notes."""
import datetime as dt
import json
import math
from pathlib import Path
from statistics import median

from hidden import read
from sector_radar import expand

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


def sector_catalog():
    return json.loads(Path(__file__).with_name("sectors.json").read_text())


def rotate(state, day, sectors, pool):
    # The first successful snapshot starts day one. Repeated refreshes keep the same batch.
    if state.get("date") != day or "index" not in state:
        index = (state.get("index", -1)+1) % len(sectors)
        state.update(date=day, index=index, results=[], sector=sectors[index]["name"])
    group = sectors[state["index"]]
    history = state.setdefault("history", {}).setdefault(group["name"], {})
    by_symbol = {r["t"]: r for r in pool}
    rows = [by_symbol[t] for t in dict.fromkeys(group["pool"]) if t in by_symbol]
    def priority(r):
        old = history.get(r["t"])
        return (0 if old and old["acc"]!=r["acc"] else 1 if not old else 2,
                old["day"] if old else "")
    rows.sort(key=priority)
    state["available"] = len(rows)
    extra = group.get("extra",{})
    # Preserve the exploration order (unseen, then least recently attempted).
    outside = [by_symbol[t] for t in group["pool"] if t in extra and t in by_symbol][:3]
    base = [r for r in rows if r["t"] not in extra]
    return base[:DAY_LIMIT-len(outside)]+outside, history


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
                margin=100*(gross/r["sales"]-prior/r["base"]) if r["sales"] and gross is not None and prior is not None else None)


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
    return "조건부 검토", " · ".join(weak or [lane(r) or "실적 변동"])+" · 원인과 회복 근거 필요"


def run(data, previous, universe, today, get=read, reviews=None):
    day = today.isoformat()
    sectors = data["sectors"] = sector_catalog()
    prior = (previous or {}).get("dailyReview", {})
    monday = (today-dt.timedelta(days=today.weekday())).isoformat()
    # Only record observed runs. Missing weeks must never become zero-pick weeks.
    weeks = data["discoveryWeeks"] = dict((previous or {}).get("discoveryWeeks", {}))
    if not weeks:
        # On upgrade even last week's feed may still be available.
        for p in (previous or {}).get("discoveries", []):
            if p.get("status") != "approved" or p["date"] > day:
                continue
            date = dt.date.fromisoformat(p["date"])
            start = (date - dt.timedelta(days=date.weekday())).isoformat()
            legacy = weeks.setdefault(start, dict(days={}, picks=[]))["picks"]
            if len(legacy) < 3 and all(x["ticker"] != p["ticker"] for x in legacy):
                legacy.append(dict(p, observed=day))
    week = weeks.get(monday, {})
    picks = list(week.get("picks", []))
    days = dict(week.get("days", {}))
    weeks[monday] = dict(days=days, picks=picks)
    days.setdefault(day, "paused")
    data["discoveries"] = picks
    state = data["dailyReview"] = dict(prior)
    if universe.get("fetched") != day or not universe.get("rows"):
        state["paused"] = "최신 SEC 자료 대기"
        return []
    state.pop("paused", None)
    pool = universe["rows"]
    sic = universe.get("sic", {})
    expand(sectors, universe, state, today)
    scope = {t for group in sectors for t in group["pool"]}
    candidates = {r["acc"]:r for r in pool if r["t"] in scope and
                  0 <= (today-dt.date.fromisoformat(r["end"])).days <= 150}
    by_symbol = {r["t"]:r["acc"] for r in candidates.values()}
    for group in sectors:
        for firm in group["firms"]:
            firm["acc"] = by_symbol.get(firm["t"])
    done = state["done"] = {k:v for k,v in prior.get("done", {}).items() if k in candidates}
    selected, history = rotate(state,day,sectors,candidates.values())
    for group in sectors:
        group["available"] = sum(t in by_symbol for t in group["pool"])
    if state["results"]:
        selected = []
    for r in selected:
        old = history.get(r["t"])
        kind = "첫 검토" if not old else "새 공시" if old["acc"]!=r["acc"] else "재점검"
        item = dict(ticker=r["t"], acc=r["acc"], lane=lane(r) or "산업 후보", kind=kind)
        if r["t"] in sectors[state["index"]]["extra"]:
            item["explore"] = sectors[state["index"]]["extra"][r["t"]]
        try:
            m = metrics(r, get(FACTS % r["cik"]))
            code = sic.get(str(r["cik"]))
            peers = [x["growth"] for x in pool if code and sic.get(str(x["cik"])) == code
                     and x["cik"] != r["cik"] and x.get("tag") == r["tag"]
                     and abs((dt.date.fromisoformat(x["end"])-dt.date.fromisoformat(r["end"])).days)<=31]
            status, reason = decide(r,m,peers)
            item.update(status=status, reason=reason, metrics=m)
            done[r["acc"]] = status
            history[r["t"]] = dict(day=day, acc=r["acc"])
        except Exception:
            if item.get("explore"):
                history[r["t"]] = dict(day=day, acc=r["acc"])
            done.pop(r["acc"], None)
            item.update(status="수집 실패", reason="다음 심사 때 재시도")
        state["results"].append(item)
    state["remaining"] = sum(t in by_symbol and t not in history for t in sectors[state["index"]]["pool"])
    previous_day = state.setdefault("bySector", {}).get(state["sector"], {})
    state["bySector"][state["sector"]] = dict(previous_day if previous_day.get("date")==day else {}, date=day, results=state["results"])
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
        group = next((g for g in sectors if g["name"]==review.get("sector") and r["t"] in g["pool"]),None)
        if not group or not review.get("edge") or not review.get("bottleneck"):
            continue
        picks.append(dict(review, observed=day, cik=r["cik"]))
        notices.append(review)
        data["alerts"].insert(0,dict(id=day+":discovery:"+r["acc"],kind="기업 발굴",level="info",
            ticker=r["t"],title=r["t"]+" · 새 검토 후보",detail=review["reason"],at=data["generated_at"]))
    results = state["results"]
    if results:
        days[day] = "partial" if any(x["status"] == "수집 실패" for x in results) else "ok"
    return notices
