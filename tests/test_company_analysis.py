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
