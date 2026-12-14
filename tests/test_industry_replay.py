import datetime as dt
import unittest
import json
from pathlib import Path
from industry_replay import scan
from kr_peers import compare

class History(unittest.TestCase):
    def test_exclude_future_and_expenses(self):
        row=dict(day="2024-08-11",filed="2024-08-10",url="https://www.sec.gov/Archives/edgar/data/1/2/a.htm",
                 form="10-Q",sector="기업용 소프트웨어")
        self.assertFalse(scan(row,["Subscription revenues increased our expenses."])["hits"])
        self.assertTrue(scan(row,["Subscription revenues increased by 10%."])["hits"])
        with self.assertRaises(ValueError):
            scan(dict(row,filed=row["day"]),[])

    def test_sources(self):
        folder=Path(__file__).parents[1]/"scripts"
        for c in json.loads((folder/"industry_cases.json").read_text()):
            self.assertEqual(len(c["filings"]),8)
            self.assertTrue(all(f["filed"]<c["day"] for f in c["filings"]))
        self.assertEqual({x["ticker"] for x in json.loads((folder/"replay_summary.json").read_text())["priceOnly"]},{"005930.KS","000660.KS"})

    def test_korea(self):
        def sample(code):
            return dict(financeInfo=dict(itemCode=code,trTitleList=[dict(key=t,isConsensus=v) for t,v in
                [("202509","N"),("202609","N"),("202612","Y")]],rowList=[dict(title=k,columns={"202509":dict(value="100"),"202609":dict(value="150")}) for k in ["매출액","영업이익"]]))
        x=compare(0,dt.date(2026,12,14),sample)
        self.assertEqual(len(x["items"]),2)
        self.assertEqual(x["items"][0]["growth"],50)
        self.assertFalse(compare(0,dt.date(2027,12,14),sample)["items"])
