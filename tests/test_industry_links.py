import datetime as dt
import json
import unittest

import industry_links as link
import daily_review


class IndustryLinks(unittest.TestCase):
    def test_paths(self):
        sectors=daily_review.sector_catalog()
        self.assertEqual(len(sectors),len(link.PATHS))
        for i,(j,*_) in enumerate(link.PATHS):
            self.assertNotEqual(i,j)
            self.assertIn(j,range(len(sectors)))

    def test_context(self):
        self.assertEqual(link.classify("We could face shortages."),"가능성 언급")
        self.assertEqual(link.classify("We have not experienced shortages."),"완화·부정 표현")
        self.assertEqual(link.classify("We experienced delays due to capacity constraints."),"차질 경험 표현")
        self.assertIsNone(link.classify("Interest increased."))

    def test_sec(self):
        filings=dict(form=["8-K"],items=["1.01, 2.02"],filingDate=["2026-12-03"],accessionNumber=["123-456"],primaryDocument=["a.htm"])
        seen=[]
        def get(url):
            seen.append(url)
            if len(seen)==1:
                return json.dumps(dict(filings=dict(recent=filings)))
            return b'<a href="https://example.org/991.htm">99</a>'
        r=link.earnings(123,dt.date(2026,12,13),get)
        self.assertEqual(len(seen),2)
        self.assertNotIn("release",r)

    def test_hiring(self):
        j=dict(first_published="2026-12-01",title="PCIe Engineer",id=12)
        r=link.hiring(0,dt.date(2026,12,13),lambda _:json.dumps(dict(jobs=[j,j,dict(j,title="Sales"),dict(j,title="Serdes",first_published="2027-01-01")])))
        self.assertEqual(r["count"],1)
