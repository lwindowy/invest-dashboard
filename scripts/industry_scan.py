"""Compare public issuers once per CIK. No buy signals, scores or automatic approvals.

Offline: python scripts/industry_scan.py --folder site/data
"""
import argparse
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

import daily_review
import company_research as research
import contract_demand
import management_review
import emerging
import hidden
import industry_track
import sec
import research_filings
import research_signals
import trailing_value
import review_prices as prices
from review_prices import finite, positive, recent

VERSION = 1
MIN_PEERS = 3
DISCOUNT = 20
EVENTS = {k: sec.ITEMS[k] for k in research_filings.ITEMS}
MIN_BASE = 10_000_000
MAX_AGE = 150
ACC = re.compile(r"\d{10}-\d{2}-\d{6}")
# This is a navigation aid. Pricing always uses a narrower, predetermined comparison group.
INDUSTRIES = [
    (1, 9, "농림·어업"), (10, 14, "자원·광업"), (15, 17, "건설"),
    (20, 21, "식품·담배"), (22, 27, "섬유·목재·인쇄"), (28, 28, "화학·의약"),
    (29, 32, "정유·소재"), (33, 34, "금속"), (35, 35, "기계·컴퓨터"),
    (36, 36, "전자·전기"), (37, 37, "운송 장비"), (38, 38, "의료·정밀기기"),
    (39, 39, "기타 제조"), (40, 47, "운송"), (48, 48, "통신"),
    (49, 49, "공공서비스"), (50, 51, "도매"), (52, 59, "소매·외식"),
    (60, 67, "금융·부동산"), (70, 72, "숙박·생활 서비스"), (73, 73, "소프트웨어·기업 서비스"),
    (75, 79, "레저·기타 서비스"), (80, 80, "의료 서비스"), (81, 89, "교육·전문 서비스"),
]


def industry(code):
    if isinstance(code, str) and re.fullmatch(r"\d{4}", code):
        return next((label for lo, hi, label in INDUSTRIES if lo <= int(code[:2]) <= hi), "기타")
    return "업종 미확인"


def current(data, universe, today):
    return (bool(universe.get("rows")) and universe.get("fetched") == str(today) and not universe.get("stale")
            and universe.get("quarter") == hidden.label(hidden.quarter(today))
            and not (data.get("dailyReview") or {}).get("paused"))


def context(universe, mapping, today):
    # An old file can explain a prior observation, never create a new one.
    ids, filings, sp = prices.issuers(universe, mapping if not mapping.get("stale") else {},
                                      today, filing_days=MAX_AGE)
    duplicates = Counter(r.get("cik") for r in universe.get("rows", []))
    rows = {t: r for t, r in filings.items() if duplicates[r["cik"]] == 1
            and ACC.fullmatch(str(r.get("acc", ""))) and recent(r.get("end"), today, MAX_AGE)
            and r.get("tag") in hidden.SALES and positive(r.get("base"))
            and finite(r.get("sales")) and r["sales"] >= 0 and finite(r.get("growth"))
            and abs(r["growth"] - (r["sales"] / r["base"] - 1) * 100) <= .011}
    sic = (universe.get("sic") or {}) if universe.get("sicQuarter") == universe.get("quarter") else {}
    groups = {t: prices.comparison(t, ids, rows, sp, sic) for t in rows}
    return ids, rows, groups, sic


def growth(r):
    """Two consecutive year-on-year comparisons, never a sequential quarterly growth rate."""
    if not positive(r.get("sales")) or r["base"] < MIN_BASE or r["growth"] < 15:
        return False
    if not all(finite(r.get(k)) for k in ("prior", "op", "old")):
        return None
    return daily_review.core(r)


