import copy
import datetime as dt
import io
import unittest
from unittest.mock import Mock, patch

import market_refresh as refresh
import market_sessions as market
import market_sources as sources
import market_track as track


class Sessions(unittest.TestCase):
    def test_exchange_closures_are_not_all_bank_holidays(self):
        for last, expected in (
            ("2018-12-04", "2018-12-06"),
            ("2021-12-30", "2021-12-31"),
            ("2022-06-17", "2022-06-21"),
            ("2025-01-08", "2025-01-10"),
            ("2026-01-16", "2026-01-20"),
            ("2026-02-13", "2026-02-17"),
            ("2026-04-02", "2026-04-06"),
            ("2026-05-22", "2026-05-26"),
            ("2026-06-18", "2026-06-22"),
            ("2026-07-02", "2026-07-06"),
            ("2026-09-04", "2026-09-08"),
            ("2026-11-10", "2026-11-11"),
            ("2026-11-25", "2026-11-27"),
            ("2026-12-24", "2026-12-28"),
            ("2027-12-30", "2027-12-31"),
        ):
            with self.subTest(last=last):
                self.assertEqual(market.next_date(last), expected)
                self.assertEqual(market.between(last, expected), ())
                self.assertTrue(market.trading(dt.date.fromisoformat(expected)))
        self.assertEqual(len(market.between("2022-02-01", "2026-11-13")), 1200)

    def test_local_time_before_close_and_dst(self):
        for now, day in (
            ("2026-12-26T13:00:00+09:00", "2026-12-24"),
            ("2026-12-29T06:59:00+09:00", "2026-12-24"),
            ("2026-12-29T07:00:00+09:00", "2026-12-28"),
            ("2026-07-07T05:59:00+09:00", "2026-07-02"),
            ("2026-07-07T06:00:00+09:00", "2026-07-06"),
        ):
            self.assertEqual(refresh.business_date(dt.datetime.fromisoformat(now)), day)

    def test_bounded_attempt_skips_nontrading_days_and_partial_download(self):
        get = Mock(
            side_effect=[
                io.BytesIO(b"{}"),
                TimeoutError(),
                io.BytesIO(b"{}"),
                io.BytesIO(b"{}"),
                io.BytesIO(b"{}"),
            ]
        )
        with patch.object(sources, "daily", return_value={"SPY": 200}):
            history = sources.recover_prices("2026-11-02", "2026-12-29", get)
        self.assertEqual(get.call_count, 5)
        self.assertEqual(sorted(history), ["2026-12-21", "2026-12-23", "2026-12-24", "2026-12-28"])
        self.assertNotIn("2026-12-25", "".join(v.args[0] for v in get.call_args_list))


class ForwardLedger(unittest.TestCase):
    def test_round_only_after_dividing_the_original_prices(self):
        self.assertEqual(track.price_return(7.06, 9.15), -22.842)

    def setUp(self):
        self.ny = lambda s: dt.datetime.fromisoformat(s + "T18:00:00").replace(tzinfo=sources.NY)
        self.row = dict(t="F", cik=20, sic="3711", acc="x", growth=17, slot=1, reason="passed")
        self.rows = {"F": self.row}
        self.prices = {t: dict(price=100) for t in ("SPY", "QQQ", "F")}
        self.prev = {"rows": self.rows, "asof": "2026-12-24"}
        self.original = track.ledger({}, self.ny("2026-12-24"), "2026-12-24", self.rows, self.prices)
        self.item = self.original["2026-12"]
        self.entry = "2026-12-28"

    def update(self, day, history=None, rows=None):
        return track.ledger(self.original, self.ny(day), day, rows or self.rows, self.prices, history=history)

    def test_never_choose_a_later_start_after_outage(self):
        self.assertEqual(self.item["expected"], self.entry)
        with self.assertRaises(ValueError):
            self.update("2026-12-25")
        delayed = self.update("2026-12-29")
        refresh.verify_observations(self.original, delayed)
        self.assertTrue(all(p == dict(stop="late") for p in delayed["2026-12"]["positions"].values()))
        self.assertEqual(self.item["positions"]["F"], {})

    def test_only_recover_same_issuer_and_matching_benchmarks(self):
        history = {self.entry: dict(self.prices, F=dict(price=80))}
        partial = {self.entry: {"F": dict(price=80)}}
        self.assertFalse(track.confirm_recovered(partial, self.prev, self.rows, "2026-12-29"))
        self.assertFalse(track.confirm_recovered(history, self.prev, self.rows, self.entry))
        self.assertFalse(track.confirm_recovered(history, None, self.rows, "2026-12-29"))
        bad = track.confirm_recovered(history, self.prev, {"F": dict(self.row, cik=99)}, "2026-12-29")
        self.assertNotIn("F", bad[self.entry])
        accepted = track.confirm_recovered(history, self.prev, self.rows, "2026-12-29")
        result = self.update("2026-12-29", accepted)
        refresh.verify_observations(self.original, result)
        pos = result["2026-12"]["positions"]["F"]
        self.assertEqual(
            (pos["start"], pos["entry"], pos["gain"], pos["observations"], pos["gaps"]),
            (self.entry, 80, 25, 2, 0),
        )
        self.assertEqual(self.item["positions"]["F"], {})
        self.assertFalse(any(r.get("marks") for r in result["2026-12"]["positions"].values()))

    def test_immutable_record_and_gap_count(self):
        started = self.update(self.entry)
        second = track.ledger(started, self.ny("2026-12-31"), "2026-12-31", self.rows, self.prices)
        refresh.verify_observations(started, second)
        self.assertEqual(second["2026-12"]["positions"]["F"]["gaps"], 2)
        for changes in (
            dict(gaps=0),
            dict(last=199),
            dict(start="2026-12-29"),
            dict(average=50, gain=10),
            dict(marks={"6": {"stop": "late"}}),
        ):
            modified = copy.deepcopy(second)
            modified["2026-12"]["positions"]["F"].update(changes)
            with self.assertRaises(ValueError):
                refresh.verify_observations(started, modified)

    def test_zero_gain_is_distinct_from_unobserved_or_late(self):
        self.assertEqual(track.horizon("2024-01-05", 12), "2025-01-06")
        self.assertEqual(track.horizon("2026-06-24", 6), "2026-12-24")
        for day, quote, expected in [
            ("2025-01-06", {}, None),
            ("2025-01-07", {"price": 100}, None),
            ("2025-01-06", {"price": 100}, 0),
        ]:
            p = {}
            track.advance(p, "2024-01-05", {"price": 100}, True, True)
            track.advance(p, day, quote, True, False)
            track.advance(p, "2025-01-08", {"price": 110}, True, False)
            self.assertEqual(p["marks"]["12"].get("gain"), expected)
            self.assertEqual(p["marks"]["6"], dict(stop="late"))

    def test_five_year_results_are_frozen(self):
        result = self.update(self.entry)
        target = track.horizon(self.entry, 60)
        run = result["2026-12"]
        track.update_cohort(run, target, self.rows, self.prices)
        refresh.verify_observations(self.original, result)
        final = copy.deepcopy(run)
        track.update_cohort(run, market.next_date(target), self.rows, dict(self.prices, F=dict(price=110)))
        self.assertEqual(run, final)
