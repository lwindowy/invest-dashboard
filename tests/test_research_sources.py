"""Cross-checks for reproducible, optional snapshot builders. No network or SQL engine required."""
import datetime as dt
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import research_archive as archive
import research_filings as filings
import research_pay as pay
import research_prices as prices

BASE = Path(__file__).resolve().parents[1] / "config"
ACC = "0000000001-26-000001"
END = "2026-09-30"
FILED = "2026-11-04"
ROW = dict(t="T", name="Test Corp.", exchange="Nasdaq", cik=1, acc=ACC, end=END,
           tag="Revenues", sales=140, base=100, op=20, old=5)


def quarterly():
    return dict(acc=ACC, form="10-Q", filed=FILED, end=END, values={
        ("Q3", False, "total"): {140}, ("Q3", True, "total"): {100},
        ("Q3", False, "op_income"): {20}, ("Q3", True, "op_income"): {5},
        ("Q3", False, "shares"): {50}, ("Q", False, "total_assets"): {500},
        ("YTD", False, "total"): {360}, ("YTD", True, "total"): {300},
        ("YTD", False, "ocf"): {45}, ("YTD", True, "ocf"): {25},
        ("YTD", False, "capex"): {15}, ("YTD", True, "capex"): {10}})


def year():
    return dict(acc="0000000001-26-000002", form="10-K", filed="2026-02-20", end="2025-12-31",
                values={("FY", False, "total"): {420}, ("FY", False, "ocf"): {32}, ("FY", False, "capex"): {14}})


def package(q, fy):
    return archive.package(ROW, {ACC: q, fy["acc"]: fy})


class StatementInputs(unittest.TestCase):
    def test_only_same_statement_pairs_and_contiguous_cash_flow(self):
        q, fy = quarterly(), year()
        self.assertEqual(package(q, fy)["ttm"], dict(revenue=480, ocf=52, capex=19))
        self.assertNotIn("years", package(q, fy))
        self.assertNotIn("ttm", package(q, dict(fy, filed="2026-12-01")))
        self.assertNotIn("ttm", package(q, dict(fy, end="2024-12-31")))
        q["values"]["YTD", True, "capex"] = {10, 14}
        self.assertNotIn("capex", package(q, fy)["ttm"])
        q["values"]["Q3", True, "op_income"] = {0}
        self.assertIsNone(package(q, fy))

    def test_mixed_or_duplicate_revenue_definitions_are_rejected(self):
        for amounts in ({139}, {140, 115}):
            q = quarterly()
            q["values"]["Q3", False, "revenue"] = amounts
            self.assertIsNone(package(q, year()))
        self.assertIsNone(package(dict(quarterly(), end="2026-09-29"), year()))

    def test_quarter_four_is_annual_minus_nine_months_for_both_comparatives(self):
        fy = dict(year(), filed="2027-02-04", end="2026-12-31")
        fy["values"].update({("FY", True, "total"): {350}, ("FY", False, "op_income"): {67}})
        q = quarterly()
        q["values"]["YTD", False, "op_income"] = {57}
        final = dict(ROW, end=fy["end"], acc=fy["acc"], sales=60, op=10, base=50)
        entries = {ACC: q, fy["acc"]: fy}
        latest = archive.trends(final, entries)[-1]
        self.assertEqual(latest["nineMonths"], ACC)
        self.assertNotIn("shares", latest)
        q["values"].pop(("YTD", True, "total"))
        self.assertEqual(archive.trends(final, entries), [])

    def test_two_quotes_ticker_cik_exchange_and_share_count(self):
        ref = package(quarterly(), year())
        price = {"T": "T", "t": dt.datetime(2026, 12, 18, 20, tzinfo=dt.timezone.utc).timestamp()*1000, "c": 8}
        quote = {"Ticker": "T", "Company Name": "Test Inc.", "Market Cap": "400", "Close": "8.001", "Exchange": "NMS"}
        self.assertEqual(prices.entry(ROW, ref, price, quote)["price"], 8)
        for changes in [{"Exchange": "NYQ"}, {"Ticker": "TX"}, {"Company Name": "Other"}, {"Close": "8.02"},
                        {"Market Cap": "nan"}, {"Market Cap": "800"}, {"Company Name": None}]:
            self.assertIsNone(prices.entry(ROW, ref, price, {**quote, **changes}))
        for close in (dict(price, t=0), dict(price, c=False), dict(price, c=float("inf"))):
            self.assertIsNone(prices.entry(ROW, ref, close, quote))
        self.assertIsNone(prices.entry(ROW, dict(ref, cik=2), price, quote))
        self.assertEqual(prices.unique([price, price], "T"), {})


