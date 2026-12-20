import datetime as dt
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import fetch_data as fetch
import refresh_check as check
import sp500map


def snapshot():
    slot = {"days": ["2026-12-16"], "incomplete": ["2026-12-17"],
            "picks": [{"ticker": "TEST", "reason": "original", "seen": "2026-12-17"}]}
    return dict(generated_at="2026-12-17T09:45:00+09:00", series={"a": {"value": 0}},
                stocks={"TEST": {}}, watchlist={"us": [{"ticker": "TEST"}]},
                valuation={"history": {"b": [["2026-12-10", 20]]}},
                weeklyAudit={"2026-12-14": slot}, replay={"counts": {"자료 부족": 1}})


class RefreshChecks(unittest.TestCase):
    def test_partial_or_corrupt_prev_cannot_reset_history(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"prev.json"
            with self.assertRaises(FileNotFoundError):
                check.load_dashboard(path)
            for body in ("{}", "{", "[]", "<html>", json.dumps(dict(snapshot(), valuation={}))):
                path.write_text(body)
                with self.assertRaises(ValueError):
                    check.load_dashboard(path)
            path.write_text(json.dumps(snapshot()))
            self.assertEqual(check.load_dashboard(path), snapshot())

    def test_only_an_explicitly_empty_watchlist_can_have_no_stock_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"prev.json"
            empty = dict(snapshot(), watchlist={"us": [], "kr": []}, stocks={})
            path.write_text(json.dumps(empty))
            self.assertEqual(check.load_dashboard(path), empty)
            for change in (dict(stocks=None), dict(stocks=[]), dict(stocks=snapshot()["stocks"]),
                           dict(watchlist={"us": []}), dict(watchlist=snapshot()["watchlist"])):
                path.write_text(json.dumps({**empty, **change}))
                with self.assertRaisesRegex(ValueError, "관심 목록"):
                    check.load_dashboard(path)

    def test_no_overwrite_of_first_picks_or_per(self):
        old = snapshot()
        new = deepcopy(old)
        slot = new["weeklyAudit"]["2026-12-14"]
        slot["days"].append(slot["incomplete"].pop())
        new["valuation"]["history"]["b"].append(["2026-12-17", 23])
        check.verify_history(old, new)
        for field in ("picks", "days"):
            with self.subTest(field=field), patch.dict(slot, {field: []}):
                with self.assertRaises(ValueError):
                    check.verify_history(old, new)
        slot["picks"][0]["reason"] = "overwritten"
        with self.assertRaisesRegex(ValueError, "최초 승인"):
            check.verify_history(old, new)
        for changed in ([], [["2026-12-10", 23]], [["2026-12-10", 20]]*2):
            with self.assertRaisesRegex(ValueError, "PER"):
                check.verify_history(old, dict(old, valuation={"history": {"b": changed}}))

    def test_chart_requires_matching_date_and_value_and_finite_series(self):
        series = {"a": dict(value=0, stale=True, asof="2026-12-17", chart=False)}
        chart = {"dates": ["2026-12-16", "2026-12-17"], "values": [-1, 0]}
        for broken in ({}, [], dict(chart, values=[1]), dict(chart, values=[1, 2]),
                       dict(chart, values=[float("nan"), 0]), dict(chart, dates=["2026-12-16"]*2),
                       dict(chart, dates=["bad", "2026-12-17"]), dict(chart, dates=["2026-12-18","2026-12-17"])):
            fresh = {}
            check.reuse_charts(series, fresh, {"a": broken})
            self.assertFalse(series["a"]["chart"])
            self.assertEqual(fresh, {})
        history = {}
        check.reuse_charts(series, history, {"a": chart})
        self.assertTrue(series["a"]["chart"])
        self.assertEqual(history["a"], chart)
        self.assertTrue(series["a"]["stale"])

    def test_duplicate_watchlist_and_missing_chart_stop_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"history.json").write_text("{}")
            current = snapshot()
            path = folder/"dashboard.json"
            current["watchlist"]["us"] *= 2
            path.write_text(json.dumps(current))
            with self.assertRaisesRegex(ValueError, "중복"):
                check.verify_output(folder, snapshot())
            current["watchlist"]["us"].pop()
            current["series"]["a"]["chart"] = True
            path.write_text(json.dumps(current))
            with self.assertRaisesRegex(ValueError, "차트"):
                check.verify_output(folder, snapshot())

    def test_industry_totals_cash_thresholds_and_confirmed_segments_are_rechecked(self):
        stamp = "2026-12-20T09:00:00+09:00"
        meta = dict(count=1, emerging=1, growth=0, comparable=0, research=0)
        dash = dict(generated_at=stamp, reviewDay=stamp[:10], industryScan=dict(meta, version=1, fresh=False))
        book = dict(trigger="test", checks={"clear":list("12345678")}, clue="small",
                    ttm=dict(asof="2026-12-18", margin=3, ownerYield=2, cashYield=3),
                    relative=dict(ps=dict(gap=21), cashYield=dict(gap=1)),
                    drivers=dict(filed="2026-11-02", lines=[dict(now=20, prior=8), dict(now=30, prior=20)]))
        row = dict(t="T", cik=42, status="other", end="2026-09-30", growthPass=False, signal="turn",
                   value={}, book=book, sales=50, base=28)
        scan = dict(version=1, fresh=False, stats=meta, rows=[row], generated_at=stamp, day=stamp[:10])
        check.verify_industry(dash, scan)
        for altered in (dict(row, sales=40), dict(row, book=dict(book, checks={"clear":list("12345677")})),
                        dict(row, book=dict(book, ttm=dict(book["ttm"], ownerYield=-1))),
                        dict(row, signal=None), dict(row, status="research")):
            with self.assertRaises(ValueError):
                check.verify_industry(dash, dict(scan, rows=[altered]))

    def test_export_files_must_match_generation_symbol_and_price(self):
        data = snapshot()
        stamp = data["generated_at"]
        data["stocks"]["TEST"] = {"price": 100, "asof": "2026-12-16"}
        stock = {"ticker": "TEST", "about": {"generated_at": stamp}, "price": dict(data["stocks"]["TEST"])}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"ai").mkdir()
            def put(name, obj):
                (folder/name).write_text(json.dumps(obj))
            put("brief.json", {"generated_at": stamp})
            put("ai/index.json", {"stocks":[{"ticker":"TEST"}], "generated_at":stamp})
            with self.assertRaisesRegex(ValueError, "누락"):
                check.verify_stock_files(folder, data)
            for change in (dict(ticker="OTHER"), dict(about={}), dict(price={}), dict(price={"price":101, "asof":"2026-12-16"})):
                put("ai/TEST.json", {**stock, **change})
                with self.assertRaisesRegex(ValueError, "불일치"):
                    check.verify_stock_files(folder, data)
            put("ai/TEST.json", stock)
            check.verify_stock_files(folder, data)
            put("ai/index.json", {"stocks":[], "generated_at":stamp})
            with self.assertRaisesRegex(ValueError, "목록 불일치"):
                check.verify_stock_files(folder, data)

    @patch("sp500map.prices", return_value={})
    @patch("sp500map.universe", return_value={"rows": [{"t": "TEST"}]})
    def test_market_outage_preserves_map_and_industry(self, *_):
        old = dict(v=sp500map.VERSION, rows=[["TEST"]], asof="2026-12-17")
        warn = lambda *_: None
        self.assertIsNone(sp500map.build({}, {}, dt.date.today(), warn))
        current = sp500map.build(old, {}, dt.date.today(), warn)
        self.assertEqual(current, dict(old, stale=True))
        self.assertNotIn("stale", old)
        for key, build in [("heatmap", fetch.build_heatmap), ("industry", fetch.build_industry)]:
            self.assertEqual(build({"prev": {key: old}, "yahoo": {}}), current)

    def test_stale_release_date_is_not_future_news(self):
        ctx = dict(today=dt.date(2026, 12, 18), fred={}, fred_skipped={"RATE"},
                   prev={"series": {"rate": {"value": 0, "next_release": "2026-12-17"}}})
        series, _ = fetch.build_series(ctx, {"rate": {"name":"rates", "id":"RATE", "source":"fred"}})
        self.assertNotIn("next_release", series["rate"])
        self.assertTrue(series["rate"]["stale"])
