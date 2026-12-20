import datetime as dt
from copy import deepcopy
from pathlib import Path
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

import fetch_data as fetch
import refresh_check


TODAY = dt.date(2026, 12, 20)
BASKETS = [{"id": "all", "name": "전체", "tickers": ["A", "B", "C"]},
           {"id": "us", "name": "미국", "tickers": ["A", "B"]}]
OLD = {"fetched": "2026-12-19", "baskets": {},
       "history": {"all": [["2026-12-18", 11], ["2026-12-19", 12]]}}
SERIES = {"pe": {"name": "전체", "source": "valuation", "basket": "all"}}


def info(cap, pe, currency="USD"):
    return {"currency": currency, "marketCap": cap, "forwardPE": pe}


def collect(quotes, prev=None, fx=1250, baskets=BASKETS):
    ctx = dict(config={"fx_symbol": "FX", "valuation": {"baskets": baskets}}, manual={},
               today=TODAY, prev=prev or {"valuation": deepcopy(OLD)},
               yahoo={"A": {}, **({"FX": {"Close": pd.Series([fx])}} if fx is not None else {})})
    calls = []

    def lookup(t):
        calls.append(t)
        return SimpleNamespace(info=quotes.get(t, {}))

    with patch.object(fetch.yf, "Ticker", side_effect=lookup), patch.object(fetch, "warn"), patch("time.sleep"):
        ctx["valuation"] = fetch.build_valuation(ctx)
        series, history = fetch.build_series(ctx, SERIES)
        return {"valuation": ctx["valuation"], "series": series}, history, calls


