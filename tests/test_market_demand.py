import datetime as dt
import gzip
import tempfile
import unittest
from pathlib import Path

import market_checkup
import market_demand as demand
import market_demand_inputs as inputs
import market_demand_study as study

DAY = "2024-02-20"


def company(cik, sic="3612", **overrides):
    return dict(
        dict(
            cik=cik,
            t=f"X{cik}",
            sic=sic,
            acc=str(cik),
            family="business",
            quarters=8,
            end="2023-12-31",
            filed=DAY,
            fp="FY",
            annual=9,
            capex=1_200_000,
            capexBase=1_000_000,
            sales=50_000_000,
            salesBase=40_000_000,
        ),
        **overrides,
    )


class MarketDemand(unittest.TestCase):
    def test_single_link_per_supplier_no_self_dealing(self):
        suppliers = set()
        for i in range(10000):
            code = f"{i:04d}"
            key = demand.connected(code)
            if key:
                buyers, sellers, *_ = demand.LINKS[key]
                self.assertFalse(code.startswith(buyers))
                self.assertTrue(code.startswith(sellers))
                suppliers.add(key)
        self.assertEqual(suppliers, set(demand.LINKS))

    def test_buyers_without_a_price_count_but_do_not_become_picks(self):
        rows = [company(n, "4911", wait="price") for n in range(1, 6)]
        rows += [company(6, wait="price"), company(7), company(8, annual=10)]
        flow = demand.compare(rows, DAY, examples=True)["grid"]
        self.assertEqual((flow["n"], flow["total"], flow["phase"]), (5, 5, "expanding"))
        self.assertEqual((flow["amount"], flow["overall"], flow["largest"]), (6_000_000, 20, 20))
        self.assertEqual(len(flow["members"]), 5)
        self.assertNotIn("slower", rows[-3]["pulse"])
        self.assertTrue(rows[-2]["pulse"]["slower"])
        self.assertNotIn("slower", rows[-1]["pulse"])
        for r in rows:
            self.assertFalse({"status", "score", "rank", "slot"}.intersection(r))

    def test_median_prevents_one_large_firm_swamping_a_shrinking_sector(self):
        rows = [company(n, "4911", capex=900_000) for n in range(1, 5)]
        rows.append(company(5, "4931", capex=200_000_000, capexBase=90_000_000))
        flow = demand.compare(rows, DAY, examples=True)["grid"]
        self.assertEqual((flow["median"], flow["phase"], flow["growing"]), (-10, "fading", 1))
        self.assertGreater(flow["overall"], 100)
        self.assertGreater(flow["largest"], 95)
        self.assertEqual(flow["members"][0]["cik"], 5)

    def test_thresholds_and_missing_values_are_different(self):
        def result(rates):
            return demand.summarize([(i, None if x is None else dict(growth=x)) for i, x in enumerate(rates)])[
                "phase"
            ]

        self.assertEqual(result([0, 0, 10, 10, 20]), "expanding")
        self.assertEqual(result([0, 0, 9.9, 20, 20]), "mixed")
        self.assertEqual(result([-1, -1, 0, 0, 1]), "mixed")
        self.assertEqual(result([-1, -1, -1, 1, 1]), "fading")
        self.assertEqual(result([20] * 4), "insufficient")
        self.assertEqual(result([20] * 5 + [None] * 10), "expanding")
        self.assertEqual(result([20] * 5 + [None] * 11), "insufficient")
        for item in [company(1, capex=-1), company(1, capexBase=999_999)]:
            self.assertIsNone(demand.pair(item, "capex"))
        self.assertIsNone(demand.pair(company(1, salesBase=39_999_999), "sales"))
        self.assertEqual(demand.pair(company(1, capex=0), "capex")["growth"], -100)

    def test_same_industry_leave_one_out_duplicate_and_unavailable_issuers(self):
        rows = [company(i, sales=44_000_000) for i in range(1, 6)]
        rows += [
            company(6, sales=1_000_000_000),
            company(7),
            company(7),
            company(8, filed="2024-02-21"),
            company(9, discrepancy=True),
            company(10, end="2023-06-30"),
            company(11, attention=["4.02"]),
            company(12, reason="notice"),
            company(13, sic="6199"),
            company(14, attention=["1.03"]),
        ]
        demand.compare(rows, DAY)
        self.assertEqual(rows[5]["pulse"]["peers"], dict(n=5, total=5, phase="expanding", median=10, growing=5))
        self.assertFalse(any("pulse" in row for row in rows[6:]))
        self.assertTrue(all(row["pulse"]["peers"]["total"] == 5 for row in rows[:6]))

    def test_financial_turns_and_negative_base_are_not_ordinary_sales_growth(self):
        data = [
            company(i, "6020", family="finance", prevNet=100, net=-1, equity=25_000_000) for i in range(1, 7)
        ]
        data.append(dict(data[-1], cik=7, prevNet=-10))
        demand.compare(data, DAY)
        self.assertEqual(data[0]["pulse"]["peers"]["phase"], "fading")
        self.assertEqual(data[0]["pulse"]["peers"]["n"], 5)
        self.assertNotIn("driver", data[0]["pulse"])
        self.assertIsNone(demand.pair(dict(data[0], equity=24_999_999), "net"))

    def test_accounting_gaps_not_annualized(self):
        qs = [
            dict(end=(dt.date(2021, 1, 1) + dt.timedelta(days=91 * i)).isoformat(), revenue=20, capex=2)
            for i in range(8)
        ]
        self.assertEqual(demand.accounts(qs), dict(salesBase=80, capexBase=8))
        qs[2].pop("capex")
        self.assertEqual(demand.accounts(qs), dict(salesBase=80))
        qs[1]["end"] = qs[0]["end"]
        self.assertFalse(demand.accounts(qs))
        self.assertFalse(demand.accounts(qs[2:]))

    def test_as_of_prior_year_filing_in_same_report_type(self):
        stock = company(1)
        past = company(1, acc="old", end="2022-12-31", filed="2023-02-20")
        self.assertEqual(
            inputs.earlier(stock, [past, stock], DAY), dict(capexBase=past["capex"], salesBase=past["sales"])
        )
        for bad in [
            dict(past, filed="2024-02-21"),
            dict(past, end="2022-09-30"),
            dict(past, cik=2),
            dict(past, fp="Q3"),
        ]:
            self.assertFalse(inputs.earlier(stock, [bad], DAY))
        self.assertFalse(inputs.earlier(stock, [past, past], DAY))
        self.assertFalse(inputs.earlier(stock, [past], "2024-02-18"))
        bundle = [dict(day=DAY, obs=[stock])]
        with self.assertRaises(ValueError):
            list(inputs.evidence(bundle, [past, dict(stock, filed="2024-02-21")]))
        with self.assertRaises(ValueError):
            list(inputs.evidence(bundle + bundle, [past, stock]))

    def test_filing_must_be_published_by_each_horizon(self):
        stock = company(1)
        follow = company(1, acc="next", end="2024-12-31", filed="2025-02-19")
        history = market_checkup.index([follow], {1})
        self.assertFalse(market_checkup.pair(stock, history, "2025-02-18", years=1))
        self.assertTrue(market_checkup.pair(stock, history, "2025-02-19", years=1))
        self.assertFalse(market_checkup.pair(stock, history, "2026-02-19", years=3))

    def test_compound_growth_and_profit_must_both_be_met(self):
        base = company(1, sales=1000)
        end = dict(base, sales=1331, op=1)
        self.assertTrue(study.milestone(base, end, 3))
        self.assertFalse(study.milestone(base, dict(end, sales=1330), 3))
        self.assertFalse(study.milestone(base, dict(end, op=0), 3))
        self.assertTrue(study.milestone(base, dict(end, sales=1100), 1))
        for other in [None, dict(end, op=None), dict(end, cik=2), dict(end, family="finance")]:
            self.assertIsNone(study.milestone(base, other, 3))
        bank = dict(base, family="finance", net=100)
        self.assertTrue(study.milestone(bank, dict(bank, net=110), 1))
        self.assertFalse(study.milestone(bank, dict(bank, net=-1), 1))
        self.assertIsNone(study.milestone(dict(bank, net=-1), bank, 1))

    def test_dated_input_fingerprint_is_mandatory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "signals.gz"
            path.write_bytes(gzip.compress(b"{}\n"))
            with self.assertRaisesRegex(ValueError, "unknown observation"):
                study.sealed(path)
