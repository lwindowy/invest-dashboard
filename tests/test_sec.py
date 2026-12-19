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


class InsiderTests(unittest.TestCase):
    def parse(self, prices):
        transactions = "".join(f"""
            <nonDerivativeTransaction><transactionDate><value>2026-09-10</value></transactionDate>
            <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
            <transactionAmounts><transactionShares><value>2</value></transactionShares>
            <transactionPricePerShare><value>{px}</value></transactionPricePerShare></transactionAmounts>
            </nonDerivativeTransaction>""" for px in prices)
        xml = f"<ownershipDocument><aff10b5One>1</aff10b5One>{transactions}</ownershipDocument>"
        with patch("sec.get", return_value=SimpleNamespace(content=xml.encode())):
            return sec.parse_form4(1, LATEST)[0]

    def test_one_missing_transaction_price_suppresses_the_combined_amount(self):
        complete = self.parse([10.2, 10.2])
        self.assertEqual((complete["shares"], complete["price"], complete["value"]), (4,10.2,41))
        self.assertTrue(complete["planned"])
        missing = self.parse([10.2, ""])
        self.assertEqual(missing["shares"], 4)
        self.assertIsNone(missing["value"])
        self.assertIsNone(missing["price"])
        rows = [{**row, "owner":name, "planned":False} for row,name in [(missing,"A"),(complete,"B"),(complete,"C")]]
        episode = sec.clusters(rows,dt.date(2026,9,11))["sell"][0]
        self.assertIsNone(episode["value"])
        self.assertEqual(episode["people"],3)
        self.assertEqual(sec.total_value([]),0)

    def test_form4_cap_and_failed_documents_are_not_counted_as_read(self):
        day = dt.date(2026,12,19)
        forms = [dict(form="4", filingDate=str(day), accessionNumber=str(i)) for i in range(63)]
        old = {"form4_seen": [str(i) for i in range(59)]}
        with patch("sec.recent",return_value=forms),patch("sec.parse_form4",side_effect=TimeoutError) as parse:
            result = sec.company("TEST",1,old,day)
        self.assertEqual(parse.call_count,1)
        self.assertEqual(result["form4_missing"],4)
        self.assertEqual(result["form4_total"],63)
        self.assertNotIn("59",result["form4_seen"])

    def test_reused_ticker_cannot_take_an_unrelated_issuers_trades(self):
        prev = {"companies":{"TEST":{"cik":22, "insider":[]}}}
        with patch("sec.get") as get, patch("sec.company",side_effect=TimeoutError):
            get.return_value.json.return_value={"a":{"ticker":"TEST","cik_str":1,"title":"Test Inc"}}
            result=sec.build({"watchlist":{"us":[{"ticker":"TEST","name":"Test"}]}},prev,
                             dt.date(2026,12,19),lambda *args:None)
        self.assertNotIn("TEST", result["companies"])


@patch("sec.time.sleep", lambda *_: None)
class EdgarRequestsTests(unittest.TestCase):
    def setUp(self):
        sec.begin_collection()
        self.addCleanup(sec.begin_collection)

    @staticmethod
    def response(code=200):
        response = sec.requests.Response()
        response.status_code = code
        response._content = b"{}"
        return response

    @patch("sec.requests.get")
    def test_limit_crosses_modules_but_not_refreshes(self, request):
        import hidden
        for code in (403, 429):
            with self.subTest(code=code):
                sec.begin_collection()
                request.reset_mock()
                request.side_effect = [self.response(code), self.response()]
                with self.assertRaises(sec.requests.HTTPError):
                    sec.get(sec.TICKERS)
                with self.assertRaisesRegex(RuntimeError, str(code)):
                    hidden.read(hidden.LIST)
                request.assert_called_once()
                sec.begin_collection()
                self.assertEqual(hidden.read(hidden.LIST), {})
                self.assertEqual(request.call_args.kwargs["timeout"], 10)

    @patch("sec.requests.get")
    def test_only_indexes_cached_during_this_run(self, request):
        request.return_value = self.response()
        for _ in range(2):
            for url in [sec.TICKERS, sec.SUBMISSIONS + "CIK0000000001.json", sec.ARCHIVE + "/1/file.xml"]:
                sec.get(url)
        self.assertEqual(request.call_count, 4)
        sec.begin_collection()
        sec.get(sec.TICKERS)
        self.assertEqual(request.call_count, 5)

    @patch("sec.requests.get")
    def test_consecutive_transport_failures_and_recovery(self, request):
        request.side_effect = [TimeoutError, sec.requests.Timeout, self.response(404),
                               TimeoutError, self.response(), sec.requests.ConnectionError,
                               TimeoutError, sec.requests.Timeout]
        for _ in range(8):
            try:
                sec.get(sec.ARCHIVE)
            except (TimeoutError, sec.requests.RequestException):
                pass
        with self.assertRaisesRegex(RuntimeError, "3회"):
            sec.get(sec.ARCHIVE)
        self.assertEqual(request.call_count, 8)

    @patch("sec.time.monotonic", side_effect=[5, 9])
    @patch("sec.requests.get")
    def test_shared_wait_budget(self, request, _clock):
        client = sec.EdgarRequests(seconds=5)
        request.return_value = self.response()
        client.get(sec.TICKERS, 40)
        self.assertLess(request.call_args.kwargs["timeout"], 5)
        self.assertEqual(client.remaining, 1)
        self.assertIs(client.get(sec.TICKERS, 40), request.return_value)
        with self.assertRaisesRegex(RuntimeError, "시간 소진"):
            client.get(sec.ARCHIVE, 40)
        request.assert_called_once()
