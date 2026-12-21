"""Offline onboarding through the issue handler, the entire collection pipeline and the next refresh.

Supply a real Pages snapshot and recorded public files in a private temporary
directory. Fixtures are tickers.json, events-CIK.json and companies-CIK.json.
No GitHub write, paid worker or external service is contacted.
"""

import argparse
import datetime as dt
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import watchlist
from refresh_replay import read, replay


def onboard(source, directory, archive, tickers):
    tickers = [t.upper() for t in tickers]
    assert all(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", t) for t in tickers)
    before = read(source / "dashboard.json")
    now = dt.datetime.fromisoformat(before["generated_at"])
    assert not set(tickers) & set(before["stocks"]), "use companies outside this snapshot's watchlist"

    def load(name):
        if not re.fullmatch(r"(tickers|(?:events|companies)/[1-9][0-9]{0,9})\.json", name):
            return None
        path = archive / name.replace("/", "-")
        if path.is_file():
            assert path.stat().st_size <= 2_000_000
            return path.read_bytes()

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("tickers", nargs="+")
    opts = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions for this test.")
    with TemporaryDirectory() as temp:
        onboard(opts.data.resolve(), Path(temp), opts.archive.resolve(), opts.tickers)
    print("신규 등록과 자료 누락 시 재수집 검증 통과")
