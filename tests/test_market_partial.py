import copy
import datetime as dt
import unittest

import market_basis
import market_demand
import market_partial as partial
import market_screen
import watch_sources
from test_watch_sources import CIK, END, FILED, TODAY, T, docs, statement


class IncompleteFiling(unittest.TestCase):
    def missing(self):
        raw = statement()
        raw["quarterly"][0].pop("revenue")
        return raw

    def check(self, raw, records=None):
        return partial.recover(raw, T, CIK, records or docs(), TODAY)

    def test_incomplete_revenues_only_support_cash_research(self):
        raw = self.missing()
        with self.assertRaises(ValueError):
            watch_sources.statements(raw, T, CIK, docs(), TODAY)
        record = self.check(raw)
        self.assertEqual(record["partial"], "noSales")
        q = record["quarterly"][-1]
        self.assertNotIn("revenue", q)
        self.assertLess(q["fcf"], 0)
        values = market_basis.basis("2834", record["quarterly"])
        self.assertNotIn("sales", values)
        self.assertNotIn("ocf", values)  # one quarterly cash flow is not four
        self.assertNotIn("months", partial.burn(values, [q]))

    def test_negative_spending_does_not_become_an_inflow(self):
        raw = statement()
        raw["quarterly"][0]["capex"] = -1_000_000
        result = self.check(raw)
        self.assertEqual(result["partial"], "outlay")
        q = result["quarterly"][-1]
        self.assertNotIn("capex", q)
        self.assertNotIn("fcf", q)
        self.assertLess(q["ocf"], 0)
        self.assertFalse(watch_sources.periods(raw, "quarterly", TODAY))

    def test_future_wrong_or_ambiguous_reports_never_enter_the_fallback(self):
        raw = self.missing()
        for edits in (
            dict(currency="EUR"),
            dict(checks=dict(raw["checks"], reconciles="off")),
            dict(quarterly=raw["quarterly"] * 2),
        ):
            self.assertFalse(self.check(dict(raw, **edits)))
        for edits in (
            dict(filed="2027-01-20"),
            dict(form="10-Q (derived from YTD)"),
            dict(revenue=-5000),
            dict(period_end="2026-06-30"),
        ):
            item = copy.deepcopy(raw)
            item["quarterly"][0].update(edits)
            self.assertFalse(self.check(item))
        for events in (docs() * 2, [dict(docs()[0], form="10-K")], [dict(docs()[0], codes=["4.02"])]):
            self.assertFalse(self.check(raw, events))
        with self.assertRaises(ValueError):
            self.check(dict(raw, cik=CIK + 1))

    def fourth(self):
        raw = statement()
        qs = []
        for end in ("2025-12-31", "2026-03-31", "2026-06-30", END):
            filed = FILED if end == END else (dt.date.fromisoformat(end) + dt.timedelta(days=35)).isoformat()
            qs.append(
                dict(
                    period_end=end,
                    filed=filed,
                    revenue=200,
                    net_income=50,
                    capex=20,
                    operating_cash_flow=60,
                    shares_diluted_adj=100,
                    shares_diluted_filled_source="shares_diluted",
                    form="10-K" if end == END else "10-Q",
                )
            )
        raw["quarterly"] = qs
        raw["checks"].update(share_scale="ok", shares="ok")
        raw["splits"] = []
        raw["annual"] = [dict(qs[-1], revenue=800, net_income=200, capex=80, operating_cash_flow=240)]
        return raw, [dict(docs()[0], form="10-K")]

    def test_full_year_never_replaces_a_quarter(self):
        raw, events = self.fourth()
        q = self.check(raw, events)["quarterly"][-1]
        self.assertEqual((q["fcf"], q["net_income"], q["revenue"]), (40, 50, 200))
        self.assertNotIn("shares_diluted", q)
        raw["annual"][0]["capex"] += 1
        last = self.check(raw, events)["quarterly"][-1]
        self.assertNotIn("fcf", last)
        self.assertNotIn("capex", last)
        raw["annual"][0]["revenue"] += 1
        self.assertIsNone(self.check(raw, events))

    def test_no_sales_in_either_period_requires_earnings_match(self):
        raw, events = self.fourth()
        for q in raw["quarterly"] + raw["annual"]:
            q.pop("revenue")
        self.assertEqual(self.check(raw, events)["partial"], "noSales")
        raw["annual"][0]["net_income"] += 1
        self.assertIsNone(self.check(raw, events))

    def test_securities_are_not_immediately_spendable_cash(self):
        row = dict(family="business", cash=100, fcf=-200, ocf=-80)
        both = partial.burn(row, [dict(short_investments=300)])
        self.assertEqual((both["basis"], both["months"], both["withInvestments"]), ("fcf", 6, 24))
        without = partial.burn(dict(row, fcf=None), [dict()])
        self.assertEqual((without["basis"], without["months"]), ("ocf", 15))
        self.assertNotIn("withInvestments", without)
        self.assertNotIn("months", partial.burn(dict(row, fcf=0), [dict()]))
        self.assertFalse(partial.burn(dict(row, family="finance"), [dict()]))

    def test_never_in_price_or_demand_ranking(self):
        row = dict(
            t=T, cik=CIK, sic="3613", family="business", end=END, filed=FILED, acc="x", shares=5e7, growth=40
        )
        for reason in ("noSales", "outlay", "annualQuarter"):
            x = market_screen.run(
                {T: dict(row, partial=reason)}, {T: dict(price=123, conflict=True)}, str(TODAY)
            )[T]
            market_demand.compare([x], str(TODAY))
            self.assertEqual((x["reason"], x["status"]), (reason, "hold"))
            for key in ("price", "pe", "score", "rank", "pulse", "peer", "slot"):
                self.assertNotIn(key, x)
