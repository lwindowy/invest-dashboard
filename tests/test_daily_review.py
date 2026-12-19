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
        groups = [dict(name=str(i), firms=[], pool=[str(j) for j in range(1,25)]) for i in range(10)]
        patched = patch.object(dr,"sector_catalog",return_value=groups)
        patched.start()
        self.addCleanup(patched.stop)
        self.review = dict(sector="0",edge="advantage",bottleneck="constraint",ticker="1",acc="1",status="approved",date=str(self.day),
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
        self.assertEqual(len(last["dailyReview"]["results"]),20)
        self.assertEqual(last["discoveries"],[])

        self.assertEqual(last["discoveryWeeks"]["2026-12-07"], {
            "days": {"2026-12-13": "ok"},
            "picks": [dict(self.review, observed="2026-12-13", cik=1)]})
        self.assertEqual(last["discoveryWeeks"]["2026-12-14"]["picks"], [])

    def test_history_pauses_and_recovery(self):
        self.u["fetched"] = "2026-12-12"
        paused, _ = self.batch({}, [self.review])
        start = "2026-12-07"
        self.assertEqual(paused["discoveryWeeks"][start]["days"], {str(self.day): "paused"})
        self.u["fetched"] = str(self.day)
        ready, _ = self.batch(paused, [self.review])
        self.u["fetched"] = ""
        again, _ = self.batch(ready, [])
        self.assertEqual(again["discoveryWeeks"][start]["days"], {str(self.day): "ok"})
        self.day += dt.timedelta(days=15)
        later, _ = self.batch(again, [])
        self.assertEqual(set(later["discoveryWeeks"]), {start, "2026-12-28"})
        self.assertEqual(later["discoveryWeeks"][start], ready["discoveryWeeks"][start])
        self.assertFalse(later["discoveries"])

    def test_history_migration(self):
        old = dict(self.review, date="2026-12-08")
        prior = dict(discoveries=[old, old, dict(old, ticker="2", status="pending")])
        data, notices = self.batch(prior, [self.review])
        self.assertFalse(notices)
        self.assertEqual(data["discoveries"], [dict(old, observed=str(self.day))])

    def test_monday_upgrade_and_empty_week(self):
        data = dict(discoveries=[self.review])
        for _ in range(7):
            self.day += dt.timedelta(days=1)
            self.u["fetched"] = str(self.day)
            data, _ = self.batch(data, [])
        weeks = data["discoveryWeeks"]
        self.assertEqual(weeks["2026-12-07"]["picks"][0]["observed"], "2026-12-14")
        self.assertEqual(weeks["2026-12-14"]["picks"], [])
        self.assertEqual(list(weeks["2026-12-14"]["days"].values()), ["ok"] * 7)

    def test_partial_day(self):
        data = {"alerts": []}
        with patch.object(dr, "metrics", side_effect=ValueError):
            dr.run(data, {}, self.u, self.day, lambda _: {}, [])
        self.assertEqual(data["discoveryWeeks"]["2026-12-07"]["days"], {str(self.day): "partial"})

    def test_no_false_alert(self):
        for key,v in [("cash",-1),("liquidity",1),("dilution",11),("margin",-3),("cash",None)]:
            with patch.dict(self.m,{key:v}):
                self.assertFalse(self.batch({},[self.review])[1])
        self.assertFalse(self.batch({},[dict(self.review,counter="")])[1])
        self.u["fetched"]="2026-12-12"
        self.assertIn("paused",self.batch({},[])[0]["dailyReview"])

    def test_rotation(self):
        d={}
        self.rows[0].update(op=-1, old=10, growth=-50, prior=-60)
        for index in range(11):
            if index==10:
                self.rows[18]["acc"]="fresh"
            d,_=self.batch(d,[])
            state=d["dailyReview"]
            self.assertEqual(state["sector"],str(index%10))
            self.assertEqual(len(state["results"]),20)
            if not index:
                self.assertEqual(state["results"][0]["ticker"],"1")
            self.day+=dt.timedelta(days=1)
            self.u["fetched"]=str(self.day)
        self.assertEqual(state["results"][0]["kind"],"새 공시")
        self.assertEqual(state["results"][1]["ticker"],"21")

    def test_conditional(self):
        self.m.update(dilution=15)
        data,n=self.batch({},[self.review])
        self.assertEqual(data["dailyReview"]["results"][0]["status"],"조건부 검토")
        self.assertFalse(n)
        reviewed=dict(self.review,cause="test",recovery="test")
        self.assertEqual(len(self.batch({},[reviewed])[1]),1)
        self.m.update(cash=-1)
        self.assertFalse(self.batch({},[reviewed])[1])
        self.m.update(dilution=0,liquidity=1.9)
        self.assertFalse(self.batch({},[reviewed])[1])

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
