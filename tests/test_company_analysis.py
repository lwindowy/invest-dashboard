"""Boundaries between reference research, public decisions and next-day collection."""
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, Mock

import fetch_data
import filing_backup
import management_review
import research_receipts

TODAY = date(2026, 12, 21)
T, CIK = "PINS", 1506293
ACTUAL = "0001506293-26-000040"
RELEASE = "0001506293-26-000041"
END = "2026-09-30"
ENTRY = dict(t=T, end=END, cik=CIK, acc=ACTUAL, sales=1173929000)
DAY = "2026-10-30"


def submissions(cik=CIK, symbol=T, form="8-K", codes="2.02,9.01"):
    recent = dict(form=["10-Q", form], reportDate=[END, DAY], filingDate=[DAY, DAY],
                  accessionNumber=[ACTUAL, RELEASE], items=["", codes])
    return dict(cik=f"{cik:010d}", tickers=[symbol], filings={"recent":recent})


@patch("research_receipts.sec.stopped", return_value=False)
class FollowTests(TestCase):
    def run_check(self, payload, **kwargs):
        index = "<tr><td>1</td><td>Release</td><td>quarter.htm</td><td>EX-99.1</td></tr>"
        text = "For Q4 2026, we expect revenue to be in the range of $1,200 million to $1,300 million."
        steps = [SimpleNamespace(json=lambda:payload), SimpleNamespace(text=index), SimpleNamespace(text=text)]
        updates = kwargs.get("prior", {})
        with patch("research_receipts.sec.get",side_effect=steps) as get:
            research_receipts.follow(updates, kwargs.get("receipts", {}), {T:ENTRY}, kwargs.get("fin", {}), TODAY)
        return updates, get.call_count

    def test_one_daily_slot_across_both_exhibit_paths(self, stopped):
        old = dict(unverified=dict(day=str(TODAY)))
        self.assertEqual(self.run_check(submissions(),receipts=old), ({},0))
        result, count = self.run_check(submissions())
        self.assertEqual(count, 3)
        saved = result[str(CIK)]
        self.assertEqual(saved["quarter"][0][:4], [DAY,"2026-12-31",1200,1300])
        self.assertEqual(saved["quarterReports"][END], [ENTRY["sales"], DAY, ACTUAL])
        self.assertEqual(self.run_check(submissions(), prior=result)[1], 0)
        cached = management_review.refresh(result, {}, TODAY+timedelta(1))
        self.assertEqual(cached, result)
        verified = management_review.execution(ENTRY, {}, TODAY, extra=cached)
        self.assertEqual([x["state"] for x in verified[-2:]],["below","pending"])
        self.assertEqual(verified[-2]["acc"], ACTUAL)
        # A correction to the scan must not reuse a now-conflicting result.
        revised = management_review.execution(dict(ENTRY,sales=1e9), {}, TODAY, extra=cached)
        self.assertTrue(revised[-2]["conflict"])
        self.assertNotIn("actual",revised[-2])

    def test_no_retry_or_new_numbers_when_identity_or_source_fails(self, stopped):
        for payload in [submissions(cik=1),submissions(symbol="ZZZ"),submissions(codes="2.02,4.02")]:
            record, count = self.run_check(payload)
            self.assertEqual((record,count),({str(CIK):dict(checked=str(TODAY))},1))
        for payload in [submissions(form="8-K/A"),submissions(codes="5.02")]:
            record,count = self.run_check(payload)
            self.assertNotIn("quarter",record[str(CIK)])
            self.assertEqual(count,1)
        fresh = dict(fetched=str(TODAY), companies={T:dict(cik=CIK,release={"date":DAY})})
        self.assertEqual(self.run_check(submissions(),fin=fresh),({},0))
        stopped.return_value = "HTTP 403"
        self.assertEqual(self.run_check(submissions()),({},0))

    def test_public_earnings_are_links_only(self, stopped):
        def doc(form,acc,items):
            return dict(form=form,cik=CIK,date=DAY,tickers=[T],period=END,items=items,
                        url=f'https://www.sec.gov/Archives/edgar/data/{CIK}/{acc.replace("-", "")}/file.htm')
        index = dict(days=90,generated_utc="2026-12-20T11:00:00Z",
                     rows=[doc("8-K",RELEASE,["2.02"]),doc("10-Q",ACTUAL,[])]+[dict(tickers=[],cik=1)]*1000)
        item = filing_backup.index(index,{T:ENTRY},TODAY)["records"][T]
        self.assertEqual(item["earnings"],dict(date=DAY,form="8-K",acc=RELEASE))
        self.assertEqual(item["events"],[])
        self.assertNotIn("quarter",item)


