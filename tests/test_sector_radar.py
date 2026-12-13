import datetime as dt
import unittest
import daily_review as dr


class Radar(unittest.TestCase):
    def test_rotation(self):
        day = dt.date(2026,12,13)
        rows = [dict(t=t,cik=i,acc=str(i),end="2026-09-30",name="Firm")
                for i,t in enumerate(dr.sector_catalog()[0]["pool"]+["X1","X2","X3","X4","X5","X6","MSFT","OLD"])]
        rows[-1]["end"]="2025-01-01"
        universe=dict(rows=rows,sic={str(r["cik"]):"3674" for r in rows})
        state={}
        for start in [1,4]:
            groups=dr.sector_catalog()
            dr.expand(groups,universe,state,day)
            self.assertEqual(len(groups[0]["extra"]),6)
            state.update(index=0,date=str(day))
            picks,history=dr.rotate(state,str(day),groups,rows)
            self.assertEqual(len(picks),20)
            self.assertEqual([r["t"] for r in picks[-3:]],["X"+str(n) for n in range(start,start+3)])
            for r in picks:
                history[r["t"]]=dict(acc=r["acc"],day=str(day))
            day+=dt.timedelta(days=10)

    def test_no_match(self):
        groups=dr.sector_catalog()
        dr.expand(groups,dict(rows=[]),{},dt.date.today())
        self.assertEqual(len(groups),10)
        for s in groups:
            self.assertFalse(s["extra"])
            self.assertTrue(s["radar"]["invalid"])
