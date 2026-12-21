import datetime as dt
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import fetch_data
import screener
import watchlist

TODAY = dt.date(2026, 12, 19)


def bars(n):
    return pd.DataFrame({"Close": list(range(1, n+1))}, index=pd.bdate_range(end="2026-12-18", periods=n))


class ScreenerTests(unittest.TestCase):
    def test_single_symbol_price_history_matches_stock_detail(self):
        for n in (130, 252, 253, 490):
            df = bars(n)
            for frame in (df, pd.concat({"NVDA": df}, axis=1)):
                with self.subTest(n=n), patch("screener.yf.download", return_value=frame):
                    prices = screener.price_stats(["NVDA"])["NVDA"]
                    detail = fetch_data.period_returns(df.Close, None)
                    self.assertEqual([prices[k] for k in ("r1m","r3m","r1y")], [detail[i]["local"] for i in (0,1,3)])
                    self.assertEqual(prices["r1y"] is None, n <= 252)
        bad = bars(253)
        bad.iloc[0,0] = 0
        with patch("screener.yf.download", return_value=bad):
            self.assertEqual(screener.price_stats(["NVDA"]), {})

    @patch("screener.price_stats", side_effect=AssertionError("should use cache"))
    def test_watchlist_removals_and_additions_on_cached_day(self, _):
        uni = {"fetched": str(TODAY), "tickers": ["NVDA","AMD"]}
        prev = {"v": screener.VERSION, "fetched": str(TODAY), "universe": uni,
                "rows":[{"ticker": t, "watch": t != "AMD"} for t in ["NVDA","AMD","MP"]]}
        config = {"watchlist":{"us":[{"ticker":"AMD"}]}}
        rows = screener.build(config, prev, TODAY, self.fail)["rows"]
        self.assertEqual([(row["ticker"],row["watch"]) for row in rows], [("AMD",True),("NVDA",False)])
        self.assertTrue(prev["rows"][0]["watch"])

    def test_v1_cannot_reuse_ipo_or_mismatched_annual_return(self):
        uni = {"fetched": str(TODAY), "tickers": ["NEW","OLD","OK","REFRESH"]}
        prev = {"v": 1, "fetched": str(TODAY), "universe": uni, "rows": [
            {"ticker": t,"asof":"2026-12-18","price":12,"r1y":55,"div_yield":0} for t in uni["tickers"]]}
        stocks = {"OK":{"asof":"2026-12-18","returns":[{"label":"1년","local":3.5}]},
                  "OLD":{"asof":"2026-12-16","returns":[{"label":"1년","local":3.5}]}}
        data = {"REFRESH": {"asof":"2026-12-18","price":12,"r1y":4},
                "OLD": {"asof":"2026-12-18","price":13,"r1y":3}}
        with patch("screener.price_stats", return_value=data):
            rows = screener.build({"watchlist":{}},prev,TODAY,self.fail,stocks)["rows"]
        self.assertEqual({r["ticker"]: r["r1y"] for r in rows}, {"OK":3.5,"REFRESH":4,"NEW":None,"OLD":None})
        self.assertIsNone(rows[0]["div_yield"])

    @patch("yahoo_quotes.time.sleep")
    @patch("screener.price_stats", return_value={})
    @patch("screener.yf.Ticker")
    def test_missing_or_different_currency_is_not_zero(self, ticker, *_):
        uni = {"fetched": str(TODAY), "tickers":["ABC"]}
        prev = {"v": screener.VERSION, "universe": uni}
        ticker.return_value.info = {"currency":"USD", "financialCurrency":"EUR", "marketCap":100,
                                    "currentPrice":15, "freeCashflow":6}
        data = screener.build({"watchlist":{}},prev,TODAY,self.fail)
        self.assertIsNone(data["rows"][0]["fcf_yield"])
        self.assertIsNone(data["rows"][0]["div_yield"])
        ticker.return_value.info.update(financialCurrency="USD",dividendRate=0)
        row = screener.build({"watchlist":{}},prev,TODAY,self.fail)["rows"][0]
        self.assertEqual((row["fcf_yield"],row["div_yield"]),(6,0))


class WatchlistTests(unittest.TestCase):
    def simulate(self, title, body="", existing=None, found=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "dashboard.json"
            cfg.write_text(json.dumps({"watchlist":existing or {"us":[],"kr":[]}}))
            with patch.multiple(watchlist, ROOT=root, CONFIG=cfg), patch("watchlist.lookup", return_value=found), \
                    patch.dict("os.environ", ISSUE_TITLE=title, ISSUE_BODY=body), redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as exit:
                watchlist.main()
            self.assertEqual(exit.exception.code, 0)
            return json.loads(cfg.read_text())["watchlist"], {p.name:p.read_text() for p in root.glob("*.txt")}

    def test_add_localized_name_duplicate_and_remove_without_external_requests(self):
        kr, files = self.simulate("종목 추가: 005930","이름: 삼성전자\n\n기타",found=("005930.KS","Samsung Electronics"))
        registered = dt.datetime.fromisoformat(kr["kr"][0]["addedAt"])
        self.assertEqual(registered.utcoffset(),dt.timedelta(0))
        self.assertEqual(kr["kr"], [{"ticker":"005930.KS","name":"삼성전자","news_q":"Samsung Electronics",
                                     "addedAt":registered.isoformat(timespec="seconds")}])
        self.assertEqual(files["added.txt"].strip(),"005930.KS")
        for title in ("종목 추가: 005930", "종목 추가: 005930.ks", "다른 요청"):
            self.assertEqual(self.simulate(title,existing=kr), (kr,{}))
        empty, files = self.simulate("종목 삭제: 005930",existing=kr)
        self.assertFalse(empty["kr"])
        self.assertNotIn("added.txt",files)
        self.assertIn("commit.txt",files)
        us, files = self.simulate("종목 추가： brk-b",found=("BRK-B","Berkshire Hathaway"))
        self.assertEqual(us["us"][0]["ticker"], "BRK-B")

    def test_unknown_or_limit_cannot_change_configuration(self):
        self.assertFalse(self.simulate("종목 추가: XYZ")[1])
        with patch("watchlist.MAX_STOCKS", 1):
            self.assertFalse(self.simulate("종목 추가: AMD",existing={"us":[{"ticker":"NVDA"}]},found=("AMD","AMD"))[1])