def quotes(data, screen, ids, today):
    pool = {}
    if not screen.get("stale") and recent(screen.get("fetched"), today):
        for r in screen.get("rows", []):
            t = r.get("ticker")
            if t in ids and (q := prices.quote(t, ids[t], r, today, "스크리너")):
                pool[t] = q
    for source in (data.get("reviewPrices") or {}, data.get("industryCache") or {}):
        for t, q in source.get("quotes", {}).items():
            if (t not in ids or q.get("ticker") != t or q.get("cik") != ids[t]
                    or not prices.valid(q, today)):
                continue
            prev = pool.get(t, {})
            if (q["asof"], positive(q.get("fpe"))) > (prev.get("asof", ""), positive(prev.get("fpe"))):
                pool[t] = q
    return pool


def valuation(t, group, pool):
    q = pool.get(t, {})
    peers = [pool[p] for p in group["peers"] if p in pool and pool[p]["asof"] == q.get("asof")
             and positive(pool[p].get("fpe"))]
    out = dict(group=group["group"], basis=group["basis"], possible=len(group["peers"]),
               peers=[p["ticker"] for p in peers])
    # Money-losing companies can still have observable sales multiples and negative
    # cash yields. Compare each against its own same-day sample, never P/E voters.
    dated = [pool[p] for p in group["peers"] if p in pool and q and pool[p]["asof"] == q["asof"]]
    if dated:
        out["dated"] = [p["ticker"] for p in dated]
    for key, field, valid in (("ps", "sales", positive), ("fcf_yield", "cash", finite)):
        values = [p[key] for p in dated if valid(p.get(key))]
        if len(values) >= MIN_PEERS and valid(q.get(key)):
            mid = median(values)
            out[field + "Basis"] = dict(count=len(values), median=mid,
                                        gap=round(100 * (1 - q[key] / mid) if key == "ps" else q[key] - mid, 3))
    if len(peers) < MIN_PEERS or not positive(q.get("fpe")):
        return out
    typical = median(p["fpe"] for p in peers)
    gap = 100 * (1 - q["fpe"] / typical)
    out.update(median=typical, gap=round(gap, 3), cheap=gap >= DISCOUNT - 1e-9,
               # EPS hurdle if price is flat and the multiple converges over 3 years.
               hurdle=round(100 * ((q["fpe"] / typical) ** (1 / 3) - 1), 2))
    # Leave out each peer once, retaining the original minimum sample in every calculation.
    if len(peers) > MIN_PEERS:
        checks = [100 * (1 - q["fpe"] / median(p["fpe"] for p in peers if p is not omit))
                  for omit in peers]
        out.update(lowGap=round(min(checks), 3), highGap=round(max(checks), 3),
                   robust=min(checks) >= DISCOUNT - 1e-9)
    # Use the same P/E peer set. Never choose the metric or firms after seeing the result.
    yields = [p["fcf_yield"] for p in peers if finite(p.get("fcf_yield"))]
    if len(yields) >= MIN_PEERS and finite(q.get("fcf_yield")):
        out["medianYield"] = median(yields)
        out["cashSupport"] = q["fcf_yield"] > 0 and q["fcf_yield"] >= out["medianYield"]
    return out


def capitalizations(mapping, ids, today):
    """Use a dated close with confirmed issuer, share count and matching market cap."""
    if mapping.get("stale") or not recent(mapping.get("asof"), today):
        return {}
    members = {x["t"]: x.get("cik") for x in (mapping.get("universe") or {}).get("rows", [])}
    if not recent((mapping.get("universe") or {}).get("fetched"), today):
        return {}
    result = {}
    for row in mapping.get("rows", []):
        if len(row) < 5 or not positive(row[4]):
            continue
        t, cap = row[0], row[4]
        quote = mapping.get("closes", {}).get(t) or {}
        shares = mapping.get("shares", {}).get(t) or {}
        if (t in ids and quote.get("cik") == ids[t] == members.get(t)
                and quote.get("asof") == mapping["asof"] and positive(quote.get("price"))
                and recent(shares.get("fetched"), today) and positive(shares.get("v"))
                and abs(shares["v"] * quote["price"] / cap - 1) <= .005):
            result[t] = cap
    return result


