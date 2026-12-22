import datetime as dt
import unittest
from types import SimpleNamespace

import market_business as business
import market_checkup as outcomes3
import market_extension as archive
import market_outcomes as outcomes
import market_panel as panel
import market_selection as selection
import market_summary as summary
import market_turns as turns
import market_units as units
import numpy as np


class HistoricalRecords(unittest.TestCase):
    def test_month_end_convention_is_not_a_ticker_guess(self):
        row = dict(ending=dt.date(2023, 7, 31), submitted=dt.date(2023, 8, 10))
        self.assertEqual(panel.instance(dict(row, instance="xyz-20230729_htm.xml")), "XYZ")
        for name in ("xyz-20230629_htm.xml", "abc-20230229_htm.xml", "../xy-20230731_htm.xml"):
            self.assertIsNone(panel.instance(dict(row, instance=name)))

    def test_quarterly_and_year_to_date_are_not_interchangeable(self):
        f = dict(
            fp="FY", ending=dt.date(2022, 12, 31), v0_4_0=800, diluted4=15, v4_4_0=50, v11_4_0=30, v12_4_0=9
        )
        q = dict(
            fp="Q3", ending=dt.date(2022, 9, 30), v0_3_0=560, diluted3=15, v4_3_0=30, v11_3_0=25, v12_3_0=6
        )
        result = panel.statement(f, q)
        self.assertEqual(
            [result[k] for k in ("revenue", "shares_diluted", "net_income", "fcf")], [240, 15, 20, 2]
        )
        self.assertNotIn("revenue", panel.statement(f, dict(q, fp="Q2")))
        self.assertNotIn("revenue", panel.statement(dict(f, v1_4_0=765), q))
        self.assertNotIn("fcf", panel.statement(f, dict(q, v11_3_0=None)))

    def test_future_filing_and_directory_cannot_change_the_choice(self):
        row = dict(t="AAA", sic="2810", cik=123, end="2023-03-31", filed="2023-05-06", family="business")
        market = SimpleNamespace(days=["2023-05-01", "2023-05-08"], at=lambda _: {})
        registry = {"2022-01-01": {123: "AAA"}, "2023-05-09": {123: "BBB"}}
        a, b = selection.freeze([row, dict(row, t="BBB", filed="2023-05-09")], registry, market, [0, 1])
        self.assertFalse(a["obs"])
        self.assertEqual(b["obs"][0]["t"], "AAA")
        self.assertEqual(b["obs"][0]["reason"], "price")

    def test_business_record_uses_the_same_issuer_season_and_censored_end(self):
        r = dict(cik=11, fp="Q1", family="business", sales=20, end="2021-03-31", filed="2021-05-05", acc="x")
        end = dict(r, op=4, sales=45, end="2026-03-31", filed="2026-05-01")
        self.assertTrue(business.follow(r, [end], 5)["hit"])
        for invalid in (
            dict(end, cik=33),
            dict(end, fp="Q3"),
            dict(end, filed="2027-01-03"),
            dict(end, op=None),
        ):
            self.assertIsNone(business.follow(r, [invalid], 5))
        self.assertTrue(business.follow(r, [dict(end, sales=14, op=-1)], 5)["fail"])

    def test_early_is_a_separate_hypothesis(self):
        row = dict(
            family="business",
            growth=18,
            prior=-10,
            opMargin=2,
            improvement=3,
            perShare=13,
            dilution=3,
            quarters=7,
            liabilities=50,
            sales=80e6,
            base=15e6,
            fcf=10,
        )
        self.assertEqual(turns.classify(row), dict(code="rebound", stage="unpriced"))
        self.assertEqual(turns.classify(dict(row, gaps={"ps": -1}))["stage"], "relative")
        self.assertIsNone(turns.classify(dict(row, dilution=20)))

    def test_date_math_and_calendar_year(self):
        self.assertEqual(outcomes.advance("2024-02-29", 12), "2025-02-28")
        self.assertEqual(outcomes.advance("2023-08-31", 6), "2024-02-29")


