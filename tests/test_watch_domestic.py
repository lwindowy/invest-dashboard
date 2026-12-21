"""Domestic filings for any supported, uniquely identified Korean watchlist entry."""

import datetime as dt
import io
import json
import unittest
import zipfile
from unittest.mock import Mock

import kr_public as kr
import watch_case
from test_dart import NOW, ROW, accounts, listing

SYMBOL = "123456.KQ"
CORP = "00120000"
ENTRY = dict(ROW, stock_code=SYMBOL[:6], corp_code=CORP, corp_cls="K")


def archive(rows, *, name="CORPCODE.xml", prefix="", extra=False):
    raw = "".join(f"<list><corp_code>{k}</corp_code><stock_code> {v} </stock_code></list>" for k, v in rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        out.writestr(name, prefix + "<result>" + raw + "</result>")
        if extra:
            out.writestr("extra.xml", "ignored")
    return buf.getvalue()


def fetch(url, params):
    if url.endswith("fnlttSinglAcnt.json"):
        full = accounts()
        for x in full["list"]:
            x.update(ENTRY)
        return full
    if params.get("pblntf_ty") == "B":
        return {"status": "013"}
    return listing(ENTRY)


class WatchDomestic(unittest.TestCase):
    def setUp(self):
        self.directory = Mock(return_value={SYMBOL: CORP})
        self.get = Mock(side_effect=fetch)

    def update(self, previous=None, key="TEST_ONLY", elapsed=0, symbols=(SYMBOL,), start=None):
        data = dict(watchlist=dict(kr=[dict(ticker=t) for t in symbols]), errors=[])
        if start:
            data["watchResearch"] = dict(items={SYMBOL: dict(started=start)})
        kr.update_dart(data, previous or {}, NOW + dt.timedelta(hours=elapsed), key, self.get, self.directory)
        self.assertNotIn("TEST_ONLY", json.dumps(data))
        return data

    def test_stock_code_must_be_unique(self):
        sample = [(CORP, "123456"), ("00111111", ""), ("00001111", "222222")]
        self.assertEqual(kr.directory_codes(archive(sample), [SYMBOL]), {SYMBOL: CORP})
        self.assertEqual(kr.directory_codes(archive(sample + [("00001113", "123456")]), [SYMBOL]), {})
        for options in [{"prefix": "<!DOCTYPE result>"}, {"name": "../CORPCODE.xml"}, {"extra": True}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                kr.directory_codes(archive(sample, **options), [SYMBOL])

    def test_code_must_match_market_and_receipt(self):
        for row in [
            dict(ENTRY, corp_cls="Y"),
            dict(ENTRY, corp_code="00001111"),
            dict(ENTRY, stock_code="123451"),
        ]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                kr.filings(listing(row), SYMBOL, NOW.date() - dt.timedelta(days=30), NOW.date(), CORP)
        first = self.update()
        info = first["dart"][SYMBOL]
        self.assertFalse(first["errors"])
        self.assertEqual(info["corp"], CORP)
        self.assertEqual(info["annual"]["rows"][0]["sales"], 1234)
        self.assertEqual(self.update(first, elapsed=5), first)
        self.assertEqual(self.directory.call_count, 1)
        self.assertEqual(self.get.call_count, 3)
        view = watch_case.domestic(dict(market="kr"), info, NOW + dt.timedelta(hours=1))
        self.assertIn(ENTRY["rcept_no"], view["filings"][0]["url"])
        self.assertFalse(watch_case.domestic(dict(market="kr"), info, NOW + dt.timedelta(days=15)))
        self.assertFalse(watch_case.domestic(dict(market="kr"), info, NOW - dt.timedelta(hours=1)))

    def test_no_credentials_never_calls_api_or_exposes_exception(self):
        for key in ["", None, "TEST_ONLY?abc"]:
            self.assertNotIn("dart", self.update(key=key))
        self.get.assert_not_called()
        self.directory.assert_not_called()
        self.directory.side_effect = ValueError("TEST_ONLY")
        first = self.update()
        self.assertTrue(first["errors"])
        self.assertNotIn("dart", self.update(first, elapsed=2))
        self.assertEqual(self.directory.call_count, 1)
        self.update(first, elapsed=3)
        self.assertEqual(self.directory.call_count, 2)

    def test_no_prior_data_for_changed_identifier_or_new_registration(self):
        first = self.update(start="a")
        self.get.side_effect = ValueError("TEST_ONLY")
        self.assertNotIn("annual", self.update(first, start="b")["dart"][SYMBOL])
        self.directory.return_value = {SYMBOL: "00001000"}
        self.assertNotIn("annual", self.update(first, start="a", elapsed=25)["dart"][SYMBOL])
        self.assertTrue(self.update(first, start="a", key="")["dart"][SYMBOL]["stale"])
        self.assertEqual(
            self.update(first, start="a", elapsed=8)["dart"][SYMBOL]["annual"], first["dart"][SYMBOL]["annual"]
        )

    def test_incomplete_annual_still_shows_ipo_report(self):
        self.get.side_effect = lambda *args: listing(dict(ENTRY, report_nm="분기보고서 (2024.09)"))
        result = self.update()["dart"][SYMBOL]
        self.assertIsNone(result["annual"])
        self.assertEqual(result["periodic"][0]["receipt"], ENTRY["rcept_no"])

    def test_failed_requests_do_not_starve_later_registrations(self):
        symbols = [f"10000{i}.KS" for i in range(7)]
        self.directory.return_value = {s: f"0000000{i}" for i, s in enumerate(symbols)}
        self.get.side_effect = ValueError("TEST_ONLY")
        first = self.update(symbols=symbols)
        self.assertEqual(list(first["dart"]), symbols[:4])
        next_run = self.update(first, elapsed=1, symbols=symbols)
        self.assertEqual(list(next_run["dart"])[:3], symbols[4:])
        self.assertEqual(self.get.call_count, 8)
        self.assertEqual(len(self.update(next_run, key=None, symbols=symbols)["dart"]), 7)
        self.assertEqual(self.get.call_count, 8)


class DomesticYears(unittest.TestCase):
    def test_krw_years_have_separate_dates_and_expense_signs(self):
        from types import SimpleNamespace

        import fetch_data as fetch
        import pandas as pd
        import watch_numbers

        periods = [pd.Timestamp(f"{y}-12-31") for y in range(2022, 2026)]

        def table(rows):
            return pd.DataFrame(rows, index=periods).T

        income = table({"Total Revenue": [10, 20, 30, 40], "Operating Income": [1, 2, 3, 4]})
        cash = table(
            {
                "Operating Cash Flow": [2, 3, 4, 5],
                "Capital Expenditure": [-1, -2, -1, -1],
                "Repurchase Of Capital Stock": [-2, -3, -4, -5],
                "Cash Dividends Paid": [-2, 1, -2, -2],
            }
        )
        today = NOW.date()
        fund = dict(fetched=str(today), currency="KRW", quarters=[dict(date="2024-12-31", revenue=10)])
        fetch.domestic_years(SimpleNamespace(income_stmt=income, cashflow=cash), fund, {}, today)
        self.assertEqual(len(fund["annual"]), 3)
        self.assertEqual(fund["annual"][-1]["date"], "2024-12-31")
        self.assertNotIn("dividends", fund["annual"][1])
        result = watch_numbers.financials(dict(ticker=SYMBOL, market="kr"), dict(fund=fund), {}, None, today)
        self.assertEqual(result["yearKind"], "yahoo")
        self.assertEqual(result["capital"]["fcf"], 5)
        self.assertEqual(result["capital"]["buyback"], 9)
        self.assertNotIn("remaining", result["capital"])
        later = {}
        fetch.domestic_years(None, later, fund, today + dt.timedelta(days=6))
        self.assertEqual(later["annualFetched"], str(today))
        self.assertEqual(later["annual"], fund["annual"])
