import datetime as dt
import unittest

import kr_reference as ref


T = "005930.KS"
F = dict(corp_code="00126380", stock_code="005930", corp_cls="Y", rcept_dt="20260814",
         rcept_no="20260814000001", report_nm="반기보고서 (2026.06)")
START = dt.date(2026,8,14)
HOLIDAY = dt.date(2026,8,17)
NEXT = dt.date(2026,8,18)
END = dt.date(2026,8,19)
SOURCE = {START:(100,10), NEXT:(120,15), END:(130,22)}


def report(b):
    return ref.crosscheck([F], T, START, END, {HOLIDAY}, SOURCE, b)


class KrReference(unittest.TestCase):
    def test_nontrading_days_and_coverage(self):
        r = report(SOURCE)
        self.assertEqual(r["sessions"], {"match":3})
        self.assertEqual(r["observations"][0]["observed"], str(NEXT))
        self.assertEqual(r["observations"][0]["close"], 120)
        self.assertEqual(ref.compare_chart(r, dict(dates=[str(NEXT)], close=[120])), {"outside":1})
        self.assertEqual(ref.compare_chart(r, dict(dates=[str(START),str(NEXT)], close=[100,121])), {"price":1})
        self.assertEqual(ref.compare_chart(r, dict(dates=[str(START),str(END)], close=[100,120])), {"date":1})

    def test_missing_or_conflicting_day_cannot_be_skipped(self):
        for value, problem in ((None,"missing"), ((120,13),"volume"), ((122,15),"price")):
            obj = SOURCE.copy()
            if value:
                obj[NEXT] = value
            else:
                del obj[NEXT]
            r = report(obj)
            self.assertEqual(r["filings"], {problem:1})
            self.assertNotIn("close", r["observations"][0])
        with self.assertRaises(ValueError):
            report({**SOURCE, HOLIDAY:(120,10)})

    def test_inconsistent_identity_or_prices(self):
        row = dict(date="20260818",code="005930",assetType="STOCK",market="KOSPI",source_valid=True,
                   source_status="OBSERVED",close=120,volume=15)
        for change in (dict(volume=0),dict(close=-1),dict(market="KOSDAQ"),dict(code="000660"),dict(source_valid=False)):
            with self.assertRaises(ValueError):
                ref.quotes([dict(row,**change)],T,START,END,primary=True)
        with self.assertRaises(ValueError):
            ref.quotes([row,row],T,START,END,primary=True)