class PriceUnits(unittest.TestCase):
    def test_long_history_requires_positive_overlap_and_exact_endpoint(self):
        prices = {"X": {"2019-06-11": 3, units.ANCHOR: 12}}
        m = SimpleNamespace(close={"X": [6.0]})
        self.assertEqual(archive.joined(prices, "X", "2019-06-11", m, 0, 2), 4)
        for q in (None, 0, 1, 3):
            self.assertIsNone(archive.joined(prices, "X", "2019-06-11", m, 0, q))
        self.assertIsNone(archive.joined(prices, "X", "2019-06-12", m, 0, 2))
        self.assertEqual(
            archive.extend(4, dict(status="reported", gain=-50)), dict(status="reported", gain=100)
        )
        self.assertEqual(archive.extend(4, dict(status="cancel", gain=-100))["gain"], -100)
        self.assertNotIn("gain", archive.extend(4, dict(status="absent")))
        self.assertNotIn("gain", archive.extend(None, dict(status="close", gain=10)))

    def test_long_history_identity_cannot_jump_between_companies(self):
        chain = [
            dict(filed=d, acc=i)
            for i, d in enumerate(["2019-01-01", "2019-05-02", "2019-08-02", "2019-11-02", "2020-03-05"])
        ]
        codes = {0: "ABC", 1: "ABC", 3: "ABC", 4: "ABC"}

        def check(records, names):
            return archive.confirm(records, names, "ABC", "2019-06-11", "2020-06-11")

        self.assertTrue(check(chain, codes))
        self.assertFalse(check(chain, {**codes, 2: "XYZ"}))
        self.assertFalse(check(chain, {**codes, 0: None}))
        self.assertFalse(check(chain[:-1], codes))
        self.assertFalse(check(chain[:2] + chain[-1:], codes))

    def test_bulk_restatement_needs_a_stable_simple_ratio(self):
        self.assertEqual(units.estimate([5.0001] * 24 + [1]), 5)
        self.assertEqual(units.estimate([1 / 23] * 25), 1 / 23)
        self.assertEqual(units.estimate([1.622] * 25), 0)
        self.assertEqual(units.estimate([1] * 9 + [5] * 7), 0)
        self.assertIsNone(units.estimate([5] * 4))
        self.assertEqual(units.estimate([0.00002] * 15), 0)

    def test_accounting_units_and_preexisting_reference_only(self):
        row = dict(t="XYZ", cik=1, shares=33)
        self.assertEqual(units.multiplier(5, row, row), 5)
        self.assertEqual(units.multiplier(5, dict(row, shares=162), row), 1)
        self.assertIsNone(units.multiplier(5, dict(row, cik=2), row))
        self.assertIsNone(units.multiplier(5, dict(row, shares=85), row))
        self.assertEqual(units.multiplier(None, row, None), 1)
        self.assertIsNone(units.multiplier(0, row, row))

    def test_split_after_a_filing_and_before_the_decision(self):
        r = dict(t="X", cik=7, shares=100, filed="2024-03-11")
        m = SimpleNamespace(
            days=["2024-03-11", "2024-03-12", "2024-03-13"],
            close={"X": np.array([95.0, 94.0, 45.0])},
            at=lambda i: dict(X=dict(price=[95, 94, 45][i], dollars=5e6)),
        )
        self.assertNotIn("conflict", units.basis_quotes(m, 1, {"X": r}, {}, {})["X"])
        self.assertTrue(units.basis_quotes(m, 2, {"X": r}, {}, {})["X"]["conflict"])
        m.days = ["2022-04-04", "2022-04-05", "2022-04-06"]
        early = dict(r, filed="2022-04-04")
        q = units.basis_quotes(m, 1, {"X": early}, {7: early}, {"X": 2})["X"]
        self.assertEqual(q, dict(price=188, dollars=5e6))


class AccountingAttribution(unittest.TestCase):
    def setUp(self):
        self.start = dict(
            cik=18,
            fp="Q3",
            family="business",
            end="2022-09-30",
            filed="2022-10-26",
            net=100,
            sales=400,
            ttmMargin=22,
            model={"cases": [{}, dict(mode="profit", growth=25, need=12)]},
        )
        self.end = dict(
            cik=18,
            fp="Q3",
            family="business",
            end="2025-09-30",
            filed="2025-10-31",
            acc="new",
            net=150,
            sales=800,
            ttmMargin=21,
        )

    def test_different_issuer_wrong_season_late_and_duplicate_are_unknown(self):
        for p in (
            dict(self.end, cik=27),
            dict(self.end, family="finance"),
            dict(self.end, fp="Q1"),
            dict(self.end, end="2025-07-31"),
            dict(self.end, filed="2025-11-12"),
        ):
            self.assertIsNone(outcomes3.pair(self.start, outcomes3.index([p], {18, 27}), "2025-11-01"))
        self.assertIsNone(outcomes3.pair(self.start, outcomes3.index([self.end] * 2, {18}), "2025-11-01"))

    def test_loss_remains_in_denominator_and_not_a_growth_rate(self):
        success = outcomes3.check(self.start, self.end)
        self.assertTrue(success["enough"])
        self.assertFalse(success["realized"])
        negative = outcomes3.check(self.start, dict(self.end, net=-10))
        self.assertNotIn("income", negative)
        self.assertFalse(negative["enough"])
        turn = outcomes3.check(dict(self.start, net=-10), self.end)
        self.assertEqual(turn["status"], "turn")
        self.assertNotIn("enough", turn)
        result = outcomes3.evaluate(
            [
                dict(observed=success, z=dict(gain=2)),
                dict(observed=negative, z=dict(gain=65)),
                dict(observed=turn, z={}),
                dict(z={}),
            ]
        )
        self.assertEqual((result["n"], result["linked"], result["comparable"], result["same"]), (4, 3, 2, 1))
        self.assertEqual((result["onlyStock"], result["onlyEarnings"], result["negative"]), (1, 1, 1))


