import datetime as dt
import unittest
from bottlenecks import analyze, mine

DAY=dt.date(2026,12,13)
POS="Our factory is facing a photomask shortage."
OTHER="The photomask shortage has delayed deliveries."
RELIEF="The photomask shortage has eased."

def row(i,text=POS,date="2026-11-01"):
    return dict(ticker=str(i),annual=dict(url=f"https://www.sec.gov/Archives/edgar/data/{i}/123/a.htm",
                                        filed=date,constraints=mine([text])))

def run(rows,prior=None,**fields):
    return analyze(fields,dict(results=rows),DAY,prior or {})

class TestDiscovery(unittest.TestCase):
    def test_open_term_and_known(self):
        self.assertEqual(run([row(1)])["items"][0]["term"],"photomask")
        self.assertFalse(run([row(1)],radar={"terms":"wafer|photomask"})["items"])
        self.assertFalse(run([row(1,POS.replace("photomask","memory"))],now="고대역폭 메모리 확보")["items"])

    def test_duplicate_document_and_issuer(self):
        self.assertEqual(run([row(1),row(1,OTHER),row(2)])["items"][0]["count"],1)
        self.assertEqual(run([row(1),row(2,OTHER)])["items"][0]["count"],2)

    def test_uncertain_historical_negative(self):
        for text in ["There is no photomask shortage.","We could experience a photomask shortage.",
                     "We have previously faced a photomask shortage.","There is a photomask shortage in 2022.",
                     "The photomask shortage has not eased.",RELIEF]:
            self.assertFalse(run([row(1,text)])["items"],text)
        self.assertFalse(run([row(1,date="2023-01-01"),row(2,date="2026-12-14")])["items"])

    def test_relief_change(self):
        first=run([row(1)])
        next_card=run([row(1),row(2,RELIEF)],first)["items"][0]
        self.assertEqual(next_card["status"],"완화 근거 있음")
        self.assertEqual(next_card["change"]["before"],"단일 기업 단서")
        self.assertEqual(next_card["counter"][0]["ticker"],"2")

    def test_rotation_and_expiry(self):
        prior=run([row(1)])
        self.assertEqual(run([row(2,OTHER)],prior)["items"][0]["count"],2)
        self.assertEqual(run([row(1)],prior)["items"][0]["count"],1)
        prior["archive"][0]["observed"]="2026-10-01"
        self.assertFalse(run([],prior)["items"])

    def test_context_not_a_vote(self):
        feed=dict(date=str(DAY),items=[dict(description="Photomask equipment",url="https://www.usaspending.gov/award/x")])
        card=run([row(1)],funding=dict(contract=feed,grant=dict(feed,error=True)))["items"][0]
        self.assertEqual((card["count"],len(card["links"])),(1,1))
        self.assertFalse(run([],funding=dict(contract=feed))["items"])

    def test_limit_and_model(self):
        import numpy as np
        class Model:
            def encode(self,texts):
                return np.array([[1.,0.],[0.,1.],[.75,.25]])
        rows=[row(i,POS.replace("photomask",word)) for i,word in enumerate(["glass","water","coolant","wiring"])]
        rows[-1]["annual"]["constraints"]=mine(["Our wiring shortage is ongoing."],Model())
        items=run(rows)["items"]
        self.assertEqual(len(items),3)
        self.assertEqual(items[0]["term"],"wiring")