class OrchestrationTests(TestCase):
    @patch("fetch_data.warn")
    @patch("fetch_data.industry_scan.context",side_effect=ValueError("malformed filings"))
    def test_missing_universe_does_not_disable_watch_statement_or_sector_indicators(self, context, warn):
        data = dict(watchlist=dict(us=[dict(ticker=T)]),dailyReview={"paused":"SEC"},
                    sec=dict(fetched=str(TODAY),companies={T:dict(cik=CIK)}),
                    stocks={T:dict(ticker=T,market="us",fund=dict(fetched=str(TODAY),currency="USD",
                            source="Yahoo Finance",quarters=[dict(date=END,revenue=9e6)]))})
        with TemporaryDirectory() as temp, patch("research_receipts.sec.get") as get:
            fetch_data.company_analysis(data, {}, {}, {}, {}, {}, TODAY, None, Path(temp))
            get.assert_not_called()
        self.assertEqual(data["filingBackup"]["watch"][T]["sales"],9e6)
        self.assertIn("sectorDemand",data)
        self.assertEqual(data["dailyReview"],{"paused":"SEC"})
        self.assertNotIn("industryScan",data)
        warn.assert_called_once()

    @patch("fetch_data.warn")
    @patch("fetch_data.filing_backup.build",side_effect=TimeoutError())
    @patch("fetch_data.industry_inputs.expand", side_effect=ValueError("missing quote"))
    @patch("research_receipts.sec.stopped",return_value=True)
    def test_optional_failures_leave_direct_scan_usable(self, stopped, expand, fallback, warn):
        row=dict(ENTRY,tag="Revenues",base=ENTRY["sales"],growth=0,prior=1,op=None,old=None)
        universe=dict(rows=[row],quarter="2026Q3",fetched=str(TODAY))
        data=dict(generated_at=str(TODAY),dailyReview={},sec={},sectors=[dict(name="other",pool=[])])
        with TemporaryDirectory() as temp:
            fetch_data.company_analysis(data, {}, universe, {}, {}, {}, TODAY, Mock(), Path(temp))
        self.assertEqual(data["industryScan"]["count"],1)
        self.assertEqual(data["industryScan"]["research"],0)
        self.assertEqual(warn.call_count,2)