def quarterly_comparison(t, rows, group, caps, asof):
    """Exploration only. No annualization, no validation of forward P/E from one quarter."""
    r = rows[t]
    if t not in caps or not positive(r["sales"]) or r.get("scopeConflict"):
        return None
    end = dt.date.fromisoformat(r["end"])
    peers = {x: caps[x] / rows[x]["sales"] for x in group["peers"] if x in caps and x in rows
             and not rows[x].get("scopeConflict") and positive(rows[x]["sales"]) and abs((end - dt.date.fromisoformat(rows[x]["end"])).days) <= 31}
    if len(peers) < MIN_PEERS:
        return None
    typical = median(peers.values())
    multiple = caps[t] / r["sales"]
    return dict(asof=asof, multiple=multiple, median=typical, peers=peers,
                gap=round(100 * (1 - multiple / typical), 3))


def review_metrics(data, rows):
    state = data.get("dailyReview") or {}
    records = [r for group in state.get("bySector", {}).values() for r in group.get("results", [])]
    records += list(state.get("notes", {}).values()) + state.get("results", [])
    result = {}
    for rec in records:
        t = rec.get("ticker")
        if not prices.matches(rec, rows.get(t)) or (rec.get("scale") or {}).get("end") != rows[t]["end"]:
            continue
        if rec.get("metrics"):
            result[t] = rec["metrics"].copy()
    for t, extra in (data.get("issuerResearch") or {}).items():
        if t in result and prices.matches(dict(extra, ticker=t), rows[t]):
            result[t].update(extra.get("capital") or {})
    return result


def financials(r, metrics, extra):
    out = {k: metrics[k] for k in ("liquidity", "cash", "dilution", "dilutedChange", "margin")
           if finite(metrics.get(k))}
    if positive(r.get("sales")) and finite(r.get("op")):
        out["opMargin"] = 100 * r["op"] / r["sales"]
        if finite(r.get("old")):
            out["improvement"] = out["opMargin"] - 100 * r["old"] / r["base"]
    if out.get("dilution", -100) > -100:
        out["perShare"] = 100 * ((1 + r["growth"] / 100) / (1 + out["dilution"] / 100) - 1)
    flows = metrics.get("flows") or {}
    if flows.get("end") == r["end"] and flows.get("cash") == out.get("cash"):
        for k in ("sbcPct", "conversion", "fcf"):
            if finite(flows.get(k)):
                out[k] = flows[k]
    if extra.get("acc") == r["acc"] and extra.get("cik") == r["cik"]:
        for k in ("liabilitiesPct", "cashBalance", "equity"):
            if finite(extra.get(k)):
                out[k] = extra[k]
    return out


def management(data, t, cik, today):
    """Keep attributed people and filing events separate from capital allocation proxies."""
    cache = data.get("industryCache") or {}
    profile = (data.get("stocks", {}).get(t) or {}).get("profile") or {}
    edgar = data.get("sec") or {}
    co = edgar.get("companies", {}).get(t) or {}
    out = {}
    if co.get("cik") == cik:
        date = profile.get("checked") or profile.get("updated")
        if profile.get("ticker") == t and recent(date, today, 365):
            people = []
            sources = profile.get("sources") or []
            for officer in profile.get("management", [])[:5]:
                urls = [sources[i-1].get("url") for i in officer.get("src", [])
                        if type(i) is int and 1 <= i <= len(sources)]
                if any(urls) and officer.get("name") and officer.get("role"):
                    people.append(dict(name=officer["name"], role=officer["role"], url=next(url for url in urls if url)))
            if people:
                out.update(people=people, peopleDate=date)
        if recent(edgar.get("fetched"), today, 90):
            events = []
            for doc in co.get("filings", []):
                items = [s for s in doc.get("items", []) if s in EVENTS.values() or s == "재무제표 정정"]
                if items and recent(doc.get("date"), today, 90):
                    codes = [k for k, label in EVENTS.items() if label in items]
                    events.append(dict(date=doc["date"], url=doc.get("url"), items=items, codes=codes,
                                       acc=doc.get("acc"), form=doc.get("form")))
            out.update(events=events, eventDate=edgar["fetched"], partial=True)
            records = [x for x in co.get("insider", []) if recent(x.get("date"), today, 90)
                       and recent(x.get("filed"), today, 90) and x.get("code") in ("P", "S")]
            if records and not co.get("form4_amended"):
                out["trades"] = dict(buy=sum(x["code"] == "P" for x in records),
                                     sell=sum(x["code"] == "S" for x in records),
                                     plan=sum(x["code"] == "S" and x.get("planned") is True for x in records))
    team = cache.get("teams", {}).get(t, {})
    if (team.get("cik") == cik and team.get("date", "") > out.get("peopleDate", "")
            and recent(team.get("date"), today, 30)):
        out.update(people=team["people"], peopleDate=team["date"])
    disclosure = cache.get("governance", {}).get(t, {})
    if (disclosure.get("cik") == cik and recent(disclosure.get("eventDate"), today, 7)
            and disclosure["eventDate"] >= out.get("eventDate", "")):
        out.update(disclosure)
        out.pop("partial", None)
    return out