class FilingInputs(unittest.TestCase):
    def test_receipt_anchors_numbers_but_events_also_require_matching_ticker(self):
        url = "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/report.htm"
        receipt = dict(cik=1, url=url, form="10-Q", date=FILED, period=END, tickers=["T"])
        event = dict(receipt, url=url.replace("000001/", "000002/"), form="8-K/A", items=["4.01", "4.01", "8.01"])
        f = dict(days=90, generated_utc="2026-12-18T00:00:00Z", rows=[receipt, event, event])
        ref = dict(ROW, filed=FILED)
        filings.verify_receipts(f, [ref])
        self.assertEqual(filings.index(f, {"rows": [ROW]})[1][0]["events"],
                         [[FILED, "0000000001-26-000002", "8-K/A", ["4.01"]]])
        self.assertEqual(filings.index(f, {"rows": [dict(ROW, t="OLD")]})[1], [])
        self.assertIsNone(filings.accession(dict(receipt, cik=2)))
        with self.assertRaises(ValueError):
            filings.verify_receipts(f, [dict(ref, filed="2026-11-03")])
        with self.assertRaises(ValueError):
            filings.verify_receipts(dict(f, rows=[receipt, receipt]), [ref])

    def test_proxy_receipts_stop_at_snapshot_and_preserve_amendments(self):
        data = [dict(cik=i) for i in range(1, 5)]
        with patch.object(pay, "proxies", side_effect=[
                {1: ("2025-12-01", ACC, "DEF 14A"), 2: ("2025-08-01", ACC, "DEF 14A")},
                {1: ("2026-06-01", ACC, "DEF 14A/A"), 3: ("2026-12-21", ACC, "DEF 14A")}]):
            filings.proxy_links(data, ["a", "b"], "2026-12-20")
        self.assertEqual(data[0]["proxy"], dict(acc=ACC, date="2026-06-01", form="DEF 14A/A"))
        self.assertTrue(all("proxy" not in x for x in data[1:]))

    def test_compensation_rejects_multi_ceo_and_mismatched_proxy(self):
        annual = dict(cik="1", ticker="T", end="2025-12-31", ceo_sct_total="10", ceo_cap="-4",
                      n_peos="1.0", multi_peo_year="False", sct_zero_inferred="False", csm_name="Revenue")
        officer = dict(name="Test", year=2025, total=10, _total_source="verified", salary=4, stock_awards=6)
        table = dict(cik=1, ticker="T", fiscal_year=2025, total_compensation=10, filing_date="2026-04-01",
                     filing_url="https://www.sec.gov/Archives/edgar/data/1/000000000126000001/file.htm",
                     executives=[officer])
        receipt = (table["filing_date"], ACC, "DEF 14A")
        item = pay.record(annual, table, receipt)
        self.assertEqual((item["total"], item["adjusted"], item["equity"]), (10, -4, 6))
        self.assertIsNone(pay.record(dict(annual, n_peos="2.0"), table, receipt))
        self.assertIsNone(pay.record(dict(annual, ceo_sct_total="11"), table, receipt))
        self.assertIsNone(pay.record(annual, dict(table, executives=[officer, officer]), receipt))
        self.assertIsNone(pay.record(annual, table, (receipt[0], ACC, "DEF 14A/A")))
        self.assertIsNone(pay.record(annual, dict(table, filing_url="https://www.sec.gov/"), receipt))

    def test_frozen_tables_do_not_duplicate_issuers_or_link_to_a_different_accession(self):
        def read(stem):
            return json.loads((BASE / f"industry_{stem}.json").read_text(encoding="utf-8"))
        records = read("reference")
        facts = prices.unique(records, "cik")
        self.assertEqual(len(facts), len(records))
        for group in (read("prices"), read("filings")["rows"]):
            self.assertEqual(len(prices.unique(group, "cik")), len(group))
            for r in group:
                if "asof" in r:
                    self.assertIn(r["cik"], facts)
                    self.assertLessEqual(facts[r["cik"]]["filed"], r["asof"])
                if r["cik"] in facts:
                    self.assertEqual(facts[r["cik"]]["acc"], r["acc"])
                    if "filed" in r:
                        self.assertEqual(facts[r["cik"]]["filed"], r["filed"])


