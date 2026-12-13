import datetime as dt
import unittest
from peer_review import GROUPS, compare
from daily_review import sector_catalog


class Comparison(unittest.TestCase):
    def setUp(self):
        self.row = dict(ticker="AMD",acc="a",status="조건부 검토",annual=dict(evidence=[
            dict(kind=0,text="Our GPUs"),dict(kind=1,text="Our proprietary design"),
            dict(kind=2,text="Supply risk")]))
        self.facts = {t:dict(acc="a",growth=g,end="2026-09-30") for t,g in zip(("AMD","NVDA","INTC"),(25,10,20))}
        self.prices = {t:dict(ps=8 if t=="AMD" else 10,asof="2026-12-11") for t in self.facts}

    def result(self):
        return compare(self.row,GROUPS[0][0],self.facts,self.prices,dt.date(2026,12,13))

    def test_catalog(self):
        self.assertEqual(len(GROUPS),len(sector_catalog()))
        for groups, s in zip(GROUPS,sector_catalog()):
            tickers=[t for g in groups for t in g[1].split()]
            self.assertEqual(len(set(tickers)),len(tickers))
            self.assertTrue(set(tickers)<=set(s["pool"]))

    def test_threshold_and_own_claim(self):
        self.assertTrue(self.result()["check"])
        self.row["annual"]["evidence"][1]["text"]="Competitors have proprietary technology"
        self.assertFalse(self.result()["check"])

    def test_no_price_guess(self):
        for override in [dict(stale=True),dict(ps=None),dict(asof="2026-12-10")]:
            self.prices["NVDA"]=dict(dict(ps=10,asof="2026-12-11"),**override)
            self.assertNotIn("discount",self.result())
            self.assertEqual(self.result()["gap"],10)

    def test_different_quarter(self):
        self.facts["INTC"]["end"]="2026-06-30"
        self.assertNotIn("check",self.result())
        self.assertEqual(self.result()["gap"],15)
