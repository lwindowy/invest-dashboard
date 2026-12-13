import datetime as dt
import unittest
from capital_flows import digest,investment,opportunities,update
from industry_links import BOARDS, ROLES

class Capital(unittest.TestCase):
    day=dt.date(2026,12,13)

    def test_same_contract(self):
        row={"generated_internal_id":"CONT_AWD_1","Description":"semiconductor manufacturer",
             "Award Amount":200,"Total Outlays":0}
        out=digest(dict(results=[row,row]),0,self.day,{})
        self.assertEqual(len(out["items"]),1)
        self.assertIsNone(out["items"][0]["change"])
        row["Total Outlays"]=25
        other=dict(row,generated_internal_id="CONT_AWD_2")
        missing=dict(row,generated_internal_id="CONT_AWD_3")
        missing["Total Outlays"]=None
        new=digest(dict(results=[row,other,missing]),0,self.day+dt.timedelta(days=1),out)["items"]
        self.assertEqual(new[0]["change"],25)
        self.assertIsNone(new[1]["change"])
        self.assertIsNone(new[2]["paid"])

    def test_comparable(self):
        flow=investment(dict(companies=[dict(ticker="A",quarters={"26.09":7,"25.09":10}),
                                        dict(ticker="B",quarters={"26.06":7,"25.06":2})]))
        self.assertEqual((flow["up"],flow["delta"]),(0,-3))

    def test_announcement(self):
        row=dict(id="123",title="Semiconductor Program",oppStatus="posted",closeDate="12/12/2026")
        data=dict(errorcode=0,data=dict(oppHits=[row,dict(row,id="124",closeDate="01/01/2027")]))
        self.assertEqual(len(opportunities(data,0,self.day)["items"]),1)

    def test_stale_and_rotate(self):
        data=dict(sectors=[dict(name=str(i)) for i in range(10)])
        prior=dict(sectors=[dict(name="0",funding=dict(contract=dict(date="2026-12-12",items=[])))])
        def error(body):
            raise TimeoutError
        update(data,prior,self.day,error)
        self.assertTrue(data["sectors"][0]["funding"]["contract"]["error"])
        self.assertEqual(data["sectors"][0]["funding"]["contract"]["date"],"2026-12-12")
        update(data,data,self.day,error)
        self.assertIn("attempt",data["sectors"][1]["funding"])
        self.assertEqual(set(BOARDS),set(ROLES))
        self.assertEqual(len(BOARDS),10)
