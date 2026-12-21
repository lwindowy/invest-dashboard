"""Protect previously published history even if an upstream request returns HTTP 200."""
import argparse
import datetime as dt
import json
import math
from pathlib import Path

import market_refresh
import watch_checks


def load_dashboard(path):
    """A missing or truncated --prev is never permission to start over."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("generated_at"), str):
        raise ValueError(f"{path.name} 갱신 시각 없음")
    dt.datetime.fromisoformat(obj["generated_at"])
    for name in ("series", "watchlist"):
        if not isinstance(obj.get(name), dict) or not obj[name]:
            raise ValueError(f"{path.name} {name} 자료 없음")
    empty_watch = all(obj["watchlist"].get(market) == [] for market in ("us", "kr"))
    if not isinstance(obj.get("stocks"), dict) or (bool(obj["stocks"]) == empty_watch
            and (empty_watch or not watch_checks.no_quotes(obj))):
        raise ValueError(f"{path.name} 관심 목록과 종목 상세 자료 확인 필요")
    if not isinstance(obj.get("valuation", {}).get("history"), dict):
        raise ValueError(f"{path.name} 포워드 PER 이력 확인 필요")
    if not isinstance(obj.get("weeklyAudit", {}), dict):
        raise ValueError(f"{path.name} 주간 이력 확인 필요")
    return obj


def matching_chart(item, chart):
    """Require ordered, finite points ending at the dashboard's displayed observation."""
    if not isinstance(chart, dict) or not isinstance(item.get("value"), (int, float)):
        return False
    dates, values = chart.get("dates"), chart.get("values")
    if not isinstance(dates, list) or not isinstance(values, list) or len(dates) != len(values) or len(dates) < 2:
        return False
    if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        return False
    try:
        ordered = [dt.date.fromisoformat(d) for d in dates]
    except (TypeError, ValueError):
        return False
    return (dates[-1] == item.get("asof") and ordered == sorted(set(ordered))
            and math.isclose(values[-1], item["value"], rel_tol=0, abs_tol=0.5 * 10**-item.get("decimals", 4)))


def reuse_charts(series, history, previous):
    """Reuse only intact history matching the last observation, never a different release."""
    if not isinstance(previous, dict):
        return
    for key, item in series.items():
        old = previous.get(key)
        if item.get("stale") and key not in history and matching_chart(item, old):
            history[key] = dict(dates=old["dates"], values=old["values"])
            item["chart"] = True


def verify_stock_files(folder, data):
    """A partial export would mix price and financial inputs in the same calculator."""
    from ai_export import file_name

    def read(name):
        path = folder / name
        if not path.is_file():
            raise ValueError(f"{name} 누락")
        return json.loads(path.read_text(encoding="utf-8"))

    stamp = data["generated_at"]
    index = read("ai/index.json")
    if read("brief.json").get("generated_at") != stamp or index.get("generated_at") != stamp:
        raise ValueError("브리핑 또는 종목 색인 갱신 시각 불일치")
    tickers = [entry["ticker"] for entry in index.get("stocks", [])]
    if sorted(tickers) != sorted(data["stocks"]):
        raise ValueError("종목 색인과 대시보드의 목록 불일치")
    for ticker in tickers:
        stock = read("ai/" + file_name(ticker))
        if stock.get("ticker") != ticker or (stock.get("about") or {}).get("generated_at") != stamp:
            raise ValueError(f"{ticker} 종목 또는 갱신 시각 불일치")
        quote = stock.get("price") or {}
        if any(quote.get(k) != data["stocks"][ticker].get(k) for k in ("price", "asof")):
            raise ValueError(f"{ticker} 주가 또는 기준일 불일치")
    if data.get("watchResearch"):
        for market, rows in data["watchlist"].items():
            for row in rows:
                t=row["ticker"]
                if t in data["stocks"]:
                    continue
                item=read("ai/" + file_name(t))
                if (not row.get("error") or row.get("price") is not None or item.get("ticker") != t
                        or item.get("market") != market or (item.get("about") or {}).get("generated_at") != stamp
                        or (item.get("price") or {}).get("price","absent") is not None):
                    raise ValueError(f"{t} 신규 종목 입력 불일치")