class RevenueDrivers(unittest.TestCase):
    def setUp(self):
        import research_drivers
        self.parse = research_drivers.reconcile
        self.product = "srt:ProductOrServiceAxis"
        self.rows = []
        for stamp, sales, one, two in ((END, 140, 80, 60), ("2025-09-30", 100, 80, 20)):
            self.rows += [
                ("Revenues", "Q3", stamp, None, None, None, sales),
                ("Revenues", "Q3", stamp, self.product, "member1", "Product A", one),
                ("Revenues", "Q3", stamp, self.product, "member2", "Product B", two),
            ]

    def test_identical_duplicates_ok_but_conflicts_missing_labels_or_subtotals_are_not(self):
        actual = self.parse(self.rows * 2, ROW)
        self.assertEqual(actual["lines"], [["Product A", 80, 80], ["Product B", 60, 20]])
        self.assertFalse(self.parse(self.rows[:-1], ROW))
        self.assertFalse(self.parse(self.rows, dict(ROW, sales=150)))
        self.assertFalse(self.parse(self.rows, dict(ROW, scopeConflict=True)))
        self.assertFalse(self.parse(self.rows + [(*self.rows[2][:-1], 58)], ROW))
        self.assertFalse(self.parse(self.rows + [(*self.rows[2][:4], "total", "Total", 140)], ROW))
        wrong = [(*r[:3], "srt:StatementGeographicalAxis", *r[4:]) if r[3] else r for r in self.rows]
        self.assertFalse(self.parse(wrong, ROW))

    def test_named_product_tree_validates_both_subtotals_without_counting_them_again(self):
        import research_drivers as d
        values = dict(SalesOfCortrophinGel=40, SalesOfILUVIENAndYUTIQ=20, SalesOfEstablishedBrands=10,
                      SalesOfEstablishedBrandRoyaltiesAndOtherRevenues=5, SalesOfGenericPharmaceuticalProducts=20,
                      SalesOfGenericOtherRevenues=5, TotalSalesOfRareDiseasePharmaceuticalProducts=60,
                      TotalSalesOfRareDiseaseAndBrands=75, TotalSalesOfGenericsAndOther=25, UnapprovedProducts=10)
        fields = {("anip_"+k+"Member", k): {True:{n}, False:{2*n}} for k,n in values.items()}
        parts = d.reviewed_products(fields, d.ANIP)
        self.assertEqual(len(parts), 6)
        self.assertTrue(d.valid(parts, 200, 100))
        fields["anip_TotalSalesOfGenericsAndOtherMember", "TotalSalesOfGenericsAndOther"][True] = {26}
        self.assertFalse(d.reviewed_products(fields, d.ANIP))

    def test_maci_residual_is_limited_to_one_filing_and_unique_published_totals(self):
        import research_drivers as d
        import company_research as research
        tag = archive.INCOME["revenue"]
        row = dict(ROW, cik=d.VCEL[0], acc=d.VCEL[1], tag=tag)
        data = []
        for stamp, sales, amt, other in ((END, 140, 80, 50), ("2025-09-30", 100, 70, 28)):
            data += [(tag, "Q3", stamp, None, None, None, sales),
                     (tag, "Q3", stamp, self.product, "vcel_MACIImplantsAndKitsMember", "Total MACI", amt),
                     (tag, "Q3", stamp, self.product, "vcel_EpicelMember", "Epicel", other),
                     (tag, "Q3", stamp, self.product, "vcel_ImplantsMember", "Partial", 15),
                     (tag, "Q3", stamp, self.product, "vcel_ImplantsMember", "Partial", 25)]
        self.assertEqual(self.parse(data, row)["lines"][-1], [d.UNALLOCATED, 10, 2])
        self.assertFalse(self.parse(data, dict(row, acc=ACC)))
        self.assertFalse(self.parse(data + [(*data[1][:-1], 81)], row))
        self.assertFalse(self.parse(data[:1] + data[2:], row))
        self.assertFalse(self.parse([(*data[0][:-1], 120)] + data[1:], dict(row, sales=120)))
        residual = dict(name=d.UNALLOCATED, weight=70, before=10, now=20_000_000, prior=1_000_000)
        self.assertFalse(research.product_change(dict(row, base=10_000_000), {"industry":"IT"}, {"lines":[residual]}))

    def test_business_shift_needs_both_amounts_and_material_share_movement(self):
        import company_research as research
        line = dict(name="new", weight=30, before=10, now=10_000_000, prior=9_000_000)
        sample = dict(ROW, base=90_000_000)
        def shift(sector="IT", **kw):
            return research.product_change(sample, {"industry":sector}, dict(filed=FILED, lines=[dict(line, **kw)]))
        self.assertTrue(shift()["archived"])
        self.assertFalse(shift("금융·부동산"))
        self.assertFalse(shift(prior=10_000_000))
        self.assertFalse(shift(before=10.1))
        self.assertFalse(shift(now=9_999_999))
        self.assertFalse(shift(weight=29, before=5))

    def test_bridge_does_not_add_subtotals_or_permit_future_data(self):
        import company_research as research
        for entry in research.DRIVERS.values():
            row = dict(entry, sales=sum(a for _, a, _ in entry["lines"]), base=sum(b for _, _, b in entry["lines"]))
            today = dt.date.fromisoformat(entry["filed"])
            result = research.revenue_drivers(row, today)
            self.assertTrue(result)
            self.assertAlmostEqual(sum(q["points"] for q in result["lines"]),
                                   100*(row["sales"]/row["base"]-1), delta=.01)
            self.assertFalse(research.revenue_drivers(dict(row, acc="wrong"), today))
            self.assertFalse(research.revenue_drivers(row, today - dt.timedelta(days=1)))
            if entry["cik"] == 1878848:
                self.assertEqual((row["sales"], row["base"]), (228_000_000, 240_000_000))
                self.assertEqual(result["flat"], -58.333)
            if entry["cik"] == 914475:
                self.assertEqual(result["flat"], 26.783)
                self.assertIsNone(next(x["growth"] for x in result["lines"] if x["prior"] == 0))