class YearEndTests(TestCase):
    # Original Palantir reports as the annual 10-K arrived, before the first 2026 10-Q.
    day = date(2026, 2, 18)
    t = "PLTR"
    cik = 1321655
    tag = "RevenueFromContractWithCustomerExcludingAssessedTax"
    q3 = "2025-09-30"
    year = "2025-12-31"
    filed = "2026-02-17"
    annual = "0001321655-26-000011"
    nine = "0001321655-25-000131"

    def setUp(self):
        self.row = dict(t=self.t, cik=self.cik, end=self.q3, acc=self.nine, tag=self.tag, sales=1181092000)
        self.docs = {self.q3:[("2025-11-04", self.nine, "10-Q")], self.year:[(self.filed,self.annual,"10-K")]}
        self.total = dict(form="10-K", filed=self.filed, start="2025-01-01", end=self.year,
                          accn=self.annual, val=4475446000)
        self.prior = dict(form="10-Q", filed="2025-11-04", start="2025-01-01", end=self.q3,
                          accn=self.nine, val=3068644000)

    def facts(self, *items, cik=None):
        return dict(cik=cik or self.cik, facts={"us-gaap":{self.tag:{"units":{"USD":list(items)}}}})

    def test_year_end_filing_closes_both_periods_without_changing_first_goal(self):
        original = management_review.HISTORY[str(self.cik)]
        copy = {k:{"guides":original[k]["guides"]} for k in ("quarter","year")}
        response = dict(cik=self.cik,tickers=[self.t],filings={"recent":dict(form=["10-Q","10-K"],
            filingDate=["2025-11-04",self.filed], reportDate=[self.q3,self.year],
            accessionNumber=[self.nine,self.annual], items=["",""])})
        sec_responses = [SimpleNamespace(json=lambda:response),
                         SimpleNamespace(json=lambda:self.facts(self.total,self.prior))]
        updates = {}
        with patch.dict(original, copy), patch("research_receipts.sec.stopped",return_value=False), \
                patch("research_receipts.sec.get",side_effect=sec_responses) as get:
            research_receipts.follow(updates, {}, {self.t:self.row}, {}, self.day)
            self.assertEqual(get.call_count, 2)
            self.assertIn("companyfacts/CIK0001321655.json", get.call_args.args[0])
            carried = management_review.refresh(updates, {}, self.day + timedelta(days=1))
            self.assertEqual(updates, carried)
            def last(kind, day=self.day):
                records = management_review.execution(self.row, {}, day, extra=carried, kind=kind)
                return next(r for r in records if r["end"] == self.year)
            self.assertEqual(last("year")["actual"], 4475.446)
            self.assertEqual(last("year")["issued"], "2025-02-03")
            self.assertEqual(last("quarter")["actual"], 1406.802)
            self.assertEqual(last("quarter")["nine"], self.nine)
            for k in ("quarter", "year"):
                self.assertEqual(last(k)["state"], "above")
                self.assertEqual(last(k,date(2026,2,16))["state"], "unknown")
            carried[str(self.cik)]["yearReports"][self.year][2] = self.nine
            bad = management_review.refresh(carried, {}, self.day)
            self.assertNotIn(self.year, bad[str(self.cik)]["quarterReports"])

    def test_original_filing_currency_issuer_and_period_required(self):
        def compare(*items, cik=None, docs=None):
            return research_receipts.close_year(self.row, docs or self.docs, self.year, self.facts(*items,cik=cik))
        self.assertEqual(compare(self.total)["yearReports"][0],4475446000)
        for bad in (dict(self.total,accn=self.nine),dict(self.total,start="2025-02-01"),
                    dict(self.total,form="10-K/A"),dict(self.total,filed="2026-02-18")):
            self.assertFalse(compare(bad,self.prior))
        self.assertFalse(compare(self.total,cik=1))
        self.assertFalse(compare(self.total,dict(self.total,val=0)))
        self.assertFalse(compare(self.total,docs={**self.docs,self.year:self.docs[self.year]*2}))
        for bad in (dict(self.prior,start="2025-01-02"),dict(self.prior,accn=self.annual),
                    dict(self.prior,val=5e9),dict(self.prior,form="10-Q/A")):
            self.assertNotIn("quarterReports",compare(self.total,bad))
        quarter = dict(self.total,start="2025-10-01",val=1406802000)
        self.assertEqual(compare(self.total,quarter)["quarterReports"],[1406802000,self.filed,self.annual])
        self.assertNotIn("quarterReports",compare(self.total,self.prior,dict(quarter,val=1406801000)))

    def test_unreadable_year_end_does_not_prevent_subsequent_exhibits(self):
        history = {"year": {"guides": [["2025-08-04", self.year, 100, 200, ""]]}}
        extra = {"yearChecked": str(self.day)}
        def missing(days):
            return research_receipts.pending_years(self.t, history, extra, self.day + timedelta(days=days))
        self.assertFalse(missing(30))
        self.assertEqual(missing(46), {self.year})
