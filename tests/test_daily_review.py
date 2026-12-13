import datetime as dt
import io
import unittest
from unittest.mock import patch
import daily_review as dr
import notify_review as notify


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.day = dt.date(2026, 12, 13)
        self.rows = [dict(cik=i, acc=str(i), t=str(i), end="2026-09-30", tag=dr.SALES,
                          base=20e6, sales=30e6, growth=50 if i == 1 else 18,
                          prior=12, old=0, op=1e6) for i in range(1,25)]
        self.u = dict(fetched=str(self.day), rows=self.rows, sic={r["t"]:"0001" for r in self.rows})
        self.review = dict(ticker="1",acc="1",status="approved",date=str(self.day),
                           source="https://www.sec.gov/Archives/edgar/data/1/doc.htm",
                           reason="demand",counter="risk",valuation="test",invalidate="test")
        self.m = dict(cash=100,liquidity=2,dilution=0,margin=1)

    def batch(self, previous, approvals):
        d = dict(alerts=[],generated_at="test")
        with patch.object(dr,"metrics",return_value=self.m):
            notices=dr.run(d,previous,self.u,self.day,lambda _: {},approvals)
        return d,notices

    def test_cycle(self):
        initial,n=self.batch({},[])
        self.assertEqual(n,[])
        self.assertEqual(len(initial["dailyReview"]["done"]),20)
        self.assertEqual(len(initial["dailyReview"]["queue"]),1)
        second,n=self.batch(initial,[self.review])
        self.assertEqual(len(n),1)
        self.assertEqual(len(second["alerts"]),1)
        again,n=self.batch(second,[self.review])
        self.assertEqual(n,[])
        self.day+=dt.timedelta(days=1)
        self.u["fetched"]=str(self.day)
        last,n=self.batch(again,[self.review])
        self.assertEqual(len(last["dailyReview"]["results"]),4)
        self.assertEqual(last["discoveries"],[])

    def test_no_false_alert(self):
        for key,v in [("cash",-1),("liquidity",1),("dilution",11),("margin",-3),("cash",None)]:
            with patch.dict(self.m,{key:v}):
                self.assertFalse(self.batch({},[self.review])[1])
        self.assertFalse(self.batch({},[dict(self.review,counter="")])[1])
        self.u["fetched"]="2026-12-12"
        self.assertIn("paused",self.batch({},[])[0]["dailyReview"])

    def test_delivery(self):
        calls=[]
        def post(req,timeout):
            calls.append(req.data)
            return io.BytesIO(b'{"ok":true}')
        notify.send([], "token","id",post)
        notify.send([self.review], "", "id",post)
        self.assertEqual(calls,[])
        notify.send([self.review],"token","id",post)
        self.assertEqual(len(calls),1)