class ForwardPER(unittest.TestCase):
    def test_one_security_cannot_represent_the_index(self):
        symbols = ["A"] + ["T" + str(n) for n in range(100)]
        d, _, _ = collect({"A": info(10, 25)}, baskets=[dict(BASKETS[0], tickers=symbols)])
        v = d["valuation"]
        self.assertIsNone(v["baskets"]["all"]["value"])
        self.assertIsNone(v["baskets"]["all"]["coverage_pct"])
        self.assertEqual(v["history"], OLD["history"])
        self.assertIn("1/101", d["series"]["pe"]["error_note"])

    def test_retains_prior_value_chart_and_marks_stale(self):
        before = {"valuation": deepcopy(OLD),
                  "series": {"pe": {"asof": "2026-12-19", "value": 12, "chart": True}}}
        d, charts, _ = collect({"A": info(50, 18)}, prev=before)
        current = d["series"]["pe"]
        self.assertTrue(current["stale"])
        self.assertEqual((current["value"], current["asof"]), (12, "2026-12-19"))
        self.assertIn("1/3", current["error_note"])
        refresh_check.reuse_charts(d["series"], charts,
                                    {"pe": {"dates": ["2026-12-18", "2026-12-19"], "values": [11, 12]}})
        self.assertTrue(current["chart"])
        self.assertEqual(before["valuation"], OLD)

    def test_currency_conversion_only_for_won_and_loss_makes_multiple_larger(self):
        quotes = {"A": info(400, 20), "B": info(100, -20), "C": info(125000, 10, "KRW")}
        d, charts, calls = collect(quotes)
        self.assertCountEqual(calls, quotes)
        self.assertEqual(d["valuation"]["baskets"]["us"]["value"], 33.33)
        self.assertEqual(d["series"]["pe"]["value"], 24)
        self.assertEqual(charts["pe"]["values"], [11, 12, 24])
        for fx in (None, 0, -1, float("nan"), float("inf")):
            with self.subTest(fx=fx):
                v = collect(quotes, fx=fx)[0]["valuation"]
                self.assertEqual(v["baskets"]["us"]["value"], 33.33)
                self.assertIsNone(v["baskets"]["all"]["value"])

    def test_threshold_is_cap_weighted_with_known_denominator(self):
        for cap in (20, 20.001):
            for pe in (0, None, float("nan"), float("inf")):
                d, _, _ = collect({"A": info(40, 10), "B": info(40, 20), "C": info(cap, pe)})
                b = d["valuation"]["baskets"]["all"]
                self.assertEqual(b["value"], 13.33 if cap == 20 else None)
                self.assertEqual(b["used"], 2)

    def test_bad_inputs_never_write_an_observation(self):
        for item in (info(10, 2, "EUR"), info(10, 2, None), info(0, 2), info(-1, 2),
                     info(True, 2), info(float("nan"), 2), info(float("inf"), 2), info(1000, -1)):
            d, _, _ = collect({"A": info(40, 10), "B": info(40, 20), "C": item})
            self.assertEqual(d["valuation"]["history"]["all"], OLD["history"]["all"])
            self.assertIsNone(d["valuation"]["baskets"]["all"]["value"])
            json.dumps(d, allow_nan=False)

    def test_success_frozen_and_only_failed_basket_retried_once(self):
        quotes = {"A": info(10, 10), "B": info(10, 10)}
        first, _, _ = collect(quotes)
        prior = deepcopy(first)
        second, _, _ = collect({t: info(10, 20) for t in "ABC"}, first)
        self.assertEqual(first, prior)
        self.assertEqual(second["valuation"]["history"]["us"], [[str(TODAY), 10]])
        self.assertEqual(second["valuation"]["history"]["all"][-1], [str(TODAY), 20])
        self.assertEqual(collect({}, second)[2], [])
        failed = collect({}, first)[0]
        self.assertEqual(collect({}, failed)[2], [])
        self.assertEqual(failed["valuation"]["history"], first["valuation"]["history"])

    def test_alphabet_does_not_count_twice_or_disappear_if_one_class_missing(self):
        cfg = json.loads((Path(fetch.ROOT)/"config/dashboard.json").read_text())["valuation"]
        spec = dict(next(x for x in cfg["baskets"] if x["id"] == "nasdaq100"), id="all")
        for members in (["GOOG", "A", "GOOGL"], ["A", "GOOG"], ["GOOGL", "A"]):
            with patch.object(fetch, "nasdaq100_tickers", return_value=members):
                d, _, calls = collect({"GOOG": info(100, 10), "GOOGL": info(100, 10),
                                       "A": info(100, 20)}, baskets=[spec])
            self.assertCountEqual(calls, ["A", "GOOGL" if "GOOGL" in members else "GOOG"])
            self.assertEqual(d["series"]["pe"]["value"], 13.33)
            self.assertIsNone(d["series"]["pe"]["diff"])
            self.assertEqual(d["series"]["pe"]["basis_since"], str(TODAY))

    def test_no_new_value_when_list_missing(self):
        spec = dict(BASKETS[0], source="wikipedia_nasdaq100")
        with patch.object(fetch, "nasdaq100_tickers", side_effect=TimeoutError):
            d, _, calls = collect({}, baskets=[spec])
        self.assertEqual(calls, [])
        self.assertIsNone(d["valuation"]["baskets"]["all"]["value"])

    def test_guard_rejects_incomplete_and_inconsistent_daily_records(self):
        v = collect({t: info(10, 20) for t in "ABC"})[0]["valuation"]
        refresh_check.verify_valuation(OLD, v)
        for change in (dict(known=1), dict(total=0), dict(used=4), dict(used=0),
                       dict(coverage_pct=79.99), dict(tickers=["A", "A", "B"]), dict(value=21)):
            broken = deepcopy(v)
            broken["baskets"]["all"].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "PER"):
                refresh_check.verify_valuation(OLD, broken)
        for suffix in ([["2026-12-21", 20]], [["2026-12-19", 0]], [["2026-12-20", -1]],
                       [["2026-12-20", float("nan")]], []):
            broken = deepcopy(v)
            broken["history"]["all"] = OLD["history"]["all"] + suffix
            with self.assertRaisesRegex(ValueError, "PER"):
                refresh_check.verify_valuation(OLD, broken)

    def test_guard_accepts_legacy_history_and_2000_day_rotation(self):
        v = deepcopy(OLD)
        v["history"]["all"] = [[str(TODAY - dt.timedelta(days=n)), 10] for n in range(2000, 0, -1)]
        refresh_check.verify_valuation(v, deepcopy(v))
        after = collect({t: info(10, 20) for t in "ABC"}, {"valuation": v})[0]["valuation"]
        self.assertEqual(len(after["history"]["all"]), 2000)
        refresh_check.verify_valuation(v, after)
        refresh_check.verify_history({"valuation": v}, {"valuation": after, "weeklyAudit": {}})

    def test_previous_membership_date_stays_visible_on_wikipedia_failure(self):
        prev = {"valuation": deepcopy(OLD)}
        prev["valuation"]["baskets"]["all"] = {"tickers": ["A"]}
        spec = dict(BASKETS[0], source="wikipedia_nasdaq100")
        with patch.object(fetch, "nasdaq100_tickers", side_effect=TimeoutError):
            d, _, _ = collect({"A": info(10, 2)}, prev, baskets=[spec])
        self.assertIn("2026-12-19 구성 목록", d["series"]["pe"]["note"])
