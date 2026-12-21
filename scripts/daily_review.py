"""Daily research shortlist. Uses public SEC data only, never portfolio notes."""
import datetime as dt
import json
import math
import re
from copy import deepcopy
from pathlib import Path
from statistics import median

import capital_metrics
from emerging import SALES_TAGS, growth_rule as core
import fundamentals
import statement_scope
import sec
from hidden import read
from sector_radar import expand

DAY_LIMIT = 20
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json"
SALES = SALES_TAGS[0]


def lane(r):
    if core(r):
        return "성장"
    if (r.get("scopeConflict") or r.get("tag") not in SALES_TAGS or r["base"] < 10_000_000
            or None in (r["prior"], r["op"], r["old"]) or r["sales"] <= 0):
        return None
    if r["op"] < 0 and r["old"] < r["op"] and r["growth"] >= 10:
        return "적자 축소"
    if r["prior"] >= 15 and r["growth"] >= -10 and r["old"] > 0:
        return "둔화 점검"
    return None


def sector_catalog():
    return json.loads(Path(__file__).with_name("sectors.json").read_text())


def rotate(state, day, sectors, pool, compare=None):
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
    if compare and not state["results"] and state.get("korea", {}).get("date") != day:
        state["korea"] = compare(state["index"], dt.date.fromisoformat(day))
    korea = state.get("korea", {})
    count = min(len(korea["items"]), 2) if korea.get("date") == day else 0
    return base[:DAY_LIMIT-count-len(outside)] + outside, history


def metrics(r, facts):
    if int(facts["cik"]) != r["cik"]:
        raise ValueError("CIK mismatch")
    gaap = facts["facts"]["us-gaap"]
    end = dt.date.fromisoformat(r["end"])

    def value(tag, period="instant", year=0):
        unit = "shares" if tag.startswith("WeightedAverageNumber") else "USD"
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
            values.append((days, x["val"]))
        if not values:
            return None
        longest = max(values)[0]
        unique = {v for d, v in values if d == longest}
        return unique.pop() if len(unique) == 1 else None

    assets, debts = value("AssetsCurrent"), value("LiabilitiesCurrent")
    shares = "WeightedAverageNumberOfSharesOutstandingBasic"
    new, old = value(shares, "quarter"), value(shares, "quarter", 1)
    diluted = "WeightedAverageNumberOfDilutedSharesOutstanding"
    dil, last_dil = value(diluted, "quarter"), value(diluted, "quarter", 1)
    gross, prior = value("GrossProfit", "quarter"), value("GrossProfit", "quarter", 1)
    flows = capital_metrics.year_to_date(r, gaap)
    return dict(liquidity=assets/debts if assets is not None and debts and debts > 0 else None,
                cash=flows.get("cash"), flows=flows,
                dilutedChange=100*(dil/last_dil-1) if dil and last_dil and min(dil, last_dil)>0 else None,
                dilutedPremium=100*(dil/new-1) if new and dil and dil>=new>0 else None,
                dilution=100*(new/old-1) if new and old and min(new, old)>0 else None,
                margin=100*(gross/r["sales"]-prior/r["base"]) if r["sales"] and gross is not None and prior is not None else None)


def decide(r, m, industry):
    if r.get("scopeConflict") or r.get("tag") == "partial":
        return "자료 부족", "연결 매출 범위 미확인"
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


PUBLIC_FIELDS = ("ticker", "acc", "sector", "source", "date", "reason", "counter", "valuation",
                 "invalidate", "edge", "bottleneck", "cause", "recovery")
REVIEWABLE = ("정성 검토", "조건부 검토")


def current_picks(previous, today):
    """Only already published approvals for this KST week survive a pause or retry."""
    monday = str(today - dt.timedelta(days=today.weekday()))
    prior = (previous or {}).get("discoveries") or []
    unique = {}
    for p in prior:
        if (isinstance(p, dict) and p.get("status") == "approved" and p.get("ticker")
                and isinstance(p.get("date"), str) and monday <= p["date"] <= str(today)):
            unique.setdefault(p["ticker"], p.copy())
    return list(unique.values())[:3]


