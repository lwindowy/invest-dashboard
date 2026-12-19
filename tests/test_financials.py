import datetime as dt
import unittest
from unittest.mock import patch

import ai_export
import financials as fin
import quality
import valuation_hist


def facts(items):
    end = "2026-11-30"

    def item(key, value):
        row = {"form": "10-Q", "end": end, "filed": "2026-12-14", "val": value}
        if key == "Revenues":
            row["start"] = "2026-09-01"
        return {"units": {"USD": [row]}}

    return {"facts": {"us-gaap": {k: item(k, v) for k, v in {"Revenues": 22089, **items}.items()}}}


def statement(**items):
    with patch("financials.sec.get") as get:
        get.return_value.json.return_value = facts(items)
        return fin.statements(1341439)["quarterly"][-1]


class FinancialTest(unittest.TestCase):
    def test_oracle_balance_and_ev_with_individual_note(self):
        # USD millions from 8-K 0001193125-26-495937. Individual note is a test input.
        row = statement(CashAndCashEquivalentsAtCarryingValue=33884, ShortTermInvestments=854,
                        LongTermDebtCurrent=9924, LongTermDebtNoncurrent=124927,
                        DebtInstrumentCarryingAmount=10000)
        self.assertEqual(row["debt"], 134851)
        self.assertIsNone(row["debt_total"])
        self.assertEqual(row["net_cash"], -100113)
        vc = ai_export.valuation({"market_cap": 374033.711104}, {"quarterly": [row], "ttm": {"revenue": 77700}})
        self.assertAlmostEqual(vc["ev"], 474146.711104)
        self.assertEqual(vc["ev_sales"], 6.1)

    def test_total_cannot_double_count_current_maturities(self):
        parts = dict(LongTermDebt=20, LongTermDebtNoncurrent=16, LongTermDebtCurrent=4,
                     ShortTermBorrowings=3, DebtInstrumentCarryingAmount=5)
        self.assertEqual(statement(**parts)["debt"], 23)
        row = statement(**parts, DebtCurrent=7, DebtLongtermAndShorttermCombinedAmount=23)
        self.assertEqual((row["debt_current"], row["debt_total"], row["debt"]), (7, 23, 23))
        self.assertIsNone(statement(**parts, Liabilities=18)["debt"])

    def test_debt_missing_is_not_zero(self):
        for inputs in ({"LongTermDebtNoncurrent": 13}, {"ShortTermBorrowings": 2},
                       {"DebtInstrumentCarryingAmount": 3}, {"ConvertibleNotesPayableNoncurrent": 3},
                       {"DebtCurrent": 2, "DebtLongtermAndShorttermCombinedAmount": 1}):
            row = statement(**inputs, CashAndCashEquivalentsAtCarryingValue=80)
            self.assertIsNone(row["debt"])
            self.assertIsNone(row["net_cash"])
            self.assertIsNone(row["roic_pct"])
            self.assertIsNone(ai_export.valuation({"market_cap": 100}, {"annual":[row]})["ev"])
        self.assertEqual(statement(LongTermDebt=0, CashAndCashEquivalentsAtCarryingValue=0)["net_cash"], 0)

    def test_unavailable_sec_migrates_legacy_cache_without_mutating_it(self):
        day = dt.date(2026, 12, 19)
        row = dict(cash=33884, short_investments=854, debt_total=10000, debt_long=124927,
                   debt_current=9924, debt=10000, net_cash=24738, roic_pct=48.1)
        prev = {"v": 3, "fetched": day.isoformat(), "companies": {"ORCL": {"quarterly": [row],
                "annual": [{**row, "debt_current": None}], "price_weekly":[["2026-12-14", 100]]}}}
        config = {"watchlist": {"us":[{"ticker":"ORCL"}]}}
        with patch("financials.sec.get", side_effect=TimeoutError):
            data = fin.build(config, prev, day, lambda *args: None)
        current = data["companies"]["ORCL"]
        self.assertTrue(current["stale"])
        self.assertEqual(current["quarterly"][0]["net_cash"], -100113)
        self.assertIsNone(current["quarterly"][0]["roic_pct"])
        self.assertIsNone(current["annual"][0]["net_cash"])
        self.assertEqual(current["price_weekly"], prev["companies"]["ORCL"]["price_weekly"])
        self.assertEqual(row["net_cash"], 24738)
        self.assertEqual(data["v"], fin.VERSION)

    def test_four_quarters_require_no_gaps_or_overlaps(self):
        q = [{"start": s, "end": e} for s,e in [("2024-01-01","2024-03-31"),("2024-04-01","2024-06-30"),
             ("2024-07-01","2024-09-30"),("2024-10-01","2024-12-31")]]
        self.assertTrue(fin.four_quarters(q))
        self.assertEqual(len(valuation_hist.ttm_rows(q)), 1)
        for day in ("2024-06-30","2024-07-03"):
            q[2]["start"] = day
            self.assertFalse(fin.four_quarters(q))
            self.assertEqual(fin.ltm_rows(q), [])
            self.assertEqual(valuation_hist.ttm_rows(q), [])

    def test_weekly_fallback_checks_issuer_and_stock_splits(self):
        config = {"watchlist": {"us": [{"ticker": "ORCL", "name": "Oracle"}]}}
        prev = {"v": fin.VERSION, "companies": {"ORCL": {"cik": 1341439, "splits": [],
                "price_weekly": [["2026-12-14", 100]], "release": {"acc": "old"}}}}
        def build():
            return fin.build(config, prev, dt.date(2026,12,19), lambda *args: None)["companies"]
        with patch("financials.sec.get") as get, patch("financials.weekly_prices", return_value={}), \
                patch("financials.statements", side_effect=lambda *args: {} ) as statements, \
                patch("financials.earnings_release", side_effect=TimeoutError), patch("financials.yf.Ticker") as stock:
            get.return_value.json.return_value = {"0": {"ticker": "ORCL", "cik_str": 1341439}}
            stock.return_value.splits = {}
            company = build()["ORCL"]
            self.assertTrue(company["weekly_stale"])
            self.assertEqual(company["price_weekly"], prev["companies"]["ORCL"]["price_weekly"])
            prev["companies"]["ORCL"]["splits"] = [{"date": "2025-12-01", "ratio": 2}]
            self.assertIsNone(build()["ORCL"]["price_weekly"])
            prev["companies"]["ORCL"].update(cik=999, splits=[])
            company = build()["ORCL"]
            self.assertIsNone(company["price_weekly"])
            self.assertIsNone(company["release"])
            statements.side_effect = TimeoutError
            self.assertNotIn("ORCL", build())

    def test_share_comparison_uses_split_adjusted_basis(self):
        data = facts({})
        shares = [{"form": "10-Q", "start":"2026-09-01", "end":"2026-11-30", "filed":"2026-12-10", "val": 34}]
        data["facts"]["us-gaap"]["WeightedAverageNumberOfSharesOutstandingBasic"] = {"units":{"shares":shares}}
        with patch("financials.sec.get") as get:
            get.return_value.json.return_value = data
            self.assertEqual(fin.statements(1, splits=[("2026-12-11", 3)])["shares_basic_q"][0]["shares"], 102)
            self.assertEqual(fin.statements(1, splits=[("2026-12-01", 3)])["shares_basic_q"][0]["shares"], 34)

    def test_newer_incomplete_period_and_stale_price_block_current_metric(self):
        q = [{"start": s, "end": e, "net_income": 1, "shares_out": 10}
             for s,e in [("2024-01-01","2024-03-31"), ("2024-04-01","2024-06-30"), ("2024-07-01","2024-09-30"),
                         ("2024-10-01","2024-12-31"), ("2025-01-03","2025-03-31")]]
        fin_data = {"quarterly": q, "currency":"USD"}
        prices = [["2025-05-12", 4], ["2025-05-19", 5]]
        pe = lambda day: valuation_hist.build(fin_data, prices, day)["metrics"][0]
        self.assertEqual(pe(dt.date(2025,5,12))["current"], 10)
        self.assertIsNone(pe(dt.date(2025,5,19))["current"])
        q.pop()
        self.assertEqual(pe(dt.date(2025,5,19))["current"], 12.5)
        self.assertIsNone(pe(dt.date(2025,6,3))["current"])

    def test_no_credit_for_missing_debt_or_lost_base_year(self):
        year = dict(net_income=20, revenue=100, ocf=22, total_assets=100, gross_profit=40,
                    debt_long=10, current_assets=30, current_liabilities=20, shares_diluted=100, end="2025-12-31")
        prev = {**year, "end":"2024-12-31", "total_assets":200}
        earlier = {**year, "end":"2023-12-31"}
        score = quality.piotroski(year,prev,earlier)
        self.assertIsNotNone(score["value"])
        self.assertEqual(score["inputs"]["ROA 개선"], "미통과")
        self.assertEqual(score["inputs"]["자산회전율 개선"], "미통과")
        partial = quality.piotroski({**year,"debt_long":None},prev,earlier)
        self.assertIsNone(partial["value"])
        self.assertEqual(partial["inputs"]["장기부채 비율 감소"], "미확인")
        self.assertIsNone(quality.piotroski(year,prev)["value"])
        self.assertIsNone(quality.build({"annual":[earlier,year]}, {}, 1)["scores"][0]["value"])

    def test_zero_denominators_and_no_income_are_handled_explicitly(self):
        row = dict(current_assets=12, current_liabilities=0, retained_earnings=10, op_income=1,
                   total_assets=100, total_liabilities=0, revenue=2, equity=100, end="2026-10-31")
        self.assertIsNone(quality.altman(row,100,{})["value"])
        self.assertIsNone(quality.sloan({**row,"net_income":1,"ocf":2},None)["value"])
        self.assertEqual(quality.graham(0,row,10,2)["zone"], "해당 없음")

    def test_latest_missing_ratio_cannot_borrow_a_previous_percentile(self):
        available = [dict(end="2024-03-31", shares=10, net_income=3, net_cash=5, ebitda=10, revenue=20, fcf=1),
                     dict(end="2024-06-30", shares=10, net_income=-5, net_cash=None, ebitda=2, revenue=20, fcf=-1)]
        prices = [["2024-05-20", 10], ["2024-06-10", 20], ["2024-08-19", 30], ["2024-08-26",50]]
        with patch("valuation_hist.ttm_rows", return_value=available), patch("valuation_hist.MIN_POINTS", 2):
            history = valuation_hist.build({"currency":"USD"}, prices, dt.date(2024,8,19))
            metrics = {m["key"]:m for m in history["metrics"]}
            for name in ("pe", "ev_ebitda"):
                self.assertEqual(metrics[name]["points"], 2)
                self.assertIsNone(metrics[name]["current"])
                self.assertIsNone(metrics[name]["percentile"])
                self.assertTrue(metrics[name]["why_missing"])
            self.assertEqual(metrics["ps"]["current"], 15)
            self.assertEqual(metrics["fcf_yield"]["asof"], "2024-08-19")
            self.assertLess(metrics["fcf_yield"]["current"], 0)
            self.assertIsNone(valuation_hist.build({"currency":"EUR"}, prices, dt.date(2024,8,19)))

    def test_median_even_count_and_currency_conflict(self):
        available=[dict(end="2024-03-31",shares=10,net_income=10,net_cash=5,ebitda=10,revenue=20,fcf=1)]
        with patch("valuation_hist.ttm_rows", return_value=available), patch("valuation_hist.MIN_POINTS",2):
            prices = [["2024-05-20",10],["2024-06-10",20]]
            history = valuation_hist.build({"currency":"USD"},prices,dt.date(2024,6,10))
            self.assertEqual(history["metrics"][0]["median"],15)
        self.assertIsNone(ai_export.valuation({"currency":"USD","market_cap":100},
                                              {"currency":"KRW","annual":available}))
