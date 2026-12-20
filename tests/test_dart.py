"""Small artificial examples for optional DART requests. Archive checks are documented separately."""
import datetime as dt
import json
import unittest

import kr_public as kr

T = "005930.KS"
NOW = dt.datetime(2025, 3, 20, 14, tzinfo=kr.KST)
ROW = dict(rcept_no="20250311000001", rcept_dt="20250312", report_nm="사업보고서 (2024.12)",
           corp_code="00126380", stock_code="005930", corp_cls="Y")


def listing(*rows):
    return {"status": "000", "total_count": len(rows), "list": list(rows)}


def accounts():
    rows = []
    for name, amount in (("매출액", "1,234"), ("영업이익", "0"), ("당기순이익(손실)", "-2")):
        row = dict(ROW, fs_div="CFS", sj_div="IS", account_nm=name,
                   currency="KRW", bsns_year="2024", reprt_code="11011")
        for i, prefix in enumerate(("thstrm", "frmtrm", "bfefrmtrm")):
            row[prefix + "_dt"] = f"{2024-i}.01.01 ~ {2024-i}.12.31"
            row[prefix + "_amount"] = amount
        rows.append(row)
    return {"status": "000", "list": rows}


class Dart(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def fetch(self, url, params):
        self.calls.append((url, params))
        if url.endswith("fnlttSinglAcnt.json"):
            return accounts()
        if params["pblntf_ty"] == "A":
            return listing(ROW)
        return {"status": "013"}

    def collect(self, previous=None, instant=NOW, key="TEST_ONLY", get=None):
        data = dict(watchlist={"kr": [{"ticker": T}, {"ticker": "999999.KS"}]}, errors=[])
        kr.update_dart(data, previous or {}, instant, key, get or self.fetch)
        self.assertNotIn("TEST_ONLY", json.dumps(data))
        return data

    def test_scope_precision_kst_and_cache(self):
        self.assertNotIn("dart", self.collect(key=""))
        d = self.collect(instant=NOW.astimezone(dt.timezone.utc))
        self.assertEqual(list(d["dart"]), [T])
        info = d["dart"][T]
        self.assertFalse(d["errors"])
        self.assertEqual(info["material"], [])
        self.assertEqual(info["checked"], "2025-03-20T14:00+09:00")
        self.assertEqual(info["annual"]["date"], "2025-03-12")
        self.assertEqual(info["annual"]["rows"][2], dict(year=2022, sales=1234, operating=0, net=-2))
        self.assertEqual(self.collect(d, NOW + dt.timedelta(hours=5)), d)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[1][1]["bgn_de"], "20250219")
        self.assertEqual(self.calls[2][1]["bsns_year"], "2024")
        self.collect(d, NOW + dt.timedelta(hours=6))
        self.assertEqual(len(self.calls), 5)  # the same filing needs no new accounts request
        self.assertTrue(self.collect(d, key="")["dart"][T]["stale"])

    def test_no_reuse_across_a_correction(self):
        prior = self.collect()
        amendment = dict(ROW, report_nm="[기재정정]사업보고서 (2024.12)",
                         rcept_no="20250320000001", rcept_dt="20250320")
        older = dict(ROW, report_nm="[기재정정]사업보고서 (2023.12)",
                     rcept_no="20250321000002", rcept_dt="20250321")

        def updated(url, params):
            if params.get("pblntf_ty") == "A":
                return listing(older, amendment, ROW)
            return self.fetch(url, params)

        data = self.collect(prior, NOW + dt.timedelta(days=1), get=updated)
        info = data["dart"][T]
        self.assertEqual(len(info["periodic"]), 3)
        self.assertEqual(kr.latest_annual(info["periodic"], NOW.date())["receipt"], amendment["rcept_no"])
        self.assertIsNone(info["annual"])
        self.assertTrue(data["errors"])

    def test_incomplete_or_invalid_filing_fails_closed(self):
        for bad in [dict(corp_code="00164779"), dict(stock_code="005935"), dict(corp_cls="K"),
                    dict(rcept_no="20250313000001"), dict(rcept_dt="20250230"),
                    dict(rcept_dt="20250330"), dict(report_nm=" ")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                kr.filings(listing(dict(ROW, **bad)), T, dt.date(2025, 1, 1), NOW.date())
        for res in [listing(ROW, ROW), dict(listing(ROW), total_count=2), {"status": "020"}]:
            with self.assertRaises(ValueError):
                kr.filings(res, T, dt.date(2025, 1, 1), NOW.date())

    def test_conflicting_or_missing_values_not_summed(self):
        filing = self.collect()["dart"][T]["annual"]
        for change in [dict(thstrm_amount="124"), dict(bfefrmtrm_amount="1,00"), dict(currency="USD"),
                       dict(frmtrm_dt="2023.04.01~2023.12.31"), dict(reprt_code="11012"),
                       dict(rcept_no="20250312000004"), dict(thstrm_amount="10000000000000000")]:
            res = accounts()
            res["list"].append(dict(res["list"][0], **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                kr.statements(res, T, filing)
        res = accounts()
        res["list"].append(dict(res["list"][2]))
        self.assertEqual(kr.statements(res, T, filing), filing)
        res["list"][0]["fs_div"] = "OFS"
        with self.assertRaises(ValueError):
            kr.statements(res, T, filing)

    def test_failure_distinguishes_empty_and_unavailable_without_exposing_key(self):
        def fail(url, params):
            raise RuntimeError(str(params))

        def partial(url, params):
            return fail(url, params) if params.get("pblntf_ty") == "B" else self.fetch(url, params)

        d = self.collect(get=partial)
        self.assertIsNone(d["dart"][T]["material"])
        self.assertTrue(d["dart"][T]["annual"])
        self.assertTrue(d["errors"])
        stale = self.collect(d, NOW + dt.timedelta(days=1), get=fail)["dart"][T]
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["checked"], d["dart"][T]["checked"])
        self.assertTrue(self.collect(get=fail)["errors"])