def validated_review(review, candidates, state, sectors, monday, day):
    """Require the reviewed filing or its linked annual report, never an issuer-only URL."""
    if not isinstance(review, dict) or review.get("status") != "approved":
        return None
    required = set(PUBLIC_FIELDS) - {"cause", "recovery"}
    if not all(isinstance(review.get(key), str) and review[key].strip() for key in required):
        return None
    r = candidates.get(review["acc"])
    status = state["done"].get(review["acc"])
    if (not r or r.get("scopeConflict") or r.get("tag") == "partial"
            or status not in REVIEWABLE or review["ticker"] != r["t"]):
        return None
    if status == "조건부 검토":
        required.update(("cause", "recovery"))
        if not all(isinstance(review.get(k), str) and review[k].strip() for k in ("cause", "recovery")):
            return None
    date, sector = review["date"], review["sector"]
    try:
        if str(dt.date.fromisoformat(date)) != date or not monday <= date <= day or date < r["end"]:
            return None
    except ValueError:
        return None
    if not any(g["name"] == sector and r["t"] in g["pool"] for g in sectors):
        return None
    record = state["history"].get(sector, {}).get(r["t"])
    if not record or record["acc"] != r["acc"] or record["day"] > date:
        return None
    acc = r["acc"]
    if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc):
        return None
    source = review["source"]
    match = re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/([0-9]{1,10})/([0-9]{18})/"
                         r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:html?|txt))?", source, re.I)
    if not match or int(match[1]) != r["cik"]:
        return None
    if match[2] != acc.replace("-", ""):
        rows = state["bySector"].get(sector, {}).get("results", [])
        note = state.get("notes", {}).get(acc)
        if note and note["sector"] == sector and note["date"] <= date:
            rows = [*rows, note]
        if not any(item["ticker"] == r["t"] and item["acc"] == acc and
                   (item.get("annual") or {}).get("url") == source and
                   "0000-00-00" < (item["annual"].get("filed") or "") <= date for item in rows):
            return None
    return {"status": "approved", "cik": r["cik"], **{k: review[k].strip() for k in PUBLIC_FIELDS if k in required}}


def retain_notes(state, prior):
    """Keep a compact reference for queued firms after an industry batch rotates out."""
    wanted = {(r["ticker"], r["acc"]) for key in ("queue", "conditional") for r in state[key]}
    current = {(r["ticker"], r["acc"]) for g in state["bySector"].values()
               for r in g.get("results", []) if r.get("status") in REVIEWABLE}
    missing = wanted - current
    notes = {k: v for k, v in prior.get("notes", {}).items() if (v["ticker"], k) in missing}
    for sector, batch in prior.get("bySector", {}).items():
        for r in batch.get("results", []):
            if (r["ticker"], r["acc"]) not in missing or r.get("status") not in REVIEWABLE:
                continue
            if notes.get(r["acc"], {}).get("date", "") >= batch["date"]:
                continue
            fields = ("ticker", "acc", "cik", "status", "reason", "scale", "priorScale", "metrics", "comparison", "hn")
            annual = r.get("annual") or {}
            notes[r["acc"]] = dict(sector=sector, date=batch["date"],
                                   annual={k: annual[k] for k in ("url", "form", "filed", "checks", "evidence") if k in annual},
                                   **{k: r[k] for k in fields if k in r})
    state["notes"] = notes


def reconcile_scales(data, universe):
    """Correct the cached segment denominator only for the same verified, unchanged filing.

    Preserve the original numbers, decision, date, queue and history even on a paused day.
    Never apply a later filing, a correction to a different quarter or a new review.
    """
    frames = [r for r in universe.get("rows", []) if r.get("cik") == statement_scope.IREN
              and r.get("acc") == statement_scope.Q1]
    if len(frames) != 1 or not data.get("dailyReview"):
        return
    r = frames[0]
    if (r.get("t") != "IREN" or r.get("tag") != statement_scope.TOTAL or r.get("scopeConflict")
            or r.get("end") != "2026-09-30" or r.get("growth") != -5
            or (r.get("sales"), r.get("base")) != (228_000_000, 240_000_000)):
        return
    state = deepcopy(data["dailyReview"])
    records = [item for group in state.get("bySector", {}).values() for item in group.get("results", [])]
    records += state.get("results", []) + list(state.get("notes", {}).values())
    for item in records:
        old = item.get("scale") or {}
        if (item.get("ticker") == r["t"] and item.get("acc") == r["acc"]
                and item.get("cik", r["cik"]) == r["cik"] and old.get("end") == r["end"]
                and old.get("growth") == 2757.14 and "priorScale" not in item):
            item.update(priorScale=old, scale=fundamentals.scale(r))
    data["dailyReview"] = state


