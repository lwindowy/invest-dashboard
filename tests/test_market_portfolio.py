"""Independent arithmetic and membership checks on all quarterly accounts."""

import json
import math
import unittest
from pathlib import Path

import market_portfolio as mp
from market_sessions import next_date

ROOT = Path(__file__).resolve().parents[1] / "site/studies"
F = 0.0025


def interval(start, end, *rows):
    return dict(start=start, end=end, prices=dict(SPY=3, QQQ=2), rows=rows)


def position(cik, gain=0, status="close", ticker="EX"):
    return [ticker, cik, "", mp.ALL | 3, status, gain]


class Trades(unittest.TestCase):
    def test_unlevered_fixed_point_and_drift(self):
        b, v = mp.trade(100, {}, {"a": 1}, F)
        self.assertAlmostEqual(b, 100 / (1 + F))
        self.assertAlmostEqual(b, v)
        self.assertEqual(mp.trade(b, {"a": b}, {"a": 1}, F), (b, 0))
        b, v = mp.trade(100, {"a": 25, "b": 75}, {"a": 0.5, "b": 0.5}, F)
        self.assertAlmostEqual(v, 50)
        self.assertAlmostEqual(b, 100 - 50 * F)
        b, v = mp.trade(100, {"a": 100}, {"b": 1}, F)
        self.assertAlmostEqual(b, 100 * (1 - F) / (1 + F))
        self.assertAlmostEqual(v, b + 100)

    def test_disallow_leverage_and_negative_cash(self):
        for money, owned, weights in (
            (-1, {}, {}),
            (1, {"a": 2}, {}),
            (1, {"a": -1}, {}),
            (1, {}, {"a": 0.6, "b": 0.5}),
            (1, {}, {"a": float("nan")}),
        ):
            with self.assertRaises(ValueError):
                mp.trade(money, owned, weights, F)

    def test_entry_failure_keeps_its_uninvested_weight_and_old_position_does_not_roll_over(self):
        periods = [
            interval("2020-01-01", "2020-04-01", position(1, 20)),
            interval("2020-04-01", "2020-07-01", position(2, 20), position(3, None, "entry", "DD")),
            interval("2020-07-01", "2020-10-01"),
        ]
        a = mp.track(periods, "candidate", cost=0)
        self.assertEqual(a["value"], 132)
        self.assertEqual([z["invested"] for z in a["periods"]], [100, 50, 0])
        self.assertEqual(a["periods"][1]["amount"], 180)
        self.assertEqual(a["periods"][2]["amount"], 72)
        basket = mp.track(periods, "basket", cost=0)
        self.assertEqual(basket["value"], 102.01)
        self.assertAlmostEqual(mp.track(periods, "basket", cost=0, benchmark="SPY")["value"], 100 * 1.0015**2)
        periods[1]["start"] = "2020-03-01"
        with self.assertRaises(ValueError):
            mp.track(periods, "basket")

    def test_terminal_marks_and_unresolved_prices_are_different(self):
        rows = [
            position(1, None, "absent"),
            position(2, 20, "cash"),
            position(3, -100, "cancel"),
            position(4, -5, "reported"),
        ]
        a = [interval("2020-01-01", "2020-04-01", *rows)]
        neutral = mp.track(a, "candidate", cost=0)
        adverse = mp.track(a, "candidate", cost=0, missing=-100)
        self.assertEqual(neutral["value"], 78.75)
        self.assertEqual(adverse["value"], 53.75)
        self.assertEqual(neutral["periods"][0]["exits"], 3)
        self.assertEqual(neutral["periods"][0]["unknown"], 1)
        charged = mp.track(a, "candidate")
        self.assertAlmostEqual(charged["value"], (78.75 - 25 * F) / (1 + F), places=5)
        with self.assertRaises(ValueError):
            mp.track([interval("2020-01-01", "2020-04-01", position(1, None))], "candidate")

    def test_omission_never_redistributes_and_cik_is_unique(self):
        p = interval("2020-01-01", "2020-04-01", position(1, 80), position(2, 10))
        self.assertEqual(mp.track([p], "candidate", cost=0, omit=[1])["value"], 105)
        p["rows"] += (position(2, 20),)
        with self.assertRaises(ValueError):
            mp.track([p], "candidate")


class PublishedAccounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = json.loads((ROOT / "market-portfolio.json").read_bytes())
        cls.qs = cls.r["quarters"]

    def test_reconcile_all_rows_against_archived_issuers(self):
        src = json.loads((ROOT / "market-records.json").read_bytes())
        lookup = {}
        for cells in src["rows"]:
            x = dict(zip(src["columns"], cells, strict=True))
            mask = (
                32
                + 16 * (x["growth"] >= 15 and x["prior"] >= 10)
                + 8 * (x["step"] == "pass")
                + 4 * (x["stage"] == "relative")
                + 2 * bool(x["rank"])
                + bool(x["slot"])
            )
            lookup[(x["day"], x["cik"])] = (x["t"], x["acc"], mask)
        self.assertEqual(len(lookup), 18463)
        for q in self.qs:
            self.assertEqual(next_date(q["day"]), q["start"])
            for t, c, acc, mask, reason, gain in q["rows"]:
                self.assertEqual(lookup.pop((q["day"], c)), (t, acc, mask))
                self.assertEqual(gain is not None, reason in {"reported", "close", "cash", "cancel"})
        self.assertFalse(lookup)

    def test_independent_buy_and_hold_and_uncosted_rebalanced_values(self):
        for symbol in ("SPY", "QQQ"):
            factor = math.prod(1 + p["prices"][symbol] / 100 for p in self.qs)
            value = 100 * (1 - F) / (1 + F) * factor
            self.assertAlmostEqual(self.r[symbol.lower()]["value"], value, places=5)
        for key, mask in self.r["masks"].items():
            a = self.r["methods"][key]
            value = 100
            for q, s in zip(self.qs, a["gross"]["periods"], strict=True):
                eligible = [x for x in q["rows"] if x[3] & mask]
                value *= 1 + sum((x[5] or 0) for x in eligible) / (
                    100 * (20 if key == "basket" else len(eligible))
                )
                self.assertAlmostEqual(value, s["balance"], places=5)
            self.assertLess(a["flat"]["value"], a["gross"]["value"])
            self.assertLessEqual(a["loss"]["value"], a["flat"]["value"])

    def test_ledger_derived_only_from_per_period_observations(self):
        self.assertEqual(len(self.qs), 16)
        self.assertEqual(mp.run(self.qs), self.r)
        self.assertEqual(
            [
                sum(q["n"] for q in self.r["methods"][key]["flat"]["periods"])
                for key in ("basket", "candidate", "union", "room", "discountTurn")
            ],
            [158, 290, 637, 255, 261],
        )
