import datetime as dt
import json
import unittest

import kr_public as kr


TODAY = dt.date(2026, 12, 19)


def payload():
    def row(d,v):
        return dict(TIME=d,DATA_VALUE=v,UNIT_NAME="연%",STAT_CODE="722Y001",ITEM_CODE1="0101000")
    return {"StatisticSearch":{"list_total_count":3,
        "row":[row("20261218","2.25"),row("20261217","2"),row("20261219","2.25")]}}


def dashboard():
    return dict(series={kr.RATE:dict(name="한국은행 기준금리",value=2,source="직접 입력",asof="2026-11-01")},errors=[])


class ECOS(unittest.TestCase):
    def test_rate_uses_distinct_preceding_rate_and_no_key_in_data(self):
        data, history, requests = dashboard(), {}, []
        kr.update_rate(data,history,{}, {},TODAY,"TEST_ONLY",lambda url: requests.append(url) or payload())
        self.assertEqual(len(requests),1)
        self.assertIn("/722Y001/D/20251219/20261219/0101000", requests[0])
        rate = data["series"][kr.RATE]
        self.assertEqual((rate["prev"], rate["diff"], rate["asof"]), (2,.25,str(TODAY)))
        self.assertNotIn("TEST_ONLY",json.dumps([data, history]))
        again, charts = dashboard(), {}
        kr.update_rate(again,charts,data,history,TODAY,"TEST_ONLY",lambda *_: self.fail())
        self.assertEqual(again,data)
        self.assertEqual(charts,history)

    def test_wrong_source_units_dates_and_partial_page(self):
        for bad in (dict(TIME="20261220"),dict(TIME="20261217"),dict(DATA_VALUE="NaN"),dict(UNIT_NAME="원"),
                    dict(STAT_CODE="wrong"),dict(ITEM_CODE1="wrong"),dict(TIME="202612")):
            p=payload()
            p["StatisticSearch"]["row"][0].update(bad)
            with self.assertRaises(ValueError):
                kr.fetch_rate("TEST_ONLY",TODAY,lambda _:p)
        p=payload()
        p["StatisticSearch"]["list_total_count"]=4
        with self.assertRaises(ValueError):
            kr.fetch_rate("TEST_ONLY",TODAY,lambda _:p)

    def test_failure_preserves_manual_or_verified_previous(self):
        def fail(url):
            raise RuntimeError(url)
        data, history = dashboard(), {}
        kr.update_rate(data,history,{}, {},TODAY,None,fail)
        self.assertEqual(data,dashboard())
        kr.update_rate(data,history,{}, {},TODAY,"TEST_ONLY",fail)
        self.assertEqual(data["series"],dashboard()["series"])
        self.assertNotIn("TEST_ONLY",json.dumps(data))
        kr.update_rate(data,history,{}, {},TODAY,"TEST_ONLY",lambda _:payload())
        for prev,chart in ((history,True), ({kr.RATE: {"dates":[]}},False)):
            again, charts = dashboard(), {}
            kr.update_rate(again,charts,data,prev,TODAY+dt.timedelta(days=1),"TEST_ONLY",fail)
            rate = again["series"][kr.RATE]
            self.assertTrue(rate["stale"])
            self.assertEqual(rate["chart"],chart)
            self.assertEqual(rate["value"],2.25)
            self.assertNotIn("TEST_ONLY",json.dumps(again))


class MonthlyExports(unittest.TestCase):
    @staticmethod
    def fetch(url):
        code = url.split("/60/")[1][:7]
        rows = []
        for offset in range(23):
            year, month = 2025 + offset//12, offset%12 + 1
            rows.append(dict(TIME=f"{year}{month:02}", STAT_CODE=code, ITEM_CODE1="3091AA",
                             ITEM_NAME1="반도체", UNIT_NAME="2020=100", DATA_VALUE=str(100+offset)))
        return dict(StatisticSearch=dict(row=rows, list_total_count=len(rows)))

    def test_equal_windows_yoy_cache_and_rejected_refresh(self):
        d, h = dashboard(), {}
        kr.update_chips(d,h,{}, {},TODAY,"TEST_ONLY",self.fetch)
        self.assertEqual(set(h), set(kr.CHIPS))
        for k in kr.CHIPS:
            s = d["series"][k]
            self.assertEqual(s["asof"], "2026-11-01")
            self.assertEqual((s["prev"], s["value"], s["change_pct"]), (110,122,10.91))
        calls = []
        def fail(url):
            calls.append(url)
            raise ValueError(url)
        cached, charts = dashboard(), {}
        kr.update_chips(cached,charts,d,h,TODAY,"TEST_ONLY",fail)
        self.assertFalse(calls)
        self.assertEqual((cached,charts),(d,h))
        stale, charts = dashboard(), {}
        kr.update_chips(stale,charts,d,h,TODAY+dt.timedelta(days=1),"TEST_ONLY",fail)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("TEST_ONLY", json.dumps(stale))
        self.assertTrue(all(stale["series"][k].get("stale") for k in kr.CHIPS))
        self.assertEqual(charts, h)

    def test_two_series_use_common_release_month(self):
        def partial(url):
            reply = self.fetch(url)
            if "403Y002" in url:
                reply["StatisticSearch"]["row"].pop()
                reply["StatisticSearch"]["list_total_count"] -= 1
            return reply
        charts = kr.fetch_chips("TEST_ONLY", TODAY, partial)
        for k in kr.CHIPS:
            self.assertEqual(charts[k]["dates"][-1], "2026-10-01")

    def test_mixed_basis_or_incomplete_monthly_data(self):
        for change in (dict(UNIT_NAME="2015=100"),dict(ITEM_NAME1="컴퓨터"),dict(DATA_VALUE="-1"),
                       dict(TIME="202612"),dict(ITEM_CODE1="309AA"),dict(TIME="202501"),dict(DATA_VALUE="inf")):
            def bad(url):
                p = self.fetch(url)
                p["StatisticSearch"]["row"][2].update(change)
                return p
            with self.subTest(change=change), self.assertRaises(ValueError):
                kr.fetch_chips("TEST_ONLY", TODAY, bad)
        def missing(url):
            p = self.fetch(url)
            p["StatisticSearch"]["row"].pop(-4)
            p["StatisticSearch"]["list_total_count"] -= 1
            return p
        with self.assertRaises(ValueError):
            kr.fetch_chips("TEST_ONLY", TODAY, missing)
