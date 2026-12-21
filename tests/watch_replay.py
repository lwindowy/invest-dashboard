"""Offline onboarding through the issue handler, the entire collection pipeline and the next refresh.

Supply a real Pages snapshot and recorded public files in a private temporary
directory. Fixtures are tickers.json, events-CIK.json and companies-CIK.json.
No GitHub write, paid worker or external service is contacted.
"""

import argparse
import copy
import datetime as dt
import json
import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from refresh_replay import read, replay  # makes this checkout's scripts importable

import profiles
import watch_checks
import watch_research
import watch_sources
import watchlist


def fixture(archive, name):
    if not re.fullmatch(r"(tickers|(?:events|companies)/[1-9][0-9]{0,9})\.json", name):
        return None
    path = archive / name.replace("/", "-")
    if path.is_file():
        assert path.stat().st_size <= 2_000_000
        return path.read_bytes()


def capacity(source, archive, tickers):
    """Isolate the fallback queue with no prices, no profiles and no direct SEC access.

    Timestamps represent on-time scheduled collections, not real wall-clock latency.
    This fixture should contain reporting US issuers with valid quarterly data.
    """
    start = watch_sources.timestamp(read(source / "dashboard.json")["generated_at"])
    assert start and 1 <= len(tickers) <= watchlist.MAX_STOCKS and len(set(tickers)) == len(tickers)
    config = {"watchlist": {"us": [], "kr": []}}
    for symbol in tickers:
        assert watch_sources.SYMBOL.fullmatch(symbol)
        config["watchlist"]["us"].append(
            dict(
                ticker=symbol,
                name=symbol,
                addedAt=watch_sources.iso(start),
                market="us",
                price=None,
                error=True,
            )
        )
    for unavailable in (0, 16, 49):
        previous = {}
        first = {}
        peak = 0
        for step in range(49):
            now = start + dt.timedelta(minutes=30 * step)
            current = dict(generated_at=watch_sources.iso(now), watchlist=config["watchlist"], stocks={})
            visits = []

            def request(path, _deadline):
                visits.append(path)
                if step < unavailable:
                    raise TimeoutError()
                payload = fixture(archive, path)
                if payload is None:
                    raise FileNotFoundError(path)
                return json.loads(payload)

            book = current["watchResearch"] = watch_research.build(
                config, previous, current, {}, {}, read=request, direct=False
            )
            watch_checks.verify(previous, current)
            assert watch_checks.no_quotes(current)
            assert len(visits) == book["requests"]["public"] <= watch_sources.PUBLIC_LIMIT
            peak = max(peak, len(visits))
            if step < unavailable:
                assert len(visits) <= 3
            for t, item in book["items"].items():
                assert not item.get("interrupted") and "firstComplete" not in item
                assert watch_sources.timestamp(item["started"]) == start
                if item.get("firstReport"):
                    assert step >= unavailable and item["report"]["state"] == "partial"
                    assert item["firstReport"] == first.setdefault(t, item["firstReport"])
            previous = current
        report = watch_checks.summary(previous)
        assert f"기한 내 첫 분석은 {len(first)}곳, 주요 항목 확인은 0곳" in report
        if unavailable == 49:
            assert not first and report.count("| 기한 경과 | 기한 경과 |") == len(tickers)
            for item in book["items"].values():
                assert item["report"]["state"] == "waiting"
                assert any(c["kind"] == "delay" for c in item["history"][0]["changes"])
            print(f"24시간 장애 · {len(tickers)}곳 지연 표시 · 회당 최대 {peak}회")
        else:
            assert set(tickers) == first.keys(), set(tickers) - first.keys()
            last = max(watch_sources.timestamp(t) for t in first.values())
            assert last <= start + dt.timedelta(hours=24)
            print(
                f"{unavailable // 2}시간 장애 · {len(first)}곳 첫 부분 분석까지 {last - start} · 회당 최대 {peak}회"
            )


