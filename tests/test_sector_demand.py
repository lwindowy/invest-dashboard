import copy
from datetime import date
from unittest import TestCase

import contract_demand as contracts
import filing_library
import research_signals
import sector_demand as sectors

TODAY = date(2026, 12, 21)


def doc(i, end, filed, sales, rpo, base):
    return dict(acc=f"0000000001-26-{i:06d}", end=end, filed=filed, quarter=[0, sales], prior=[0, base], rpo=rpo)


class ContractTests(TestCase):
    def setUp(self):
        self.rows = [
            doc(1, "2025-06-30", "2025-07-30", 100, 120, 90),
            doc(2, "2025-09-30", "2025-10-31", 100, 100, 80),
            doc(3, "2026-06-30", "2026-07-31", 110, 240, 100),
            doc(4, "2026-09-30", "2026-11-01", 120, 105, 100),
        ]

    def test_next_quarter_and_missing_denominators(self):
        records = contracts.compare(self.rows, TODAY)
        self.assertEqual((records[0]["rate"], records[0]["growth"], records[0]["change"]), (100, 10, 10))
        a, b = contracts.study([dict(cik=1, obligations=records)])
        self.assertEqual((a["n"], a["faster"], b["total"], b["n"]), (1, 1, 1, 0))
        self.assertIsNone(b["median"])

    def test_no_future_or_late_filing(self):
        records = contracts.compare(self.rows, date(2026, 10, 31))
        self.assertEqual(len(records), 1)
        self.assertNotIn("change", records[0])
        self.rows[2]["filed"] = "2026-10-01"
        self.assertNotIn("change", contracts.compare(self.rows, TODAY)[0])

    def test_rebase_duplicate_and_tag_guard(self):
        for updates in (dict(prior=[0, 99]), dict(quarter=[1, 120]), dict(quarter=None)):
            rows = self.rows[:-1]+[dict(self.rows[-1], **updates)]
            self.assertNotIn("change", contracts.compare(rows, TODAY)[0])
        result = contracts.compare(self.rows+[self.rows[-1]], TODAY)
        self.assertEqual(len(result), 1)
        self.assertNotIn("change", result[0])
        self.assertFalse(contracts.compare(self.rows[:3]+self.rows[:1], TODAY))

    def test_filing_identity(self):
        row = dict(t="PLTR", cik=1321655, end="2026-06-30", acc="0001321655-26-000041", sales=1935464000)
        record = contracts.build(row, {}, None, None, TODAY)[-1]
        self.assertEqual(record["rate"], 104.17)
        self.assertEqual(record["growth"], 92.83)
        for extra in (dict(cik=11), dict(acc=self.rows[0]["acc"]), dict(scopeConflict=True), dict(sales=9)):
            self.assertFalse(contracts.build(dict(row, **extra), {}, None, None, TODAY))

    def test_peer_choice_is_independent_of_outcomes_and_each_control_is_used_once(self):
        def row(i, gap, growth, outcome, sic="7372", **extra):
            v = dict(end="2026-06-30", filed="2026-08-01", acc=f"doc{i}", nextEnd="2026-09-30",
                     gap=gap, growth=growth, change=outcome)
            return dict(cik=i, sic=sic, obligations=[dict(v, **extra)])
        a = row(1, 3, 11, 10)
        b = row(2, -1, 12, 3)
        result = contracts.paired_study([a, b, row(4, 2, 8, 6)])
        self.assertEqual(result, dict(n=1, ahead=1, ties=0, median=7, pairs=[["doc1","doc2",7]]))
        unknown = contracts.paired_study([a, row(3, 0, 11, None), b])
        self.assertEqual(unknown["pairs"], [["doc1", "doc3"]])
        self.assertIsNone(unknown["median"])
        for peer in [row(1, 0, 11, 7), row(3, 0, 16.01, 10), row(3, 0, 12, 9, sic="7371"),
                     row(3, -1, 11, 10, filed="2026-09-02")]:
            self.assertFalse(contracts.paired_study([a, peer])["pairs"])
        # Both reports need to be available before either follow-up quarter ends.
        self.assertEqual(contracts.paired_study([a,row(3, 0, 12, 5, nextEnd="2026-08-01")])["n"], 0)

    def test_live_contract_tag_does_not_count_as_customer_advances(self):
        r = self.rows[-1]
        row = dict(t="UNIT", cik=1, end=r["end"], acc=r["acc"], sales=120, growth=20)
        gaap = {contracts.TAG: {"units": {"USD": [
            dict(end=d["end"], filed=d["filed"], val=d["rpo"], accn=d["acc"], form="10-Q") for d in self.rows]}}}
        self.assertIsNone(research_signals.read_live(gaap, row, TODAY))
        data = research_signals.read_live(gaap, row, TODAY, (contracts.TAG,))
        result = contracts.build(row, {}, data, None, TODAY)
        self.assertEqual(result[0]["gap"], -15)
        self.assertFalse(contracts.build(dict(row, cik=99), {}, data, None, TODAY))

    def test_xbrl_consolidated_only(self):
        raw = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance"
          xmlns:dei="http://xbrl.sec.gov/dei/2026" xmlns:us="http://fasb.org/us-gaap/2026"
          xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
          <unit id="usd"><measure>iso4217:USD</measure></unit>
          <context id="c"><entity><identifier>00001</identifier></entity><period><instant>2026-09-30</instant></period></context>
          <context id="seg"><entity><identifier>00001</identifier><segment/></entity><period><instant>2026-09-30</instant></period></context>
          <dei:DocumentPeriodEndDate contextRef="c">2026-09-30</dei:DocumentPeriodEndDate>
          <dei:DocumentType contextRef="c">10-Q</dei:DocumentType>
          <us:RevenueRemainingPerformanceObligation contextRef="c" unitRef="usd">930</us:RevenueRemainingPerformanceObligation>
          <us:RevenueRemainingPerformanceObligation contextRef="seg" unitRef="usd">120</us:RevenueRemainingPerformanceObligation></xbrl>"""
        f = dict(form="10-Q", report="2026-09-30", filed="2026-10-19", acc=self.rows[0]["acc"])
        self.assertEqual(filing_library.instance(raw, 1, f)["rpo"], 930)
        self.assertFalse(filing_library.instance(raw, 2, f))
        self.assertNotIn("rpo", filing_library.instance(raw.replace(b":USD", b":EUR"), 1, f))
        self.assertFalse(filing_library.instance(raw, 1, dict(f, form="10-K")))


class TopicTests(TestCase):
    def test_catalog_and_source_guards(self):
        import daily_review
        catalog = daily_review.sector_catalog()
        self.assertEqual(set(sectors.SOURCES), {s["name"] for s in catalog})
        for s in catalog:
            group = sectors.SOURCES[s["name"]]
            self.assertTrue(group["stop"] and group["test"] and group["items"])
            for v in group["items"]:
                self.assertIn(v["t"], s["pool"])
                self.assertTrue(v["anchors"] and v["metrics"])
                self.assertTrue(sectors.item(v, None, {}, TODAY))
                self.assertFalse(sectors.item(v, dict(cik=0), {}, TODAY))
                self.assertFalse(sectors.item(v, None, {}, date(2026, 1, 1)))
                self.assertFalse(sectors.item(v, None, {}, date(2027, 9, 1)))
                self.assertFalse(sectors.item(dict(v, url="https://example.com/bad"), None, {}, TODAY))

    def test_different_exhibit_same_accession_is_suppressed(self):
        source = next(iter(sectors.SOURCES.values()))["items"][0]
        release = dict(date=source["issued"], acc=source["acc"], url=source["url"], text="other segment")
        company = dict(cik=source["cik"], release=release)
        self.assertIsNone(sectors.item(source, None, company, TODAY))
        release["text"] = "\n".join(source["anchors"])
        self.assertTrue(sectors.item(source, None, company, TODAY))

    def test_theme_breadth_no_zero_and_missing_buyers(self):
        row = dict(base=20e6, growth=15, end="2026-10-01", demand={"gap": 5})
        data = [row]*4+[dict(row, scopeConflict=True), dict(row, base=5)]
        self.assertNotIn("gap", sectors.breadth(data))
        self.assertEqual(sectors.breadth(data+[row])["ahead"], 5)
        capex = dict(fetched=str(TODAY), source="Yahoo Finance", companies=[
            dict(ticker=t, quarters={"26.09": 200, "25.09": 100})
            for t in sectors.research_profiles.BUYERS])
        snapshot = copy.deepcopy(capex)
        self.assertEqual(sectors.build(dict(capex=capex), {}, {}, TODAY)["cloud"]["growth"], 100)
        self.assertEqual(snapshot, capex)
        capex["companies"].pop()
        self.assertIsNone(sectors.build(dict(capex=capex), {}, {}, TODAY)["cloud"])