class OutcomeChecks(unittest.TestCase):
    def setUp(self):
        self.market = SimpleNamespace(
            days=["2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07"],
            close={"XYZ": np.array([90.0, 100.0, 55.0, 40.0])},
        )
        self.row = {"t": "XYZ", "cik": 712, "filed": "2024-02-23"}
        self.notice = dict(after="2024-03-04", date="2024-03-07", ratio=2, cover=True, applied=True)

    def run_case(self, event=None, notice=None, filings=()):
        return outcomes.Outcomes(
            self.market,
            {712: filings},
            {712: [notice]} if notice else {},
            {("XYZ", 712): event} if event else {},
        ).result(self.row, 1, 3)

    def test_split_needs_a_unique_price_break_and_an_independent_filing(self):
        self.assertEqual(self.run_case()["status"], "break")
        fixed = self.run_case(notice=self.notice)
        self.assertAlmostEqual(fixed["gain"], -20)
        self.assertAlmostEqual(fixed["drawdown"], -27.2727)
        self.assertEqual(self.run_case(notice=dict(self.notice, applied=False))["status"], "split")
        self.assertEqual(self.run_case(notice=dict(self.notice, after=None))["status"], "split")
        self.assertEqual(self.run_case(notice=dict(self.notice, ratio=4))["status"], "split")
        self.assertEqual(
            self.run_case(notice=self.notice, filings=[("2024-03-06", "ABC", "x")])["status"], "identity"
        )

    def test_absent_exit_cash_and_cancel_are_distinct(self):
        term = dict(kind="cash", date="2024-03-06", amount=110)
        self.assertEqual(self.run_case(term)["status"], "conflict")
        self.market.close["XYZ"][2:] = 0
        self.assertEqual(self.run_case()["status"], "absent")
        self.assertEqual(self.run_case(term)["gain"], 10)
        self.assertEqual(self.run_case(dict(term, kind="cancel", amount=0))["gain"], -100)
        self.assertEqual(self.run_case(dict(term, amount=700))["status"], "terms")

    def test_no_second_credit_for_an_already_adjusted_split(self):
        self.market.days = ["2023-03-01", "2023-03-02", "2023-03-03", "2023-03-06"]
        self.market.close["XYZ"] = np.array([19.0, 20.0, 21.0, 25.0])
        row = dict(self.row, filed="2023-02-28")
        notice = dict(self.notice, after="2023-03-01", date="2023-03-06", ratio=5)
        for scale in (0, 2, 5):
            z = outcomes.Outcomes(self.market, {}, {712: [notice]}, {}, {"XYZ": scale}).result(row, 1, 3)
            if scale == 5:
                self.assertEqual(z["gain"], 25)
                self.assertEqual(z["adjusted"], 5)
            else:
                self.assertEqual(z["status"], "split")

    def test_unknowns_remain_in_denominator_and_repeats_share_issuer(self):
        def entry(cik, z, day="2022-03-01"):
            return dict(r=dict(cik=cik), z=z, day=day, SPY=5, QQQ=8)

        x = summary.summarize(
            [
                entry(1, dict(gain=120, status="close")),
                entry(2, dict(status="entry")),
                entry(1, dict(gain=10, status="cash"), "2022-12-01"),
                entry(3, dict(gain=-100, status="cancel")),
            ]
        )
        self.assertEqual((x["n"], x["issuers"], x["known"], x["exits"]), (4, 3, 3, 2))
        self.assertEqual((x["lower"], x["upper"], x["floor"]), (50, 75, -17.5))
        self.assertEqual((x["trim"], x["first"]), (-100, 10))
