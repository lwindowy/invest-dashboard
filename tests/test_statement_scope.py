import datetime as dt
import unittest
from copy import deepcopy

import capital_metrics
import daily_review
import fundamentals
import research_profiles
import financials
import hidden
import statement_scope as scope


DAY = dt.date(2026, 12, 20)


class ScopeTest(unittest.TestCase):
    def test_prefer_company_total_and_preserve_unknowns(self):
        for cik, acc, sales, expected in (
            (scope.IREN, scope.Q1, 200, -5), (scope.IREN, "new", 200, None),
            (scope.IREN, scope.Q1, 199, None), (9, scope.Q1, 200, 2757.14),
        ):
            row = dict(cik=cik, acc=acc, end="2026-09-30", tag=scope.AI, sales=sales * 10**6,
                       base=7_000_000, growth=2757.14)
            hidden.correct_scope({"rows": [row]})
            if expected is None:
                self.assertEqual(row["tag"], "partial")
            else:
                self.assertEqual(row["growth"], expected)
        row = dict(cik=scope.IREN, acc=scope.Q1, tag=scope.TOTAL, end="2026-09-30", growth=-5)
        hidden.correct_scope({"rows": [row]})
        self.assertEqual(row["tag"], scope.TOTAL)

    def test_ytd_checks_accession_start_and_original_amount(self):
        def run(n, start="2026-07-01", acc=scope.Q1):
            return scope.capex(scope.IREN, start, "2026-09-30", n, DAY, acc)[0]
        self.assertEqual(run(2131000000), 4824000000)
        self.assertEqual(run(4824000000), 4824000000)
        self.assertIsNone(run(2131000000, "2026-06-01"))
        self.assertIsNone(run(2131000000, acc="amended"))
        self.assertIsNone(run(2100000000))
        self.assertIsNone(scope.capex(scope.IREN, "2026-10-01", "2026-12-31", 2, "2027-03-01")[0])
        self.assertIsNone(scope.capex(scope.IREN, "2026-07-01", "2026-09-30", 2131000000, "2026-11-04")[0])
        self.assertEqual(scope.capex(4, "2026-07-01", "2026-09-30", 2, DAY)[0], 2)

    def test_paused_review_keeps_decision_but_shows_consolidated_growth(self):
        old = dict(end="2026-09-30", growth=2757.14, margin=-93, before=-1085.7)
        item = dict(ticker="IREN", acc=scope.Q1, scale=old, status="보류")
        state = dict(paused="SEC", bySector={"IT": dict(results=[item])},
                     results=[dict(item, cik=123), dict(item, acc="another")],
                     notes={scope.Q1: dict(item, cik=scope.IREN)})
        r = dict(t="IREN", cik=scope.IREN, end=old["end"], tag=scope.TOTAL, acc=scope.Q1,
                 sales=228_000_000, base=240_000_000, growth=-5, op=-186_000_000, old=-76_000_000)
        data = dict(dailyReview=state)
        for bad in ([dict(r, sales=200_000_000)], [r, r], [dict(r, scopeConflict=True)]):
            daily_review.reconcile_scales(data, dict(rows=bad))
            self.assertIs(data["dailyReview"], state)
        daily_review.reconcile_scales(data, dict(rows=[r]))
        out = data["dailyReview"]
        self.assertEqual(out["paused"], "SEC")
        self.assertEqual(out["results"], state["results"])
        self.assertNotIn("priorScale", item)
        for review in (out["bySector"]["IT"]["results"][0], out["notes"][scope.Q1]):
            self.assertEqual(review["priorScale"], old)
            self.assertEqual(review["status"], "보류")
            self.assertEqual(review["scale"], dict(end=old["end"], growth=-5, margin=-81.6,
                                                   before=-31.7, change=-49.9))
        daily_review.reconcile_scales(data, dict(rows=[r]))
        self.assertEqual(data["dailyReview"], out)

    def test_partial_or_ambiguous_sales_cannot_create_a_fresh_review(self):
        r = dict(sales=130_000_000, base=100_000_000, growth=30, op=20_000_000,
                 old=5_000_000, prior=20, tag=scope.TOTAL, end="2026-09-30")
        m = dict(cash=100, liquidity=2, dilution=5, margin=2)
        self.assertEqual(daily_review.decide(r, m, [1, 1, 1])[0], "정성 검토")
        for bad in (dict(r, tag="partial"), dict(r, scopeConflict=True)):
            self.assertEqual(daily_review.decide(bad, m, [1, 1, 1])[0], "자료 부족")
            self.assertFalse(fundamentals.scale(bad))
            self.assertIsNone(research_profiles.income(bad, []))

    def test_ytd_xml_period(self):
        r = dict(end="2026-09-30", acc=scope.Q1, cik=scope.IREN, tag="Revenues")
        fields = {capital_metrics.OCF: 529, capital_metrics.CAPEX: 2131, "Revenues": 228,
                  "ShareBasedCompensation": 106}
        gaap = {key: {"units": {"USD": [dict(start="2026-07-01", end=r["end"], accn=scope.Q1,
                                             filed="2026-11-05", val=n * 10**6)]}} for key, n in fields.items()}
        calc = capital_metrics.year_to_date(r, gaap)
        self.assertEqual(calc["fcf"], -4295_000_000)
        self.assertEqual(calc["sbcPct"], 46.5)

    def test_reconcile_cash_and_growth_across_precision_change(self):
        qs = []
        for start, end, rev, ppe, ocf in [
            ("2025-07-01", "2025-09-30", 7000, 180000, 142000),
            ("2025-10-01", "2025-12-31", 184692, 540001, 72004),
            ("2026-01-01", "2026-03-31", 144795, 949156, 75322),
            ("2026-04-01", "2026-06-30", 137225, 1328849, 1811092),
            ("2026-07-01", "2026-09-30", 200000, 2131000, 529000),
        ]:
            qs.append(dict(start=start, end=end, revenue=rev*1000, cost_of_revenue=46_000_000,
                           gross_profit=None, capex=ppe*1000, ocf=ocf*1000, op_income=-186_000_000,
                           sbc=106_000_000, net_income=None, rnd=None, roe_pct=None, roic_pct=None))
        co = dict(currency="USD", cik=scope.IREN, quarterly=qs, stale=True)
        data = dict(fetched="2026-12-19", companies={"T": co})
        first = deepcopy(financials.reconcile(data, DAY))
        self.assertEqual(qs[-1]["revenue_growth_pct"], -5)
        self.assertEqual(qs[-1]["op_margin_pct"], -81.6)
        self.assertEqual(qs[-1]["sbc_pct"], 46.5)
        self.assertEqual(qs[-1]["gross_profit"], 182000000)
        self.assertEqual(co["ttm"]["revenue"], 694712000)
        self.assertEqual(co["ttm"]["fcf"], -6389669000)
        self.assertTrue(co["stale"])
        self.assertEqual(financials.reconcile(data, DAY), first)
        qs[-1]["capex"] = 1
        financials.reconcile(data, DAY)
        self.assertIsNone(co["ttm"]["fcf"])
        self.assertIsNone(qs[-1]["fcf_growth_pct"])