class TradeInputs(unittest.TestCase):
    def setUp(self):
        self.trade = dict(ticker="T", cik=1, form_type="4", accession_no=ACC,
                          aceptado_en="2026-12-12T10:00:00-05:00", filing_date="2026-12-12",
                          transaction_date="2026-12-10", code="S", acquired_disposed="D",
                          shares=10, signed_shares=-10, shares_remaining=100, price=5,
                          owner_names="Test", is_officer=True, is_director=False,
                          security="Class A Common Stock", direct_indirect="D", equity_swap=False)

    def test_rollup_marks_footnote_without_inference_and_excludes_gifts_and_options(self):
        import research_trades
        second = dict(self.trade, shares=5, signed_shares=-5, shares_remaining=95,
                      price=6, footnote_text="The sale may fall under Rule 10b5-1")
        sale, = research_trades.select([self.trade, second, dict(self.trade, code="G"), dict(self.trade, code="M")])
        self.assertEqual((sale["lines"], sale["value"], sale["shares"]), (2,80,15))
        self.assertTrue(sale["mixed"])
        self.assertTrue(sale["mentionsPlan"])
        self.assertNotIn("owner_names", sale)
        purchase, = research_trades.select([dict(self.trade, code="P", acquired_disposed="A", signed_shares=10)])
        self.assertFalse(purchase["mentionsPlan"])
        self.assertEqual(purchase["code"], "P")

    def test_conflicts_and_incomplete_document_excluded(self):
        import research_trades
        for changes in [dict(is_officer=False),dict(price=0),dict(price=float("nan")),dict(direct_indirect="I"),
                        dict(code="G"),dict(signed_shares=10),dict(ownership="direct", equity_swap=True),
                        dict(transaction_date="2026-11-07 [F1]"),dict(transaction_date="2026-12-15"),
                        dict(security="Option"), dict(form_type="4/A"),dict(owner_names="A; B"),
                        dict(filing_date="2026-12-19"),dict(filing_date="2025-12-11")]:
            self.assertFalse(research_trades.select([dict(self.trade, **changes)]), changes)
        self.assertFalse(research_trades.select([self.trade, self.trade]))
        self.assertFalse(research_trades.select([self.trade, dict(self.trade, owner_names="Other")]))

    def test_insider_archive_is_dated_and_separate_from_fresh_reports_or_amendments(self):
        import company_research as research
        sample = next(iter(research.TRADE_ROWS.values()))
        day = dt.date.fromisoformat(research.TRADE_DAY)
        t = sample["t"]
        self.assertTrue(research.governance({},sample,{}, {}, day)["tradeExamples"])
        self.assertFalse(research.transaction_examples(dict(sample,t=t+"X"),day))
        self.assertFalse(research.transaction_examples(dict(sample,acc="wrong"),day))
        self.assertFalse(research.transaction_examples(sample,day+dt.timedelta(days=91)))
        self.assertFalse(research.transaction_examples(sample,day-dt.timedelta(days=1)))
        company = dict(cik=sample["cik"], insider=[])
        data = dict(sec={"fetched":str(day),"companies":{t:company}})
        live = research.governance(data,sample,{}, {}, day)
        self.assertNotIn("tradeExamples", live)
        self.assertIn("insiders", live)
        company["form4_amended"] = True
        amended = research.governance(data,sample,{}, {}, day)
        self.assertNotIn("insiders", amended)
        self.assertNotIn("tradeExamples", amended)
        self.assertTrue(amended["amended"])


