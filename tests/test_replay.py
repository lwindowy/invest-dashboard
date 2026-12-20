import datetime as dt
import unittest
from weekly_audit import record
from financial_replay import replay,report
from audit_examples import forward

D=dt.date.fromisoformat
def filing(cik,when="2019-08-11",end="2019-06-30",growth=15):
    day=D(when)
    return dict(cik=str(cik),day=day,end=D(end),filed=day-dt.timedelta(days=2),acc=str(cik)+end,sic="1001",
                tag="Revenues",sales=15000000,base=10000000,growth=growth,op=3000000,old=1000000,
                metrics=dict(cash=100,liquidity=2,dilution=0,margin=1))

class TestHistory(unittest.TestCase):
    def test_no_future_peers(self):
        rows=[filing(1,growth=50),filing(2),filing(3),filing(4,"2019-08-18")]
        self.assertEqual(next(replay(rows))[1],"자료 부족")
        rows.append(filing(4))
        self.assertEqual(next(replay(rows))[1],"조건부 검토")
        rows.append(filing(1,"2019-05-12","2019-03-31"))
        self.assertEqual(next(replay(rows))[1],"정성 검토")
        rows.extend([filing(i,"2019-08-25",growth=100) for i in range(5,10)])
        self.assertEqual(next(replay(rows))[1],"정성 검토")

    def test_maturity_missing(self):
        rows=[filing(1,growth=50),filing(1,"2019-05-12","2019-03-31")]+[filing(i) for i in range(2,5)]
        x=report(rows,[])["outcomes"][3]["정성 검토"]
        self.assertEqual((x["eligible"],x["matched"]),(1,0))

    def test_next_day_and_missing(self):
        prices={D("2019-01-01"):1,D("2019-01-02"):2,D("2020-01-02"):6}
        self.assertEqual(forward(prices,None,D("2019-01-01"),1)["multiple"],3)
        self.assertIsNone(forward(prices,None,D("2019-01-01"),3))

    def test_first_observation(self):
        d=dict(dailyReview=dict(date="2026-12-16",results=[dict(status="정성 검토")]),discoveries=[
            dict(status="approved",date="2026-12-14",ticker=t,acc=t,sector="s",source="src") for t in "AABCD"])
        record(d,{},D("2026-12-16"))
        record(d,d,D("2026-12-16"))
        slot=d["weeklyAudit"]["2026-12-14"]
        self.assertEqual(slot["days"],["2026-12-16"])
        self.assertEqual([x["ticker"] for x in slot["picks"]],list("ABC"))
        self.assertEqual(slot["picks"][0]["seen"],"2026-12-16")