def evaluate(row, q, today):
    """A failed check cannot be cancelled by a strong result elsewhere."""
    v, f, board = row["value"], row["financial"], row["management"]
    risks, missing = [], []
    if row.get("scopeConflict"):
        return "review", ["연결 매출과 일부 매출이 달라 원문 대조 필요"], []
    if row["industry"] == "금융·부동산":
        if v.get("group") == "AI 클라우드 인프라" and v.get("possible", MIN_PEERS) < MIN_PEERS:
            return "special", [f'AI 클라우드 비교사가 {v["possible"]}곳으로 최소 {MIN_PEERS}곳에 못 미쳐 할인 판정을 보류합니다.'], []
        return "special", ["금융·부동산은 자본 규제나 임대 현금흐름 등 별도 기준 필요"], []
    if row["industry"] == "업종 미확인":
        missing.append("업종 분류")
    if row["growthPass"] is None:
        missing.append("두 분기 성장과 영업이익률")
    if "cheap" not in v:
        missing.append("같은 날 양수 선행 PER 비교")
    if (v.get("basis") or "").startswith("SEC"):
        missing.append("실제 사업이 유사한 비교군")
    if v.get("cheap"):
        if "robust" not in v:
            missing.append("비교사 한 곳 제외 후 할인 유지 여부")
        elif not v["robust"]:
            risks.append("비교사 한 곳을 빼면 할인 폭이 20% 미만인 경우가 있음")
    if "medianGrowth" not in v:
        missing.append("비교사 동기 실적 대조")
    elif ("opMargin" in f and row["growth"] < v["medianGrowth"]
          and f["opMargin"] < v["medianMargin"]):
        risks.append("성장률과 영업이익률이 모두 비교사 중앙값 미만")
    if v.get("cashSupport") is None:
        missing.append("비교사 잉여현금흐름 수익률")
    elif not v["cashSupport"]:
        risks.append("잉여현금흐름 수익률이 양수이면서 비교 중앙값 이상인 조건 미달")
    if finite(q.get("fcf_yield")) and q["fcf_yield"] <= 0:
        risks.append("시가총액 대비 잉여현금흐름 0% 이하")
    tests = [
        ("cash", "누적 영업현금흐름", lambda n: n > 0, "0 이하"),
        ("liquidity", "유동비율", lambda n: n >= 1.2, "1.2배 미만"),
        ("liabilitiesPct", "부채총계 / 자산", lambda n: 0 <= n <= 80, "80% 초과 또는 음수"),
        ("margin", "매출총이익률 변화", lambda n: n >= -2, "−2%p 미만"),
        ("dilution", "기본 주식 수 증가율", lambda n: n <= 10, "10% 초과"),
        ("perShare", "주당 매출 증가율", lambda n: n >= 10, "10% 미만"),
    ]
    for k, label, predicate, fail in tests:
        if k not in f:
            missing.append(label)
        elif not predicate(f[k]):
            risks.append(f"{label} {fail}")
    if "dilutedChange" not in f:
        missing.append("희석 주식 수 변화")
    if "sbcPct" not in f:
        missing.append("주식 보상 비중")
    if f.get("dilutedChange", 0) > 10:
        risks.append("희석 주식 수 10% 초과 증가")
    if f.get("sbcPct", 0) > 15:
        risks.append("누적 주식 보상 비용이 매출의 15% 초과")
    if f.get("equity", 1) <= 0:
        risks.append("자본총계 0 이하")
    if f.get("fcf", 1) <= 0:
        risks.append("공시 누적 잉여현금흐름 0 이하")
    track = row.get("track") or {}
    if track.get("matched"):
        if track.get("conversion", 100) < 70:
            risks.append("최근 3개년 영업현금흐름이 순이익의 70% 미만")
        if track.get("positiveYears", 3) < 2:
            risks.append("최근 3개년 중 잉여현금흐름 흑자가 2회 미만")
        if track.get("sbcPct", 0) > 15:
            risks.append("최근 3개년 주식 보상이 누적 매출의 15% 초과")
    if not track.get("matched") or not {"conversion", "positiveYears"} <= track.keys():
        missing.append("최근 3개년 현금 창출력")
    if not board.get("people") or not recent(board.get("peopleDate"), today, 120):
        missing.append("최근 경영진 명단")
    if board.get("partial") or not recent(board.get("eventDate"), today, 2):
        missing.append("최근 임원·감사 관련 공시 점검")
    if not recent((board.get("proxy") or {}).get("date"), today, 450):
        missing.append("주주총회 위임장 자료")
    for event in board.get("events", []):
        for item in event["items"]:
            if item in ("재무제표 정정", "기존 재무제표 신뢰 철회", "파산·법정관리", "감사인 변경", "상장유지 관련 통지"):
                risks.append(item + " 공시 확인 필요")
            elif item == "임원·이사 변동":
                missing.append("임원 변동·보상 공시 내용")
            elif item in (EVENTS["2.03"], EVENTS["3.02"]):
                missing.append(item + " 공시의 조건")
    for event in row.get("book", {}).get("events", []):
        for code, label in zip(event["codes"], event["names"]):
            if code in {"1.03", "3.01", "4.01", "4.02"}:
                risks.append(label + " 공시 확인 필요")
            elif code == "5.02":
                missing.append("임원 변동·보상 공시 내용")
            elif code in ("2.03", "3.02"):
                missing.append(label + " 공시의 조건")
    if not row["growthPass"] or not v.get("cheap"):
        status = "other"
    elif risks:
        status = "risk"
    elif missing:
        status = "incomplete"
    else:
        status = "research"
    return status, list(dict.fromkeys(risks)), list(dict.fromkeys(missing))


