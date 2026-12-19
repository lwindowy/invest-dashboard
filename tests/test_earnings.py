import datetime as dt
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import earnings
from fetch_data import KST, build_events, earnings_events


def release_frame(rows):
    index = pd.DatetimeIndex([r[0] for r in rows], tz="America/New_York")
    return SimpleNamespace(earnings_dates=pd.DataFrame([r[1:] for r in rows], index=index,
                           columns=["EPS Estimate", "Reported EPS", "Surprise(%)"]))


TODAY = dt.date(2026, 12, 15)


class EarningsTests(unittest.TestCase):
    @patch("earnings.daily", return_value=[])
    def test_scheduled_and_reported_kst_same_day(self, daily):
        stock = release_frame([
            ("2026-12-13 16:00", 3, None, None),
            ("2026-12-14 16:00", 1.89, 0, -100),
            ("2026-12-14 16:05", 2, None, None),
            ("2026-12-14 16:10", 1.89, 0, -100),
            ("2027-02-04 09:00", None, 4, 2),
            ("2027-03-11 16:00", 2.07, None, None)])
        e = earnings.build(stock, "TEST", TODAY, KST)
        self.assertEqual(e["last"]["date"], "2026-12-15")
        self.assertEqual(e["last"]["eps_actual"], 0)
        self.assertEqual(e["next"], "2027-03-12")
        self.assertEqual(e["next_detail"]["eps_estimate"], 2.07)
        self.assertEqual(e["summary"]["count"], 1)

    @patch("earnings.daily")
    def test_market_comparison_requires_same_start_and_end(self, daily):
        d = dt.date(2026, 12, 14)
        daily.side_effect = [[(d, 90), (TODAY, 99)], [(d-dt.timedelta(days=3), 50), (TODAY, 55)]]
        stock = release_frame([("2026-12-14 16:00", 1.89, 2.04, 8)])
        h = earnings.build(stock, "TEST", TODAY, KST)["history"][0]
        self.assertEqual(h["move_pct"], 10)
        self.assertNotIn("excess_pct", h)
        for price in (0, -1, float("nan")):
            self.assertIsNone(earnings.reaction([(d, price), (TODAY, 99)], d, "장 마감 후"))
        self.assertIsNone(earnings.reaction([(d-dt.timedelta(days=9), 90), (TODAY, 99)], d, "장 마감 후"))

    @patch("earnings.daily", return_value=[])
    def test_next_kst_day_is_kept_and_unknown_time_is_not_invented(self, daily):
        tk = release_frame([("2026-12-14 16:00", 1, None, None)])
        self.assertEqual(earnings.build(tk, "TEST", TODAY, KST)["next"], str(TODAY))
        tk = release_frame([("2026-12-15 00:00", 1, None, None)])
        self.assertIsNone(earnings.build(tk, "TEST", TODAY, KST)["next_detail"]["time"])
        self.assertIsNone(earnings.num(float("inf")))

    def test_past_events_reconciled_and_today_results_not_upcoming(self):
        er = {"market":"US", "history":[{"kst":str(TODAY), "eps_actual":0, "date":"2026-12-14", "time":"16:00"},
               {"kst":"2026-12-02", "eps_actual":1, "date":"2026-12-01"}],
              "next":str(TODAY), "next_detail":{"kst":"2027-03-12","time":"11:00"}}
        ctx = {"config":{"watchlist":{"us":[dict(ticker="TEST",name="테스트")]}, "series":{}},
               "stocks_out":{"TEST":{"fund":{"earnings": er}}},"manual":{},"fomc":{"meetings":[]}}
        self.assertEqual(earnings_events(ctx)[0]["local"], "미국 12/14 16:00")
        prev = {"events_all":[{"kind":"실적","title":"이전 회사명","date":"2026-12-02","ticker":"TEST"}]}
        events, week = build_events(ctx, prev, TODAY)
        matches = [e for e in events if e["kind"] == "실적"]
        self.assertEqual(len(matches), 2)
        self.assertTrue(all(e["reported"] and "테스트" in e["title"] for e in matches))
        self.assertFalse(any(e["kind"] == "실적" for e in week))
