import datetime as dt
import unittest
from types import SimpleNamespace

import market_business as business
import market_outcomes as outcomes
import market_panel as panel
import market_selection as selection
import market_summary as summary
import market_turns as turns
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