def build(data, universe, mapping, screen, today, prepared=None, statements=None):
    ids, rows, groups, sic = prepared or context(universe, mapping, today)
    quote_ids = ids.copy()
    # Foreign issuers can be named operational peers without a US-GAAP 10-Q.
    # Require the same CIK from both financials and EDGAR, and no symbol collision.
    for symbol, cik in research.CLOUD.items():
        c = research.reference(statements, dict(t=symbol, cik=cik), today)
        edgar = data.get("sec") or {}
        if (c and symbol not in ids and not any(r.get("t") == symbol for r in universe.get("rows", []))
                and recent(edgar.get("fetched"), today, 90)
                and (edgar.get("companies", {}).get(symbol) or {}).get("cik") == cik):
            quote_ids[symbol] = cik
    pool = quotes(data, screen, quote_ids, today) if recent(universe.get("fetched"), today) else {}
    metrics = review_metrics(data, rows)
    caps = capitalizations(mapping, ids, today) if recent(universe.get("fetched"), today) else {}
    for symbol, cap in caps.items():
        # A verified map close allows a scenario, never a fabricated forecast or P/E.
        close = mapping["closes"][symbol]
        prev = pool.get(symbol) or {}
        if not prev or prev.get("asof", "") < close["asof"]:
            pool[symbol] = dict(ticker=symbol, cik=ids[symbol], price=close["price"],
                                asof=close["asof"], market_cap=cap, source="S&P 500 일봉")
        elif (prev["asof"] == close["asof"] and not positive(prev.get("market_cap"))
              and abs(prev["price"] / close["price"] - 1) < .0001):
            pool[symbol] = dict(prev, market_cap=cap, capSource="S&P 500 일봉")
    extra = (data.get("industryCache") or {}).get("facts", {})
    themes = data.get("sectors") or daily_review.sector_catalog()
    members = [set(x["pool"]) for x in themes]
    fresh = current(data, universe, today)
    results, peer_sets = [], {}
    for t, r in rows.items():
        facts = extra.get(t, {})
        if (facts.get("cik") != r["cik"] or facts.get("acc") != r["acc"] or facts.get("end") != r["end"]
                or not recent(facts.get("checked"), today, MAX_AGE)):
            facts = {}
        m = {**metrics.get(t, {}), **(facts.get("metrics") or {})}
        code = sic.get(str(r["cik"]))
        group = groups[t]
        if research.CLOUD.get(t) == r["cik"]:
            group = dict(group="AI 클라우드 인프라", basis="사업 분야 · 전환 단계와 리스 구조 차이",
                         peers=[s for s, cik in research.CLOUD.items() if t != s and quote_ids.get(s) == cik])
        peer_sets[t] = group["peers"]
        detail = dict(t=t, name=r.get("name") or t, cik=r["cik"], end=r["end"], acc=r["acc"],
                      industry=industry(code), sic=code, themes=[i for i, ts in enumerate(members) if t in ts],
                      sales=r["sales"], base=r["base"], growth=r["growth"], prior=r.get("prior"),
                      growthPass=growth(r), value=valuation(t, group, pool),
                      financial=financials(r, m, facts), management=management(data, t, r["cik"], today))
        if r.get("scopeConflict"):
            detail.update(scopeConflict=True, growthPass=None)
        if detail["industry"] not in ("금융·부동산", "업종 미확인"):
            trigger = emerging.signal(r)
            if trigger:
                detail["signal"] = trigger
        history = industry_track.evaluate(facts.get("annual", []), today)
        if history:
            detail["track"] = dict(history, checked=facts.get("checked"), matched=True)
        elif statements and recent(statements.get("fetched"), today, MAX_AGE):
            company = statements.get("companies", {}).get(t) or {}
            ref = industry_track.reference(r, company, today)
            if ref:
                detail["track"] = dict(ref, checked=statements["fetched"], matched=False)
        if detail["industry"] not in ("금융·부동산", "업종 미확인"):
            trial = quarterly_comparison(t, rows, group, caps, mapping.get("asof"))
            if trial:
                detail["quarterValue"] = trial
        # Compare profitability on the priced subset only, within approximately one month.
        matched = [rows[p] for p in detail["value"]["peers"] if p in rows and positive(rows[p]["sales"])
                   and not rows[p].get("scopeConflict") and finite(rows[p].get("op")) and
                   abs((dt.date.fromisoformat(rows[p]["end"]) - dt.date.fromisoformat(r["end"])).days) <= 31]
        if len(matched) >= MIN_PEERS:
            detail["value"].update(medianGrowth=median(p["growth"] for p in matched),
                                   medianMargin=median(100 * p["op"] / p["sales"] for p in matched),
                                   matched=[p["t"] for p in matched])
        company = research.reference(statements, detail, today)
        if advance := research_signals.demand(detail, facts.get("advances"), today):
            detail["demand"] = advance
        if contracts := contract_demand.build(detail, r, facts.get("obligations"), research.EVENTS.get(r["cik"]), today):
            detail["obligations"] = contracts
        for kind, field in (("quarter", "outlooks"), ("year", "annualOutlooks")):
            goals = management_review.execution(detail, company, today, kind=kind, receipts=data.get("outlookReceipts"),
                                                 extra=data.get("guidanceUpdates"), receipt=research.EVENTS.get(r["cik"]))
            if goals:
                detail[field] = goals
                detail.setdefault("execution", {})[kind] = management_review.summarize(goals)
        evidence = research.build(data, detail, r, facts, company, statements, today, pool.get(t, {}))
        if owner := management_review.owner_outcomes(evidence, company):
            evidence["owner"] = owner
        operations = research.peers(r, group, rows)
        if operations:
            evidence["peers"] = operations
        if evidence:
            detail["book"] = evidence
        status, risks, missing = evaluate(detail, pool.get(t, {}), today)
        detail["status"] = "paused" if status == "research" and not fresh else status
        # Only store the longer checklist for intersections. Other rows explain why the first gates failed.
        if risks:
            detail["risks"] = risks
        if missing and status != "other":
            detail["missing"] = missing
        results.append(detail)
    by_ticker = {r["t"]: r for r in results}
    for r in results:
        comparison = trailing_value.relative(r, peer_sets[r["t"]], by_ticker)
        book = r.get("book", {})
        if comparison:
            book["relative"] = comparison
        quality = len(book.get("checks", {}).get("clear", []))
        if quality == 8 and r["industry"] not in ("금융·부동산", "업종 미확인"):
            trailing = book.get("ttm", {})
            book["priceChecks"] = trailing_value.price_checks(trailing, comparison)
            if clue := trailing_value.value_clue(r.get("signal"), quality, trailing, comparison):
                book["clue"] = clue
    stats = dict(count=len(results), growth=sum(x["growthPass"] is True for x in results),
                 comparable=sum("cheap" in x["value"] for x in results),
                 both=sum(x["status"] in ("paused", "research", "risk", "incomplete") for x in results),
                 salesCompared=sum("quarterValue" in x for x in results),
                 emerging=sum(bool(x.get("signal")) for x in results),
                 psCompared=sum("salesBasis" in x["value"] for x in results),
                 research=sum(x["status"] == "research" for x in results),
                 excluded=len(universe.get("rows", [])) - len(results))
    return dict(version=VERSION, generated_at=data["generated_at"], day=str(today), fresh=fresh,
                quarter=universe.get("quarter"), fetched=universe.get("fetched"), listed=universe.get("listed"),
                themes=[x["name"] for x in themes], stats=stats, rows=results, quotes=pool,
                demand=dict(research_signals.sectors(results, today), contracts=contract_demand.study(results),
                            contractPeers=contract_demand.paired_study(results)),
                advanceStudy=json.loads(Path(__file__).with_name("demand_study.json").read_text(encoding="utf-8"))
                if str(today) >= "2026-09-30" else None,
                longStudy=json.loads(Path(__file__).with_name("exit_study.json").read_text(encoding="utf-8"))
                if str(today) >= "2026-09-30" else None,
                replay=json.loads(Path(__file__).with_name("inflection_study.json").read_text(encoding="utf-8")))


def save(folder, result):
    path = folder / "industry-scan.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    temp.replace(path)
    return dict(version=VERSION, fresh=result["fresh"], **result["stats"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("site/data"))
    args = parser.parse_args()

    def load(name):
        path = args.folder / (name + ".json")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    import financials as statements_module
    dashboard = load("dashboard")
    day = dt.date.fromisoformat(dashboard["reviewDay"])
    universe = load("hidden")
    if universe:
        hidden.correct_scope(universe)
    statements = statements_module.reconcile(load("financials"), day)
    print(save(args.folder, build(dashboard, universe, load("map"), load("screener"), day, statements=statements)))
