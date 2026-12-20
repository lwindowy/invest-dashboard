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
        self.rows[0]["acc"] = "0000000001-26-000001"
        self.u = dict(fetched=str(self.day), rows=self.rows, sic={r["t"]:"0001" for r in self.rows})
        groups = [dict(name=str(i), firms=[], pool=[str(j) for j in range(1,25)]) for i in range(10)]
        patched = patch.object(dr,"sector_catalog",return_value=groups)
        patched.start()
        self.addCleanup(patched.stop)
        self.review = dict(sector="0",edge="advantage",bottleneck="constraint",ticker="1",acc=self.rows[0]["acc"],status="approved",date=str(self.day),
                           source="https://www.sec.gov/Archives/edgar/data/1/000000000126000001/doc.htm",
                           reason="demand",counter="risk",valuation="test",invalidate="test")
        self.m = dict(cash=100,liquidity=2,dilution=0,margin=1)

    def test_korean_comparisons_keep_limit(self):
        for count in (0, 1, 2):
            with self.subTest(count=count), patch.object(dr, "metrics", return_value=self.m):
                data = {"alerts": []}
                dr.run(data, {}, self.u, self.day, lambda _: {}, [],
                       lambda i, day: dict(date=str(day), items=[{}] * count))
                rows = data["dailyReview"]["results"]
                self.assertEqual([x["ticker"] for x in rows], [str(i) for i in range(1, 21-count)])
                again = {}
                dr.run(again, data, self.u, self.day, lambda _: {}, [], lambda *_: self.fail())
                self.assertEqual(again["dailyReview"]["results"], rows)

    def test_small_pool_and_exploration_order(self):
        for size in (4, 24):
            for extras in range(4):
                pool = [str(i) for i in range(1, size+1)]
                outside = pool[size-extras:]
                group = dict(name="s", pool=pool, extra=dict.fromkeys(outside))
                selected, _ = dr.rotate({}, str(self.day), [group], self.rows,
                                        lambda i, day: dict(date=str(day), items=[{}, {}]))
                self.assertEqual([x["t"] for x in selected],
                                 pool[:min(18, size)-extras] + outside)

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

    def test_same_day_retry_only_failed_rows_and_keep_enrichment(self):
        calls = []
        def get(url):
            calls.append(url)
            if len(calls) == 2:
                raise TimeoutError()
            return {}
        initial = {"alerts": []}
        repaired = {"alerts": []}
        with patch.object(dr, "metrics", return_value=self.m):
            dr.run(initial, {}, self.u, self.day, get, [])
            rows = initial["dailyReview"]["results"]
            self.assertEqual(rows[1]["status"], "수집 실패")
            rows[1].update(annual={"filed":"2026-10-31"}, attempts=1)
            dr.run(repaired, initial, self.u, self.day, get, [])
            new = repaired["dailyReview"]["results"]
            self.assertEqual([x["acc"] for x in new], [x["acc"] for x in rows])
            self.assertEqual((len(calls), calls[-1]), (21, calls[1]))
            self.assertEqual(new[1]["annual"], rows[1]["annual"])
            self.assertEqual(new[1]["factsAttempts"], 2)
            self.assertEqual(rows[1]["status"], "수집 실패")
            self.assertNotEqual(new[1]["status"], "수집 실패")
            dr.run({}, repaired, self.u, self.day, lambda *_: self.fail(), [])

    def test_retry_limit_and_replaced_filing(self):
        with patch.object(dr, "metrics", side_effect=TimeoutError()) as collect:
            data, again = {}, {}
            dr.run(data, {}, self.u, self.day, lambda _: {}, [])
            self.rows[0]["acc"] = "0000000001-26-001002"
            dr.run(again, data, self.u, self.day, lambda _: {}, [])
            dr.run({}, again, self.u, self.day, lambda _: {}, [])
            self.assertEqual(collect.call_count, 39)
            self.assertEqual(again["dailyReview"]["results"][0]["acc"], self.review["acc"])

    def test_reject_mismatched_source_bad_date_extra_fields_and_blank_text(self):
        url = self.review["source"]
        for change in [dict(source=url.replace("/1/", "/8/")), dict(source=url.replace("001/doc", "002/doc")),
                       dict(source=url.replace("doc.htm","../other.htm")), dict(source="https://www.sec.gov/Archives/edgar/data/1/"),
                       dict(source=url+"?extra"), dict(date="2026-12-1X"), dict(date="2026-12-12"),
                       dict(counter="  "), dict(edge=[]), dict(sector="8"), dict(acc="unknown")]:
            with self.subTest(change=change):
                self.assertFalse(self.batch({}, [dict(self.review, **change)])[1])
        result, notices = self.batch({}, [None, {"acc":[]}, dict(self.review, extra="test")])
        self.assertEqual(len(notices), 1)
        self.assertNotIn("extra", notices[0])
        self.assertEqual(notices[0]["cik"], 1)
        self.assertEqual(result["dailyReview"]["queue"], [])

    def test_only_already_linked_annual_report_may_have_different_accession(self):
        first, _ = self.batch({}, [])
        url = self.review["source"].replace("001/doc", "009/doc")
        annual = {"url":url, "filed":"2026-12-14"}
        first["dailyReview"]["bySector"]["0"]["results"][0]["annual"] = annual
        review = dict(self.review,source=url)
        self.assertFalse(self.batch(first, [review])[1])
        annual["filed"] = "2026-01-01"
        self.assertEqual(len(self.batch(first, [review])[1]), 1)

    def test_seen_approval_reserves_slot_if_feed_is_missing(self):
        prior = dict(weeklyAudit={"2026-12-07": {"picks":[{"ticker":t} for t in "ABC"]}})
        self.assertFalse(self.batch(prior, [self.review])[1])
        prior["weeklyAudit"]["2026-12-07"]["picks"] = [{"ticker":"1"}]
        self.assertFalse(self.batch(prior, [self.review])[1])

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