class EquityTests(unittest.TestCase):
    def test_actual_issuance_requires_both_reports_and_exact_reconciliation(self):
        import research_equity as eq
        tag = "CommonStockSharesOutstanding"
        lines = [(tag, "Beginning balance", 100), (tag, "Ending balance", 96),
                 ("StockIssuedDuringPeriodSharesNewIssues", "ATM (in shares)", 2),
                 ("StockRepurchasedAndRetiredDuringPeriodShares", "Repurchase (in shares)", -6)]
        prior = (tag, 100)
        self.assertEqual(eq.reconcile(ROW, lines, prior)["moves"], dict(issue=2, buyback=-6))
        for bad in (lines[1:], lines[:-1], lines+[lines[-1]], lines+[("OtherShares", "Plan", 1)],
                    lines+[(eq.OPTIONS, "Grant (in shares)", 3)]):
            self.assertFalse(eq.reconcile(ROW, bad, prior))
        self.assertFalse(eq.reconcile(ROW, lines, (tag, 90)))
        self.assertFalse(eq.valid(100, 110, dict(buyback=10)))
        self.assertFalse(eq.valid(100, 95, dict(issue=-5)))
        self.assertFalse(eq.valid(100, 90, dict(buyback=-9.8)))

    def test_published_movements_have_one_previous_receipt_and_no_backdating(self):
        import company_research as research
        archive_rows = json.loads((BASE / "share_changes.json").read_text())
        self.assertEqual(len(archive_rows), len(research.SHARES))
        for x in archive_rows:
            today = dt.date.fromisoformat(x["filed"])
            result = research.share_changes(x, today)
            self.assertEqual(result["net"], sum(v["shares"] for v in result["moves"]))
            self.assertFalse(research.share_changes(dict(x, acc=ACC), today))
            self.assertFalse(research.share_changes(x, today - dt.timedelta(days=1)))
        iren = research.SHARES[1878848]
        self.assertEqual(iren["endShares"]-iren["start"], 26672335)
        self.assertEqual(iren["moves"], dict(atm=12265474, mna=12632234, restricted=1321196, option=453431))
