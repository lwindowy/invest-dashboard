import datetime as dt
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import sec

CFG = {"cik":2026053, "name":"퍼싱 스퀘어"}


def filing(code, date, end, amendment=False):
    return dict(accessionNumber="0001172661-26-"+code, filingDate=date, reportDate=end,
                primaryDocument="xslForm13F_X02/primary_doc.xml", form="13F-HR/A" if amendment else "13F-HR")


ORIGINAL = filing("003790","2026-08-14","2026-06-30")
ADDITION = filing("005426","2026-11-16","2026-06-30",True)
LATEST = filing("005427","2026-11-16","2026-09-30")


def holding(key="ABC000", value=100, shares=5):
    return dict(key=key, issuer=key, value=value, shares=shares)


class ManagerTests(unittest.TestCase):
    def test_xml_option_principal_and_ambiguous_amendments(self):
        def response(url):
            if url.endswith("primary_doc.xml"):
                return SimpleNamespace(content=f'<doc xmlns="urn:sec"><amendmentType>{kind}</amendmentType></doc>'.encode())
            if url.endswith("index.json"):
                return SimpleNamespace(json=lambda: {"directory":{"item":[{"name":"primary_doc.xml"},{"name":"info.xml"}]}})
            self.assertTrue(url.endswith("/info.xml"))
            rows = [f"""<infoTable><nameOfIssuer>ABC</nameOfIssuer><cusip>123456001</cusip>
                    <shrsOrPrnAmt><sshPrnamt>5</sshPrnamt><sshPrnamtType>{unit}</sshPrnamtType></shrsOrPrnAmt>
                    <putCall>{option}</putCall><value>100</value></infoTable>"""
                    for option, unit in [("","SH"), ("Put","SH"), ("Call","SH"), ("","PRN")]]
            return SimpleNamespace(content=('<informationTable xmlns="urn:sec">'+''.join(rows)+'</informationTable>').encode())
        with patch("sec.get", side_effect=response):
            kind = "NEW HOLDINGS"
            action, rows = sec.parse_13f(2026053, ADDITION)
            self.assertEqual((action, len(rows), rows[0]["key"]), (kind,1,"123456"))
            kind = "UNKNOWN"
            with self.assertRaisesRegex(ValueError,"유형"):
                sec.parse_13f(2026053, ADDITION)

    @patch("sec.parse_13f")
    def test_additions_restated_reports_duplicates_and_units(self, parse):
        parse.side_effect = [("",[holding(),holding()]),("NEW HOLDINGS",[holding("XYZ")])]
        report = sec.report_13f(1,[ORIGINAL,ADDITION])
        self.assertEqual((report["total"],len(report["holdings"])),(300,2))
        parse.side_effect = [("",[holding()]),("RESTATEMENT",[holding("XYZ",1,100)])]
        report = sec.report_13f(1,[ORIGINAL,ADDITION])
        self.assertTrue(report["estimated_unit"])
        self.assertEqual(report["total"],1000)
        self.assertNotIn("ABC000",report["holdings"])
        parse.side_effect = [("NEW HOLDINGS", [holding()])]
        with self.assertRaisesRegex(ValueError,"기준 보고서"):
            sec.report_13f(1,[ADDITION])
        parse.side_effect = [("",[holding()]),("",[holding()])]
        with self.assertRaisesRegex(ValueError,"원본 중복"):
            sec.report_13f(1,[ORIGINAL,ORIGINAL])

    @patch("sec.recent")
    @patch("sec.parse_13f")
    def test_new_amendment_to_previous_period_invalidates_unchanged_latest(self, parse, recent):
        recent.return_value = [LATEST, ORIGINAL]
        parse.side_effect = [("",[holding("XYZ")]), ("",[holding()])]
        old = sec.manager(CFG,None,{})
        self.assertEqual(old["top"][0]["change"], "새로 보고")
        recent.return_value = [ADDITION, LATEST, ADDITION, ORIGINAL]
        parse.side_effect = [("",[holding("XYZ")]), ("",[holding()]), ("NEW HOLDINGS",[holding("XYZ")])]
        current = sec.manager(CFG,old,{})
        self.assertEqual(current["top"][0]["change"], "그대로")
        self.assertEqual(len(current["report_sources"]),3)
        self.assertEqual(current["period"],"2026-09-30")
        self.assertEqual(sec.manager(CFG,current,{}), {**current, "stale":False})
        recent.return_value = [LATEST,ORIGINAL]
        with self.assertRaisesRegex(ValueError,"정정 내역"):
            sec.manager(CFG,current,{})

    @patch("sec.recent", return_value=[LATEST,ORIGINAL,ADDITION])
    @patch("sec.parse_13f", side_effect=[("",[holding()]),("",[holding()]),ValueError("unknown")])
    def test_no_false_trade_when_amendment_is_unreadable(self, *_):
        data = sec.manager(CFG,None,{})
        self.assertTrue(data["comparison_missing"])
        self.assertIsNone(data["top"][0]["change"])
        self.assertEqual(data["sold"], [])

    def test_changed_manager_is_not_a_same_day_cache_hit(self):
        day = dt.date(2026,12,19)
        cfg = {"watchlist":{"us":[]}, "sec":{"managers":[CFG]}}
        old = {"fetched": str(day), "managers":[{"cik":1336528,"watch_keys":[]}]}
        with patch("sec.get", side_effect=TimeoutError):
            data = sec.build(cfg,old,day,lambda *args:None)
        self.assertTrue(data["stale"])
        self.assertEqual(data["managers"], [])
        self.assertEqual(data["manager_gaps"], ["퍼싱 스퀘어"])
        self.assertEqual(sec.match_key("NEBIUS GROUP\u00a0N.V."),"NEBIUS")
        self.assertEqual(sec.match_key(None),"")
