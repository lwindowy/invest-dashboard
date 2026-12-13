import datetime as dt
import unittest
import industry_sources as m


class Sources(unittest.TestCase):
    day=dt.date(2026,12,13)

    def test_jump(self):
        items=[dict(date=str(self.day-dt.timedelta(days=i)),title=t,url=str(i))
               for i,t in enumerate(["memory shortage","memory shortage","memory shortage","other","last"],1)]
        self.assertEqual(m.shifts(items,self.day)["changes"],[])
        items.extend(dict(date="2026-11-01",title=str(i),url=str(i)) for i in range(5))
        self.assertEqual(m.shifts(items,self.day)["changes"][0]["recent"],3)

    def test_dated_and_limited(self):
        row=dict(title="Semiconductor investment",objectID="1",created_at_i=1796471076)
        d=m.parse("hn",dict(hits=[row,row,dict(row,objectID="abc")],nbHits=300),0,self.day)
        self.assertEqual(d["count"],1)
        self.assertNotIn("trend",d)
        r=dict(title="Semiconductor policy",publication_date="2026-11-20",html_url="https://www.federalregister.gov/x")
        us=m.parse("us",dict(results=[r,dict(r,html_url="https://example.org"),dict(r,publication_date="2027-01-01")],count=3),0,self.day)
        self.assertEqual(us["count"],1)

    def test_rotation_cache(self):
        data=dict(sectors=[dict(name=str(i)) for i in range(10)],dailyReview=dict(index=5))
        def fail(url):
            raise TimeoutError
        previous=dict(sectors=[dict(name="5",sources={"uk":dict(date="2026-12-12",items=[],count=0)})])
        m.update(data,previous,self.day,fail)
        self.assertEqual(data["sectors"][5]["sources"]["uk"]["date"],"2026-12-12")
        self.assertTrue(data["sectors"][5]["sources"]["uk"]["error"])
        m.update(data,data,self.day,fail)
        self.assertIn("us",data["sectors"][6]["sources"])
