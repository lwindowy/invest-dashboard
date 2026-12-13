import datetime as dt
import unittest
from unittest.mock import patch
import suppliers as s
from supply_evidence import extract

DAY=dt.date(2026,12,13)
BASE="https://www.sec.gov/Archives/edgar/data/123/12345/"
REPORT=BASE+"a.htm"
EX=BASE+"ex21.htm"
TERM="indium phosphide"
LINE="We manufacture InP lasers at a facility we own."
HTML=b'<a href="ex21.htm">Exhibit 21</a>'

def doc(*lines):
    return dict(url=REPORT,operations=extract(lines,HTML,REPORT),filed="2026-12-01",ticker="AAA")

def build(term=TERM):
    row=dict(ticker="AAA",annual=doc(LINE))
    group=dict(discovery=dict(items=[dict(term=term)]))
    return dict(sectors=[group],dailyReview=dict(bySector={"industry":dict(results=[row],date=str(DAY))}))

def run(d,get,prev=None):
    with patch.dict(s.CONFIG,comparison=[]):
        s.update(d,prev or {},DAY,{"123":"Parent Inc."},get)
    return d["sectors"][0]["discovery"]["items"][0]["supply"]

def read(url):
    assert url==EX
    return b"<table><tr><td>Finisar Corporation</td><td>Delaware</td></tr></table>"

class SupplyTests(unittest.TestCase):
    def test_alias_and_role(self):
        x=s.evidence(doc(LINE,"Our revenue declined for InP lasers."),TERM)
        self.assertTrue(x["production"] and x["risk"])
        self.assertEqual(x["role"],"레이저·광소자 생산")
        self.assertFalse(s.matches(TERM,"A pinpointer"))

    def test_no_buyer_or_future(self):
        for line in ("We buy InP wafers.","We could manufacture InP lasers.",
                     "We manufacture computers using InP diodes.","We do not manufacture InP.",
                     "We received a contract for InP.", "We intend to expand InP capacity."):
            self.assertIsNone(s.evidence(doc(line),TERM),line)

    def test_order_scope(self):
        line="We received a contract for switches."
        self.assertEqual(s.evidence(doc(LINE,line),TERM)["otherOrder"],line)
        self.assertTrue(s.evidence(doc(LINE,"We secured a contract for InP."),TERM)["orders"])
        for line in ("Our suppliers received orders from customers for InP.",
                     "Cancellation of orders from customers for InP increased."):
            self.assertFalse(s.evidence(doc(LINE,line),TERM)["orders"])

    def test_parent_via_exhibit_and_cache(self):
        d=build()
        self.assertEqual(run(d,read)["items"][0]["patents"][0]["via"],EX)
        self.assertTrue(run(build(),lambda _:self.fail(),d)["items"][0]["patents"])
        self.assertFalse(run(build(),lambda _:b"<table><tr><td>Finisar Corporation UK</td></tr></table>")["items"][0]["patents"])

    def test_missing_exhibit(self):
        def fail(url):
            raise TimeoutError()
        x=run(build(),fail)["items"][0]
        self.assertTrue(x["unavailable"])
        self.assertFalse(x["patents"])
        self.assertNotIn("exhibit",extract([],b'<a href="https://example.org/ex21.htm">',REPORT))

    def test_award_requires_both(self):
        d=build()
        good=dict(description="InP wafer supply",recipient="PARENT INC")
        d["sectors"][0]["funding"]=dict(contract=dict(date=str(DAY),items=[
            good,dict(good,recipient="PARENT INC USA"),dict(good,description="other"),
            dict(good,start="2027-01-01")]),grant=dict(date=str(DAY),error=True,items=[good]))
        self.assertEqual(len(run(d,read)["items"][0]["awards"]),1)

    def test_no_guessing_or_future(self):
        self.assertTrue(run(build("space"),read)["broad"])
        d=build()
        d["dailyReview"]["bySector"]["industry"]["results"][0]["annual"]["filed"]="2027-01-01"
        self.assertEqual(run(d,read)["scanned"],0)
        d=build()
        d["dailyReview"]["bySector"]["industry"]["date"]="2026-10-01"
        self.assertFalse(run(d,read)["items"])
