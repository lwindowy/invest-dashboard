"""Test same-day and next-week collector runs on a Pages snapshot without calling feeds, notifying or deploying.

python tests/refresh_replay.py --data site/data
"""
import argparse
from contextlib import chdir, ExitStack
import datetime as dt
import io
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
import yfinance

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import fetch_data as fetch
import refresh_check

STAGES = ("kr_public", "filing_review", "peer_review", "community", "industry_sources",
          "industry_links", "capital_flows", "bottlenecks", "suppliers", "weekly_audit",
          "research_digest")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def offline(*args, **kwargs):
    raise TimeoutError("오프라인 검사")


def snapshot_config(temp, watchlist):
    # Do not request today's newly added symbols during a historical outage.
    folder = temp / "config"
    folder.mkdir()
    for name in ("glossary.json", "manual.json"):
        shutil.copyfile(fetch.ROOT / "config" / name, folder / name)
    config = read(fetch.ROOT / "config/dashboard.json")
    for market, entries in config["watchlist"].items():
        known = {entry["ticker"]: entry for entry in entries}
        config["watchlist"][market] = [
            known.get(r["ticker"], {"ticker": r["ticker"], "name": r["name"]})
            for r in watchlist.get(market, [])
        ]
    (folder / "dashboard.json").write_text(json.dumps(config), encoding="utf-8")


