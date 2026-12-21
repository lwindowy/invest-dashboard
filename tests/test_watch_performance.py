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

    def test_prior_year_amendment_does_not_block_a_later_saved_quarter_during_an_outage(self):
        old = dict(numbers.financial_picture(sample(), [], TODAY), kind="sec", currency="USD")
        amendment = dict(docs()[0], form="10-K/A", end="2025-12-31", date="2026-04-30")
        item = dict(ticker=T, cik=CIK, market="us", report={"financial": old}, feed={"docs": [amendment]})
        annual = dict(cik=CIK, currency="USD", annual=[dict(end="2025-12-31", revenue=400)])
        for company in ({}, annual, dict(annual, quarterly=[dict(end="2025-12-31", revenue=100)])):
            saved = numbers.financials(item, {}, company, str(TODAY), TODAY)
            self.assertTrue(saved["waiting"])
            self.assertEqual(saved["end"], END)
        for current in (
            dict(amendment, form="10-Q/A", end=END, date="2026-12-18"),
            dict(amendment, end=None),
            dict(amendment, form="8-K", codes=["4.02"], date="2026-12-19"),
        ):
            item["feed"]["docs"] = [current]
            held = numbers.financials(item, {}, {}, None, TODAY)
            self.assertEqual(held["blocked"], "correction")
            self.assertNotIn("quarters", held)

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


class CapitalQuality(unittest.TestCase):
    def series(self):
        q = [
            dict(
                end=day,
                revenue=100,
                op_income=6,
                net_income=5,
                ocf=3,
                capex=4,
                cash=10 + i,
                debt=20 + 2 * i,
                total_assets=100 + 5 * i,
                total_liabilities=60 + 5 * i,
                equity=40,
                interest_expense=2,
            )
            for i, day in enumerate(("2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"))
        ]
        rows = numbers.dated_rows(q, TODAY, "quarter")
        return numbers.financial_picture(rows, [], TODAY)

    def test_separate_funding_and_operating_cash_and_book_value(self):
        f = self.series()
        q = numbers.capital_quality(f)
        self.assertEqual(q["roa"], 18.18)
        self.assertEqual(q["roe"], 50)
        self.assertEqual(q["turnover"], 3.64)
        self.assertEqual(q["equityPct"], 33.33)
        self.assertEqual(q["coverage"], 3)
        self.assertEqual(q["interest"], 8)
        self.assertEqual((q["cashChange"], q["free"], q["other"], q["debtChange"]), (4, -4, 8, 8))
        bank = numbers.capital_quality(f, special=True)
        self.assertFalse(
            any(k in bank for k in ("coverage", "turnover", "cashChange", "debtChange", "free", "other"))
        )
        self.assertEqual(bank["roe"], q["roe"])

    def test_inconsistent_balance_minority_interest_missing_quarter_or_expense(self):
        f = self.series()
        f["quarters"][0]["equity_total"] = 44
        result = numbers.capital_quality(f)
        self.assertNotIn("equity", result)
        self.assertNotIn("roa", result)
        f["quarters"][0]["total_liabilities"] = 56
        result = numbers.capital_quality(f)
        self.assertIn("roa", result)
        self.assertNotIn("roe", result)
        del f["quarters"][-2]["interest_expense"]
        self.assertNotIn("coverage", numbers.capital_quality(f))
        del f["quarters"][2]
        self.assertFalse(numbers.capital_quality(f))

    def test_sic_health_insurance_gets_funding_and_loss_ratio_questions(self):
        item = dict(ticker="SAMP", cik=999, market="us", feed=dict(sic="6324"))
        sector = sectors.industry(item, {}, {}, {}, TODAY)
        self.assertEqual(sector["key"], "finance")
        self.assertIn("의료비", sector["chain"])
        self.assertIn("손해율", sector["stop"])
