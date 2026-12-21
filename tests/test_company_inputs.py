import datetime as dt
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy

import company_research as research
import industry_inputs as inputs
import industry_scan
import sec
from test_industry_scan import filings, DAY, END


class LiveEvidenceTests(TestCase):
    def setUp(self):
        self.data, self.universe, self.mapping, self.screen = filings()
        self.row = self.universe["rows"][0]
        self.acc = self.row["acc"]
        self.doc = "0000000777-26-000400"
        self.docs = dict(
            form=["4", "8-K/A", "DEF 14A"],
            filingDate=["2026-12-16", "2026-12-11", "2026-03-31"],
            accessionNumber=[self.doc, "0000000001-26-000300", "0000000001-26-000040"],
            primaryDocument=["xslF345X06/wk-form4.xml", "new.html", "proxy.htm"], items=["", "4.01, 5.02", ""])
        self.submissions = dict(cik=1, tickers=["TEST0"], filings=dict(recent=self.docs))
        self.XML = b"""<ownershipDocument>
          <documentType>4</documentType><issuer><issuerCik>0000000001</issuerCik></issuer>
          <reportingOwner><reportingOwnerId><rptOwnerName>Example</rptOwnerName></reportingOwnerId>
          <reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
          <nonDerivativeTable><nonDerivativeTransaction>
          <transactionDate><value>2026-12-14</value></transactionDate>
          <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
          <transactionAmounts><transactionShares><value>100</value></transactionShares>
          <transactionPricePerShare><value>10</value></transactionPricePerShare></transactionAmounts>
          </nonDerivativeTransaction></nonDerivativeTable><aff10b5One>1</aff10b5One></ownershipDocument>"""

    def test_new_commitments_survive_archive_deduplication(self):
        self.docs["items"][1] = "2.03, 3.02, 5.02"
        board = inputs.governance_for(self.row, self.submissions, DAY)
        event, = board["events"]
        self.assertEqual(event["items"], ["채무 발생", "미등록 증권 판매", "임원·이사 변동"])
        self.assertEqual(event["form"], "8-K/A")
        orig = dict(acc=self.acc, filed=self.row["end"],
                    events=[(event["date"], event["acc"], event["form"], ["2.03", "3.02", "4.01", "5.02"])])
        with patch.dict(research.EVENTS, {self.row["cik"]: orig}):
            rest, = research.receipts(self.row, DAY, board)
            self.assertEqual(rest["codes"], ["4.01"])

    def test_votes_and_archived_proxy_links_are_for_review_only(self):
        self.docs["items"][1] = "5.07"
        board = inputs.governance_for(self.row, self.submissions, DAY)
        event, = board["events"]
        self.assertEqual(event["codes"], ["5.07"])
        self.assertEqual(event["items"], ["주주총회 결과"])
        proxy = dict(date="2026-04-12", form="DEF 14A", acc="0000000001-26-000014")
        entry = dict(acc=self.acc, filed=self.row["end"], events=[], proxy=proxy)
        with patch.dict(research.EVENTS, {self.row["cik"]: entry}):
            g = research.governance({}, self.row, {}, {}, DAY)
            self.assertEqual(g["proxyReceipt"], proxy)
            self.assertNotIn("pay", g)
            self.assertIsNone(research.archived_proxy(dict(self.row, acc="unrelated"), DAY))
            self.assertIsNone(research.archived_proxy(self.row, DAY + dt.timedelta(days=451)))
            new = dict(proxy, date="2026-04-13", acc="0000000001-26-000016", form="DEF 14A/A")
            pay = dict(total=5, adjusted=6, filed=new["date"], acc=proxy["acc"])
            self.assertNotIn("pay", research.governance({}, self.row, {"proxy": new}, {"pay": pay}, DAY))
            self.assertNotIn("proxyReceipt", research.governance({}, self.row, {"proxy": new}, {}, DAY))

    def test_governance_amendment_flags_and_issuer_check(self):
        result = inputs.governance_for(self.row, self.submissions, DAY)
        self.assertEqual(result["events"][0]["items"], ["감사인 변경", "임원·이사 변동"])
        form = result["forms"][0]
        self.assertEqual(form["primaryDocument"], "wk-form4.xml")
        out = sec.parse_form4(1, form, content=self.XML, verify=True)
        self.assertEqual(out[0]["value"], 1000)
        self.assertTrue(out[0]["planned"])
        with self.assertRaises(ValueError):
            sec.parse_form4(2, form, content=self.XML, verify=True)
        for xml in (self.XML.replace(b">4<", b">4/A<"),
                    self.XML.replace(b"<issuer>", b"<reportingOwnerId/><issuer>")):
            with self.assertRaises(ValueError):
                sec.parse_form4(1, form, content=xml, verify=True)
        self.docs["form"][0] = "4/A"
        amended = inputs.governance_for(self.row, self.submissions, DAY)
        self.assertTrue(amended["amended"])
        self.assertNotIn("insiders",research.governance({}, self.row, amended, {}, DAY))
        self.docs["form"][0] = "4"
        self.docs["primaryDocument"][0] = "wrongfile.xml?refer=other"
        self.assertFalse(inputs.governance_for(self.row, self.submissions, DAY)["forms"])

    @patch.object(inputs.sec, "stopped", return_value=None)
    def test_non_watch_receipts_are_bounded_and_cannot_be_reused_for_another_cik(self, _):
        requested = []

        def read(url):
            requested.append(url)
            if "companyfacts" in url:
                return {"cik": 1, "facts":{"us-gaap":{}}}
            if url.endswith(".json"):
                return self.submissions
            return self.XML

        class CacheOnly:
            stopped, cache = True, {}

        args = self.screen, DAY, industry_scan.context(self.universe, self.mapping, DAY), CacheOnly(), read
        out = dict(generated_at=str(DAY))
        previous = inputs.expand(out, {}, *args)
        self.assertLessEqual(len(requested), inputs.SEC_RUN)
        self.assertEqual(previous["secRequests"], 3)
        self.assertEqual(previous["transactions"]["TEST0"]["reports"][self.doc][0]["value"], 1000)
        self.assertTrue(requested[-1].endswith("/wk-form4.xml"))
        scan = industry_scan.build(out, self.universe, self.mapping, self.screen, DAY)
        entry = scan["rows"][0]
        self.assertIn("감사인 변경 공시 확인 필요",entry["risks"])
        self.assertEqual(entry["book"]["insiders"]["plannedSales"]["value"], 1000)
        again = {}
        state = deepcopy(out)
        self.assertEqual(inputs.expand(again, out, *args)["secRequests"], 0)
        self.assertEqual(out, state)
        board=previous["governance"]["TEST0"]
        self.assertNotIn("insiders",research.governance(out, self.row, dict(board,amended=True), {}, DAY))
        previous["transactions"]["TEST0"]["cik"] = 55
        self.assertNotIn("insiders",research.governance(out, self.row, board, {}, DAY))

    def test_current_and_last_year_ytd_and_prior_fy_are_not_three_separate_quarters(self):
        q = dict(start="2026-07-01",end=END, filed="2026-11-03", acc=self.acc,
                 revenue=self.row["sales"], op_income=self.row["op"])
        annual = dict(start="2025-01-01",end="2025-12-31",filed="2026-02-01",acc="0000000001-26-000008",
                      revenue=30e6, op_income=3e6, net_income=2e6, ocf=4e6, capex=1e6, sbc=0.3e6)
        gaap={}
        for tag, now, old in [("Revenues",30e6,23e6),("OperatingIncomeLoss",3e6,1.5e6),
                              ("NetIncomeLoss",2e6,1e6), ("ShareBasedCompensation",.4e6,.2e6),
                              ("NetCashProvidedByUsedInOperatingActivities",5e6,3e6),
                              ("PaymentsToAcquirePropertyPlantAndEquipment",2e6,.5e6)]:
            values=[dict(form="10-Q", start=f"{year}-01-01", end=f"{year}-09-30",filed=q["filed"],
                         accn=self.acc, val=v) for year,v in ((2026,now),(2025,old))]
            gaap[tag]={"units":{"USD":values}}

        def calc(fy=annual):
            return research.trailing_from_facts(gaap,self.row,[fy],[q],DAY)
        actual=calc()
        self.assertEqual(actual["periodStart"],"2025-10-01")
        self.assertEqual(actual["revenue"],37e6)
        self.assertEqual(actual["ocf"],6e6)
        self.assertEqual(actual["capex"],2.5e6)
        self.assertEqual(actual["afterSbc"],3e6)
        self.assertFalse(calc(dict(annual,filed="2026-12-01")))
        self.assertFalse(calc(dict(annual,end="2025-10-31")))
        current=gaap["NetCashProvidedByUsedInOperatingActivities"]["units"]["USD"]
        current.append(dict(current[0],val=1))
        self.assertIsNone(calc()["fcf"])
        self.assertNotIn("afterSbc",calc())
        gaap["Revenues"]["units"]["USD"][1]["accn"] = "0000000001-25-000029"
        self.assertFalse(calc())