def replay(source, temp, when=None, *, prepare=None, public=None):
    data = temp / "site/data"
    data.mkdir(parents=True)
    before = refresh_check.load_dashboard(source / "dashboard.json")
    snapshot_config(temp, before["watchlist"])
    when = when or dt.datetime.fromisoformat(before["generated_at"])
    shutil.copyfile(source / "dashboard.json", temp / "prev.json")
    for name in ("financials", "history", "screener", "map"):
        shutil.copyfile(source / (name + ".json"), temp / (name + ".json"))
    if (source / "market-research.json").exists():
        shutil.copyfile(source / "market-research.json", temp / "market-research.json")
    universe = read(source / "hidden.json")
    fred_calls = []
    index_calls = []
    issuer_calls = []

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return when.astimezone(tz) if tz else when.astimezone(dt.timezone.utc).replace(tzinfo=None)

    def refused(url, **kwargs):
        if url == fetch.filing_backup.BASE + "events_recent.json":
            index_calls.append(url)
        elif url.startswith(fetch.filing_backup.BASE):
            relative = url[len(fetch.filing_backup.BASE):]
            issuer_calls.append(relative)
            if public and (payload := public(relative)) is not None:
                res = requests.Response()
                res.status_code = 200
                res._content = payload
                res._content_consumed = True
                return res
        if not url.startswith(fetch.FRED_CSV):
            offline()
        fred_calls.append(url)
        response = requests.Response()
        response.status_code = 403
        return response

    with chdir(temp), ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"RUNNER_TEMP": str(temp)}, clear=True))
        stack.enter_context(patch.object(sys, "argv", ["fetch_data.py", "--prev", "prev.json",
                                                       "--out", "site/data/dashboard.json"]))
        stack.enter_context(patch.object(dt, "datetime", Clock))
        stack.enter_context(patch.object(fetch, "ROOT", temp))
        stack.enter_context(patch("time.sleep", lambda _: None))
        for method in ("socket.create_connection", "socket.socket.connect", "urllib.request.urlopen",
                       "requests.sessions.Session.request"):
            stack.enter_context(patch(method, offline))
        for name in ("Ticker", "Search", "download"):
            stack.enter_context(patch.object(yfinance, name, offline))
        stack.enter_context(patch.object(requests, "get", refused))
        stack.enter_context(patch.object(fetch.market_refresh.market_sources, "live_accounts", offline))
        stack.enter_context(patch.object(fetch.market_refresh.market_sources, "live_prices", offline))
        stack.enter_context(patch.object(fetch, "fetch_yahoo", lambda symbols: {}))
        stack.enter_context(patch.object(fetch, "errors", []))
        stack.enter_context(patch.object(fetch.hidden, "read",
                                         lambda url: universe if url == fetch.hidden.PREVIOUS else offline()))
        # Expected feed failures can be noisy. Surface diagnostics if a later stage fails.
        logs = stack.enter_context(patch.object(sys, "stderr", io.StringIO()))
        try:
            if prepare:
                prepare(temp)
                issuer_calls.clear()
            fetch.main()
            for stage in STAGES:
                runpy.run_path(str(SCRIPTS / (stage + ".py")), run_name="__main__")
            refresh_check.verify_output(data, before)
        except Exception:
            print(logs.getvalue(), file=sys.__stderr__)
            raise

    after = read(data / "dashboard.json")
    prior_market = before.get("marketResearch", {})
    market = after["marketResearch"]
    for key in ("ledger", "turnLedger", "growthLedger", "events"):
        assert prior_market.get(key, [] if key == "events" else {}) == market[key], key
    if prior_market.get("digest") and (source / "market-research.json").exists():
        assert market.get("digest") == prior_market["digest"], "대체 자료 중단 뒤 분석 본문 손실"
        assert (data / "market-research.json").read_bytes() == (source / "market-research.json").read_bytes()
        assert read(data / "market-list.json")["digest"] == prior_market["digest"]
        assert len(list(data.glob("market-detail-*.json"))) <= market["buckets"]
        fetch.market_refresh.verify(data, before, after)
    scan = read(data / "industry-scan.json")
    assert scan["generated_at"] == after["generated_at"] and scan["stats"]["count"] == len(scan["rows"])
    if not scan["fresh"]:
        assert scan["stats"]["research"] == 0
        assert (before.get("industryHistory") or {}) == after["industryHistory"]
    assert len(fred_calls) == 1, "FRED 거절 뒤 추가 요청"
    health = after["sourceHealth"]
    backup = after["filingBackup"]
    assert health["sec"]["backup"] == fetch.filing_backup.summary(backup)
    assert len(index_calls) <= 1
    reports = after["watchResearch"]
    assert set(reports["items"]) == {s["ticker"] for rows in after["watchlist"].values() for s in rows}
    assert all(re.fullmatch(r"(tickers|(?:events|companies)/[1-9][0-9]{0,9})\.json", path) for path in issuer_calls)
    assert reports["requests"]["public"] <= fetch.watch_research.sources.PUBLIC_LIMIT
    assert reports["requests"]["public"] <= len(issuer_calls)
    assert len(issuer_calls) <= reports["requests"]["public"] + fetch.filing_backup.MAX_REQUESTS
    assert all(item.get("report") and not item.get("interrupted") for item in reports["items"].values())
    previous_index = before.get("filingBackup", {}).get("index", {})
    if previous_index.get("attempt") == after["reviewDay"]:
        assert not index_calls, "같은 날 보조 공시 목록 재요청"
    if index_calls:
        assert backup["index"]["unavailable"] and backup["index"]["attempt"] == after["reviewDay"]
        assert index_calls == [fetch.filing_backup.BASE + "events_recent.json"]
    for value in backup["watch"].values():
        assert value["fetched"] <= after["reviewDay"]
        if value["fetched"] < after["reviewDay"]:
            assert value["retained"], "이전 야후 재무를 신규 수집으로 표시"
    fred = health["fred"]
    assert fred["stopped"] == "HTTP 403" and fred["received"] == 0
    previous = before.get("sourceHealth", {})
    for key in ("lastCompleteAt", "lastReceivedAt"):
        assert fred[key] == previous.get("fred", {}).get(key), key
    if after["dailyReview"].get("paused"):
        assert health["sec"]["lastReviewAt"] == previous.get("sec", {}).get("lastReviewAt")
    prices = after["reviewPrices"]
    assert prices["day"] == after["reviewDay"]
    for ticker, group in prices["targets"].items():
        assert ticker not in group["peers"]
        assert group["cik"] not in group["peerIds"].values()
        if ticker in prices["quotes"]:
            quote = prices["quotes"][ticker]
            assert quote["cik"] == group["cik"] and quote["asof"] <= after["reviewDay"]
    assert after["valuation"]["history"] == before["valuation"]["history"], "이전 PER 변경"
    for key, old in before["series"].items():
        if old.get("source") == "FRED" and key in after["series"]:
            current = after["series"][key]
            assert all(current.get(f) == old.get(f) for f in ("value", "asof")), key
            if old.get("chart"):
                assert current.get("chart"), key
    if before.get("dailyReview", {}).get("date") == after["reviewDay"] and not after["dailyReview"].get("paused"):
        def group(d):
            return [(r["ticker"], r["acc"]) for r in d["dailyReview"]["results"]]
        assert group(before) == group(after), "같은 날 심사 대상 변경"
    return data, after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions for this test.")
    print("외부 요청 실패를 재현합니다. 수집 실패 표시는 의도한 결과입니다.", flush=True)
    with TemporaryDirectory() as directory:
        data, first = replay(args.data.resolve(), Path(directory) / "first")
        again, second = replay(data, Path(directory) / "repeat")
        assert first["weeklyAudit"] == second["weeklyAudit"], "재실행 후 주간 기록 변경"
        print(f"같은 날 두 번 수집 통과 · 후처리 {len(STAGES)}단계 · FRED 거절 후 추가 요청 0회")
        clock = dt.datetime.fromisoformat(second["generated_at"]).astimezone(fetch.KST)
        monday = clock + dt.timedelta(days=7 - clock.weekday())
        _, later = replay(again, Path(directory) / "monday", monday)
        assert later["reviewDay"] == str(monday.date()) and later["dailyReview"].get("paused")
        assert later["weeklyAudit"] == second["weeklyAudit"] and not later.get("discoveries")
        assert not later["sourceHealth"]["sec"]["current"]
        for key in ("date", "queue", "conditional"):
            assert later["dailyReview"].get(key) == second["dailyReview"].get(key), key
        for t, price in later["reviewPrices"]["quotes"].items():
            assert price["asof"] < later["reviewDay"], t
        for key in ("days", "outcomes"):
            assert later["signalStudy"][key] == second["signalStudy"][key]
        for key, old in second["series"].items():
            if key.startswith("pe_") and old.get("value") is not None:
                item = later["series"][key]
                assert item["stale"] and item["asof"] == old["asof"] and item["value"] == old["value"], key
        print("다음 월요일 장애 통과 · 주간 이력 보존 · 신규 승인 없음 · 이전 PER과 기준일 유지")


if __name__ == "__main__":
    main()