def verify_valuation(previous, current):
    """Only newly added observations must carry the new capitalization checks."""
    history = current["history"]
    for key, rows in history.items():
        last = ""
        additions = []
        prior = dict(previous.get("history", {}).get(key, []))
        for day, value in rows:
            if (day <= last or str(dt.date.fromisoformat(day)) != day or
                    type(value) not in (int, float) or not math.isfinite(value) or value <= 0):
                raise ValueError(f"{key} 포워드 PER 날짜 또는 값 확인 필요")
            last = day
            if day not in prior:
                additions.append((day, value))
        if not additions:
            continue
        b = current.get("baskets", {}).get(key, {})
        total, used, pct = b.get("total"), b.get("used"), b.get("coverage_pct")
        tickers = b.get("tickers", [])
        if (additions != [(current.get("fetched"), b.get("value"))] or last != current.get("fetched") or
                not total or total != b.get("known") or total != len(tickers) or total != len(set(tickers)) or
                type(used) is not int or not 0 < used <= total or
                type(pct) not in (int, float) or not 80 <= pct <= 100):
            raise ValueError(f"{key} 새 포워드 PER의 날짜·시가총액·반영 비중 확인 필요")
    for key, b in current.get("baskets", {}).items():
        if "known" in b and b.get("value") is not None:
            if history.get(key, [])[-1:] != [[current.get("fetched"), b["value"]]]:
                raise ValueError(f"{key} 새 포워드 PER과 이력 불일치")


def verify_history(before, after):
    """Check append-only weekly evidence and the daily rolling PER series."""
    for basket, points in before.get("valuation", {}).get("history", {}).items():
        current = after["valuation"]["history"].get(basket, [])
        unique = dict(current)
        # The collector keeps at most 2,000 dates per basket.
        retained = set(sorted(set(dict(points)) | set(unique))[-2000:])
        if len(current) != len(unique) or any(unique.get(d) != v for d, v in points if d in retained):
            raise ValueError(f"{basket} 포워드 PER 이력 누락 또는 변경")
    prior, study = before.get("signalStudy", {}), after.get("signalStudy", {})
    for date, batch in prior.get("days", {}).items():
        current = study.get("days", {}).get(date)
        if not current or date != study.get("asOf") and current != batch:
            raise ValueError(f"{date} 신호 비교 심사 기록 변경")
        if batch["complete"]:
            if not current["complete"] or len(batch["eligible"]) != len(current["eligible"]):
                raise ValueError(f"{date} 신호 비교 대상 변경")
            for old, new in zip(batch["eligible"], current["eligible"]):
                if any(new.get(k) != v for k, v in old.items()):
                    raise ValueError(f"{date} 기존 비교 근거 변경")
    for acc, outcome in prior.get("outcomes", {}).items():
        if study.get("outcomes", {}).get(acc) != outcome:
            raise ValueError(f"{acc} 최초 후속 매출 변경")
    if (after.get("industryScan", {}).get("fresh") is False and
            (after.get("industryHistory") or {}) != (before.get("industryHistory") or {})):
        raise ValueError("산업별 관찰 보류 중 이력 변경")
    for group in ("samples", "outcomes", "signals", "signalReviews",
                  "firstLook", "firstReturn", "firstDetection", "thirdYear"):
        new = (after.get("industryHistory") or {}).get(group, {})
        for key, old in (before.get("industryHistory") or {}).get(group, {}).items():
            if new.get(key) != old:
                raise ValueError(f"{key} 산업별 최초 관측 기록 변경")
    log = after["weeklyAudit"]
    for week, old in before.get("weeklyAudit", {}).items():
        slot = log.get(week)
        if slot is None or not set(old.get("days", [])) <= set(slot.get("days", [])):
            raise ValueError(f"{week} 관측일 누락")
        if not set(old.get("incomplete", [])) <= set(slot.get("days", [])) | set(slot.get("incomplete", [])):
            raise ValueError(f"{week} 미완료 기록 누락")
        for date in old.get("days", []):
            if date in old.get("batches", {}) and old["batches"][date] != slot.get("batches", {}).get(date):
                raise ValueError(f"{date} 정상 심사 집계 변경")
        if any(p not in slot.get("picks", []) for p in old.get("picks", [])):
            raise ValueError(f"{week} 최초 승인 기록 변경")
    for week, slot in log.items():
        picks = slot.get("picks", [])
        if len(picks) > 3 or len({p["ticker"] for p in picks}) != len(picks):
            raise ValueError(f"{week} 주간 승인 상한 또는 중복 확인 필요")


