"""Cross-issuer comparisons use only matching records. Period and source regressions stay visible."""

import unittest

import watch_numbers as numbers
import watch_sectors as sectors
import watch_sources as sources
from test_watch_sources import CIK, END, TODAY, T, docs, statement


def sample():
    rows = []
    for i, end in enumerate(("2025-06-30", "2025-09-30", "2026-06-30", "2026-09-30")):
        rows.append(
            dict(
                end=end,
                revenue=100,
                gross_profit=20 if i < 2 else 40,
                op_income=5,
                cash=20,
                short_investments=10,
                current_assets=25,
                current_liabilities=4,
                debt_current=10,
                debt=15,
                ocf=12,
                capex=10,
                receivables=25,
                inventory=30,
            )
        )
    return numbers.dated_rows(rows, TODAY, "quarter")


class Numbers(unittest.TestCase):
    def test_two_sided_balances_and_reconciliation(self):
        rows = sample()
        f = numbers.financial_picture(rows, [], TODAY)
        self.assertTrue(f["overlap"])
        self.assertNotIn("liquid", f)
        self.assertEqual(f["debtCoverage"], 2)
        table = {x["key"]: x for x in f["efficiency"]["rows"]}
        self.assertEqual(table["collection"]["current"], 23)
        self.assertEqual(table["inventoryDays"]["current"], 46)
        self.assertEqual(table["inventoryDays"]["prior"], 34.5)
        self.assertEqual(table["grossMargin"]["change"], 20)
        partial = numbers.financial_picture(rows[1:], [], TODAY)
        self.assertNotIn("collection", [x["key"] for x in partial["efficiency"]["rows"]])
        rows[-1]["current_assets"] = 35
        self.assertEqual(numbers.financial_picture(rows, [], TODAY)["liquid"], 30)

    def test_no_use_of_invalid_shares_or_future_split(self):
        a = statement()
        a["checks"].update(share_scale="ok", shares="ok")
        a["quarterly"][0].update(shares_diluted_filled_source="shares_diluted", shares_diluted_adj=10)
        a.update(splits=[])
        self.assertEqual(sources.periods(a, "quarterly", TODAY)[0]["shares_diluted"], 10)
        for item in [
            dict(a, checks=dict(a["checks"], shares="invalid:scale")),
            dict(a, splits=[{"date": "2027-01-01", "applied": True}]),
            dict(a, quarterly=[dict(a["quarterly"][0], shares_diluted_filled_filed="2027-01-01")]),
        ]:
            self.assertNotIn("shares_diluted", sources.periods(item, "quarterly", TODAY)[0])

    def test_no_derived_fcf_if_spending_does_not_reconcile(self):
        q = statement()
        q["checks"]["latest_quarter_end"] = "2025-12-31"
        q["quarterly"] = [
            dict(
                revenue=10,
                capex=1,
                operating_cash_flow=2,
                period_end=end,
                filed="2026-02-10",
                form="10-Q" if i != 3 else "10-K (derived from YTD)",
            )
            for i, end in enumerate(("2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"))
        ]
        q["annual"] = [
            dict(revenue=40, capex=5, operating_cash_flow=8, period_end="2025-12-31", filed="2026-02-10")
        ]
        report = [dict(docs()[0], form="10-K", date="2026-02-10", end="2025-12-31")]
        day = TODAY.replace(month=3, day=1)
        a = sources.statements(q, T, CIK, report, day)["quarterly"][-1]
        self.assertNotIn("fcf", a)
        self.assertNotIn("capex", a)
        self.assertEqual(a["ocf"], 2)

    def test_stale_inputs_do_not_rewrite_latest_or_bypass_correction(self):
        old = dict(numbers.financial_picture(sample(), [], TODAY), kind="public", currency="USD")
        item = dict(ticker=T, cik=CIK, market="us", report={"financial": old})
        kept = numbers.preserve(item, {}, [], TODAY)
        self.assertTrue(kept["waiting"])
        self.assertNotIn("waiting", old)
        self.assertFalse(
            numbers.valuation(
                dict(currency="USD", fund=dict(market_cap=20, currency="USD", fetched=str(TODAY))), kept, TODAY
            )
        )
        self.assertEqual(numbers.preserve(item, {"blocked": "currency"}, [], TODAY), {"blocked": "currency"})
        self.assertEqual(
            numbers.preserve(item, {}, [dict(docs()[0], codes=["4.02"])], TODAY)["blocked"], "correction"
        )
        self.assertEqual(numbers.preserve(dict(item, market="kr"), {}, [], TODAY), {})

    def test_period_alignment_dedup_and_business_over_legacy_code(self):
        def peer(cik, n=10):
            return dict(sic="4899", cik=cik, growth=n, sales=100 + n, base=100, end=END)

        item = dict(ticker=T, cik=CIK, market="us")
        f = numbers.financial_picture(sample(), [], TODAY)
        rows = {
            "A": peer(1),
            "B": peer(2, 20),
            "C": peer(3, 30),
            "X": peer(1),
            "Y": dict(peer(4), end="2026-06-30"),
            "Z": dict(peer(5), scopeConflict=True),
            "D": dict(peer(6), growth=8),
        }
        result = sectors.growth_peers(item, peer(CIK), f, rows, TODAY)
        self.assertEqual((result["n"], result["median"]), (3, 20))
        rows["X"] = peer(1, 2)
        self.assertEqual(sectors.growth_peers(item, peer(CIK), f, rows, TODAY), {})
        # A financial SIC code for IREN is not the business comparison set.
        rows["CRWV"] = dict(peer(1769628), sic="7372")
        item.update(ticker="IREN", cik=1878848)
        result = sectors.growth_peers(item, dict(sic="6199"), f, rows, TODAY)
        self.assertEqual(result["peers"][0]["t"], "CRWV")
        self.assertNotIn("median", result)
        self.assertTrue(result["curated"])