def onboard(source, directory, archive, tickers):
    tickers = [t.upper() for t in tickers]
    assert all(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", t) for t in tickers)
    before = read(source / "dashboard.json")
    now = dt.datetime.fromisoformat(before["generated_at"])
    assert not set(tickers) & set(before["stocks"]), "use companies outside this snapshot's watchlist"

    def load(name):
        return fixture(archive, name)

    def register(folder):
        with (
            patch.object(watchlist, "ROOT", folder),
            patch.object(watchlist, "CONFIG", folder / "config/dashboard.json"),
        ):
            for t in tickers:
                with patch.dict(os.environ, ISSUE_TITLE="종목 추가: " + t, ISSUE_BODY=""):
                    try:
                        watchlist.main()
                    except SystemExit as ex:
                        assert ex.code == 0
                    assert (folder / "added.txt").read_text().strip() == t
                    assert (folder / "commit.txt").is_file()
                    for name in ("added.txt", "commit.txt", "result.md"):
                        (folder / name).unlink()
        cfg = read(folder / "config/dashboard.json")
        assert [x["ticker"] for x in cfg["watchlist"]["us"]][-len(tickers) :] == tickers

    data, dashboard = replay(source, directory / "initial", now, prepare=register, public=load)
    assert before["valuation"]["history"] == dashboard["valuation"]["history"]
    first = dashboard["watchResearch"]["items"]
    work = read(data / "profile_queue.json")
    assert set(tickers) <= set(x["ticker"] for x in work["items"] if x["mode"] == "new")
    for t in tickers:
        x = first[t]
        assert dt.datetime.fromisoformat(x["deadline"]) - now == dt.timedelta(hours=24)
        assert dt.datetime.fromisoformat(x["started"]) == now
        assert x["report"]["financial"]["kind"] == "public"
        assert x["firstReport"] == x["evaluated"] and x["report"]["filings"]
        assert t not in dashboard["stocks"]
        assert read(data / "ai" / (t + ".json"))["price"]["price"] is None
        assert t not in {r["ticker"] for r in read(data / "ai/index.json")["stocks"]}
        print(t, x["report"]["financial"]["end"], x["report"]["state"], x["firstReport"])
    # In the second run even the archive fails. While the quote is still
    # missing the report, first registration and its public references survive.
    again, current = replay(data, directory / "second", now + dt.timedelta(minutes=30))
    for t in tickers:
        x = current["watchResearch"]["items"][t]
        for field in ("started", "deadline", "firstReport", "history"):
            assert x[field] == first[t][field], field
        assert x["report"]["financial"] == first[t]["report"]["financial"]
        assert x["evaluated"] != first[t]["evaluated"]
    return again


def recheck(source, directory, archive, tickers):
    """Simulate a cold start for known issuers, then return recorded inputs one at a time.

    Use a captured Pages bundle whose selected US companies have ten checks, an
    existing profile and a quarterly SEC statement. The simulation makes no
    assertion about the real duration of a network call or an external worker.
    """
    original = read(source / "dashboard.json")
    cold = directory / "cold"
    cold.mkdir()
    for name in ("screener", "history", "map", "hidden", "industry-scan"):
        shutil.copyfile(source / (name + ".json"), cold / (name + ".json"))
    d = copy.deepcopy(original)
    statements = read(source / "financials.json")
    without = copy.deepcopy(statements)
    for t in tickers:
        d["stocks"].pop(t)
        d["watchlist"]["us"] = [x for x in d["watchlist"]["us"] if x["ticker"] != t]
        d["sec"]["companies"].pop(t, None)
        without["companies"].pop(t)
    d.pop("watchResearch", None)
    for key, doc in [("dashboard", d), ("financials", without)]:
        (cold / (key + ".json")).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    data = onboard(cold, directory, archive, tickers)
    previous = read(data / "dashboard.json")
    now = dt.datetime.fromisoformat(original["generated_at"])
    config = dict(watchlist=previous["watchlist"])
    scan = read(source / "industry-scan.json")
    pool = read(source / "screener.json")
    worker = dict(items={})
    for t in tickers:
        row = original["stocks"][t]
        row.pop("thesis", None)  # no manually written thesis is needed
        worker["items"][t] = row.pop("profile")
        if t == "IREN":
            old = previous["watchResearch"]["items"][t]["report"]["financial"]
            assert old["equipment"] == 2_693_000_000 and old["quarters"][-1]["fcf"] == -4_295_000_000
    for step in range(3):
        timestamp = now + dt.timedelta(minutes=60 + step * 30)
        scan["generated_at"] = original["generated_at"] = timestamp.isoformat(timespec="seconds")
        if step == 1:
            assert profiles.apply(original, worker) == 0
        if step == 2:
            for t in tickers:
                original["stocks"][t].pop("profile")
        current = watch_research.build(
            config, previous, original, statements, scan, read=None, direct=False, screen=pool
        )
        for t in tickers:
            item = current["items"][t]
            before = previous["watchResearch"]["items"][t]
            note = item["report"]
            assert item["firstReport"] == before["firstReport"] and item["started"] == before["started"]
            assert item["history"][-1] == before["history"][-1] and not item.get("interrupted")
            assert note["financial"]["kind"] == "sec"
            if not step:
                assert note["state"] == "partial" and not note["coverage"]["profile"]
            else:
                assert note["state"] == "ready" and all(note["coverage"].values())
                assert dt.datetime.fromisoformat(item["firstComplete"]) == now + dt.timedelta(minutes=90)
                if step == 2:
                    assert note["identity"]["retained"]
            print(t, "자료 복구 모의 단계", step + 1, note["state"], sum(note["coverage"].values()))
        previous = {"watchResearch": current}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--batch", action="store_true", help="replay 49 half-hour slots with three outage durations"
    )
    mode.add_argument(
        "--recheck",
        action="store_true",
        help="remove existing issuers from a copy and replay the return of original statements and profiles",
    )
    parser.add_argument("tickers", nargs="+")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions for this test.")
    if opts.batch:
        capacity(opts.data.resolve(), opts.archive.resolve(), opts.tickers)
    else:
        with TemporaryDirectory() as temp:
            run = recheck if opts.recheck else onboard
            run(opts.data.resolve(), Path(temp), opts.archive.resolve(), opts.tickers)
        print("신규 등록과 자료 누락 시 재수집 검증 통과")