def verify_capture(log, day):
    first = log["firstLook"]
    repeated, detected, outcomes = log["firstReturn"], log["firstDetection"], log["thirdYear"]
    if (log.get("asOf") != day or not set(detected) <= set(repeated) <= set(first)
            or not set(outcomes) <= set(first)):
        raise ValueError("산업별 첫 비교 관찰 날짜 또는 발행사 불일치")
    for key, start in first.items():
        if not start["end"] <= start["day"] <= day or start["sales"] <= 0:
            raise ValueError(f"{key} 첫 비교 시점 또는 매출 불일치")
        for record in (repeated.get(key), detected.get(key)):
            if not record:
                continue
            elapsed = (dt.date.fromisoformat(record["day"]) - dt.date.fromisoformat(start["day"])).days
            if (start["growth"] or start["signal"] or not 0 < elapsed <= 365 or start["acc"] == record["acc"]
                    or not start["end"] < record["end"] <= record["day"] <= day):
                raise ValueError(f"{key} 미포착 기업 후속 확인 불일치")
        if (key in detected and (detected[key]["day"] < repeated[key]["day"] or
                                 not (detected[key]["growth"] or detected[key]["signal"]))):
            raise ValueError(f"{key} 추가 포착 근거 불일치")
        if key in outcomes:
            item = outcomes[key]
            gap = (dt.date.fromisoformat(item["end"]) - dt.date.fromisoformat(start["end"])).days
            if (abs(gap-365*3) > 11 or start["acc"] == item["acc"] or
                    not item["end"] <= item["day"] <= day or item["sales"] < 0
                    or not all(type(item[k]) in (float, int) and math.isfinite(item[k]) for k in ("sales", "op"))):
                raise ValueError(f"{key} 3년 후속 실적 불일치")


def verify_industry(data, scan):
    meta = data["industryScan"]
    rows = scan["rows"]
    if (scan.get("generated_at") != data["generated_at"] or scan.get("day") != data["reviewDay"]
            or meta != dict(version=scan["version"], fresh=scan["fresh"], **scan["stats"])
            or len(rows) != meta["count"] or len({r["cik"] for r in rows}) != len(rows)
            or len({r["t"] for r in rows}) != len(rows)
            or sum(r["status"] == "research" for r in rows) != meta["research"]
            or (not meta["fresh"] and meta["research"])):
        raise ValueError("가치·성장 분석 시각, 건수 또는 수집 상태 불일치")
    if "emerging" not in meta:
        return
    if meta["fresh"]:
        verify_capture(data["industryHistory"], scan["day"])
    if (sum(bool(r.get("signal")) for r in rows) != meta["emerging"]
            or sum(bool(r["growthPass"]) for r in rows) != meta["growth"]
            or sum("cheap" in r["value"] for r in rows) != meta["comparable"]):
        raise ValueError("초기 변화·성장·비교 건수 불일치")
    for r in rows:
        book = r.get("book", {})
        checks = book.get("checks") or {}
        if r.get("signal"):
            labels = [s for key in ("clear", "fail", "missing") for s in checks.get(key, [])]
            if not book.get("trigger") or len(labels) != 8 or len(set(labels)) != 8 or r.get("scopeConflict"):
                raise ValueError(f'{r["t"]} 초기 변화 재무 검사 불일치')
        if book.get("clue"):
            ttm, rel = book["ttm"], book["relative"]
            if (not r.get("signal") or len(checks.get("clear", [])) != 8 or ttm["asof"] > scan["day"]
                    or min(ttm["margin"], ttm["cashYield"], ttm["ownerYield"]) <= 0
                    or rel["ps"]["gap"] < 20 or rel["cashYield"]["gap"] < 0):
                raise ValueError(f'{r["t"]} 공시 실적 가격 조건 불일치')
        if drivers := book.get("drivers"):
            parts = drivers["lines"]
            if (not r["end"] <= drivers["filed"] <= scan["day"]
                    or sum(x["now"] for x in parts) != r["sales"] or sum(x["prior"] for x in parts) != r["base"]):
                raise ValueError(f'{r["t"]} 부문 매출 합계 또는 공시일 불일치')


def verify_output(folder, previous):
    data = load_dashboard(folder / "dashboard.json")
    verify_history(previous, data)
    verify_valuation(previous.get("valuation", {}), data["valuation"])
    history = json.loads((folder / "history.json").read_text(encoding="utf-8"))
    for key, item in data["series"].items():
        if item.get("chart") and not matching_chart(item, history.get(key)):
            raise ValueError(f"{key} 차트 누락 또는 마지막 관측값 불일치")
    for market, rows in data["watchlist"].items():
        if len(rows) != len({s["ticker"] for s in rows}):
            raise ValueError(f"{market} 관심 종목 중복")
    watch_checks.verify(previous, data)
    market_refresh.verify(folder, previous, data)
    verify_stock_files(folder, data)
    if data.get("industryScan"):
        scan = json.loads((folder / "industry-scan.json").read_text(encoding="utf-8"))
        verify_industry(data, scan)
    if not data.get("replay", {}).get("counts"):
        raise ValueError("주간 후처리 결과 누락")
    print(f"갱신 검사 통과 · 주간 이력 {len(data['weeklyAudit'])}주 · 차트 {len(history)}개")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path("site/data"))
    parser.add_argument("--prev", type=Path)
    parser.add_argument("--watch-summary", type=Path)
    args = parser.parse_args()
    current = verify_output(args.folder, load_dashboard(args.prev) if args.prev else {})
    if args.watch_summary:
        status=watch_checks.summary(current)
        with args.watch_summary.open("a",encoding="utf-8") as f:
            f.write(status)