def run(data, previous, universe, today, get=read, reviews=None, compare=None, companies=None):
    day = today.isoformat()
    sectors = data["sectors"] = sector_catalog()
    prior = (previous or {}).get("dailyReview", {})
    monday = (today-dt.timedelta(days=today.weekday())).isoformat()
    picks = current_picks(previous, today)
    data["discoveries"] = picks
    state = data["dailyReview"] = deepcopy(prior)
    if universe.get("stale") or universe.get("fetched") != day or not universe.get("rows"):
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
    # Keep incomplete work apart from the last published batch and its evidence. A retry can
    # only reuse the exact same issuers/filings on the same day, never yesterday's rotation.
    pending = state.pop("pending", {})
    if (pending.get("date") == day and pending.get("results") and
            pending.get("index") in range(len(sectors)) and
            sectors[pending["index"]]["name"] == pending.get("sector") and
            all((r := candidates.get(i["acc"])) and (r["t"], r["cik"]) == (i["ticker"], i.get("cik"))
                for i in pending["results"])):
        for field in ("date", "index", "sector", "korea", "results"):
            if field in pending:
                state[field] = pending[field]
        for item in state["results"]:
            if item.get("metrics"):
                done[item["acc"]] = item["status"]
        state.setdefault("history", {})[state["sector"]] = pending["history"]
    selected, history = rotate(state, day, sectors, candidates.values(), compare)
    korea = state.get("korea", {})
    for group in sectors:
        group["available"] = sum(t in by_symbol for t in group["pool"])
    # A retry must never change the original batch or consume a new slot.
    if not state["results"]:
        for r in selected:
            old = history.get(r["t"])
            kind = "첫 검토" if not old else "새 공시" if old["acc"]!=r["acc"] else "재점검"
            item = dict(ticker=r["t"], acc=r["acc"], cik=r["cik"], lane=lane(r) or "산업 후보", kind=kind)
            if r["t"] in sectors[state["index"]]["extra"]:
                item["explore"] = sectors[state["index"]]["extra"][r["t"]]
            state["results"].append(item)
    interrupted = False
    for item in state["results"]:
        if item.get("status") not in (None, "수집 실패"):
            continue
        attempts = item.get("factsAttempts", 1 if item.get("status") else 0)
        r = candidates.get(item["acc"])
        if attempts >= 2 or not r or r["t"] != item["ticker"] or item.get("cik", r["cik"]) != r["cik"]:
            continue
        if get is read and sec.stopped():
            interrupted = True
            break
        item["factsAttempts"] = attempts + 1
        try:
            m = metrics(r, get(FACTS % r["cik"]))
            code = sic.get(str(r["cik"]))
            peers = [x["growth"] for x in pool if code and sic.get(str(x["cik"])) == code
                     and not x.get("scopeConflict") and x["cik"] != r["cik"] and x.get("tag") == r["tag"]
                     and abs((dt.date.fromisoformat(x["end"])-dt.date.fromisoformat(r["end"])).days)<=31]
            status, reason = decide(r,m,peers)
            item.update(status=status, reason=reason, metrics=m)
            done[r["acc"]] = status
            history[r["t"]] = dict(day=day, acc=r["acc"])
        except Exception:
            if get is read and sec.stopped():
                item["factsAttempts"] = attempts
                interrupted = True
                break
            if item.get("explore"):
                history[r["t"]] = dict(day=day, acc=r["acc"])
            done.pop(r["acc"], None)
            item.update(status="수집 실패", reason="다음 갱신 때 한 번 더 확인" if not attempts else "당일 재시도 실패")
    if interrupted:
        published = data["dailyReview"] = deepcopy(prior)
        # Only a real attempt advances the retry budget. Never replace the queue's bySector
        # references with unfinished results or treat a rollover as a completed day.
        published.pop("pending", None)
        if any(item.get("factsAttempts") or item.get("metrics") for item in state["results"]):
            published["pending"] = dict(date=day, index=state["index"], sector=state["sector"],
                                        results=state["results"], korea=korea, history=history)
        published["paused"] = "SEC 재무 수집 중단 · 다음 갱신 때 계속"
        return []
    state["remaining"] = sum(t in by_symbol and t not in history for t in sectors[state["index"]]["pool"])
    previous_day = state.setdefault("bySector", {}).get(state["sector"], {})
    state["bySector"][state["sector"]] = dict(previous_day if previous_day.get("date")==day else {}, date=day, results=state["results"])
    if korea.get("date")==day:
        state["bySector"][state["sector"]]["korea"]=korea
    if reviews is None:
        reviews = json.loads(Path(__file__).with_name("research_reviews.json").read_text())
    notices = []
    # Even if a feed lost an entry, its previously observed slot cannot be issued again.
    observed = (previous or {}).get("weeklyAudit", {}).get(monday, {}).get("picks", [])
    reserved = {p["ticker"] for p in picks + observed}
    for submission in reviews:
        if len(reserved) >= 3:
            break
        review = validated_review(submission, candidates, state, sectors, monday, day)
        if not review or review["ticker"] in reserved:
            continue
        ticker = review["ticker"]
        reserved.add(ticker)
        picks.append(review)
        notices.append(review)
        data["alerts"].insert(0,dict(id=day+":discovery:"+review["acc"],kind="기업 발굴",level="info",
            ticker=ticker,title=ticker+" · 새 검토 후보",detail=review["reason"],at=data["generated_at"]))
    for key, status in zip(("queue", "conditional"), REVIEWABLE):
        state[key] = [dict(ticker=r["t"], acc=k, cik=r["cik"], end=r["end"], name=r.get("name"),
                           ttm=capital_metrics.trailing(r, (companies or {}).get(r["t"])))
                      for k, r in candidates.items()
                      if done.get(k) == status and r["t"] not in reserved]
    retain_notes(state, prior)
    return notices
