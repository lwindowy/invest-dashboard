import datetime as dt
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import requests

import daily_review
import fetch_data as fetch
import financials
import hidden
import macro_sources as macro
import sec

DAY = dt.date(2026, 12, 20)


def response(data, status=200):
    res = requests.Response()
    res._content = data if isinstance(data, bytes) else json.dumps(data).encode()
    res.status_code = status
    return res


def treasury_xml(days):
    entries = "".join(
        f"<entry><m:properties><d:NEW_DATE>{date}T00:00:00</d:NEW_DATE>"
        "<d:BC_10YEAR>4.1</d:BC_10YEAR><d:BC_2YEAR>4.45</d:BC_2YEAR>"
        "<d:BC_3MONTH>3.7</d:BC_3MONTH><d:BC_30YEAR m:null='true'/>"
        "</m:properties></entry>" for date in days)
    return f"<feed xmlns:m='urn:m' xmlns:d='urn:d'>{entries}</feed>".encode()


@patch.dict(os.environ, {"FRED_API_KEY": ""})
@patch("time.sleep", lambda *_: None)
class MacroTests(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(today=DAY, fred={}, prev={}, minimum={})
        errors = patch.object(fetch, "errors", [])
        errors.start()
        self.addCleanup(errors.stop)

    @patch("requests.get")
    def test_authenticated_api_and_secret_redaction(self, get):
        secret = "a" * 32
        os.environ["FRED_API_KEY"] = secret
        get.return_value = response({"observations": [
            {"date": "2026-12-15", "value": "0"}, {"date": "2026-12-16", "value": "."},
            {"date": "2026-12-17", "value": "-0.2"}]})
        fetch.fetch_fred_batch(self.ctx, ["T10Y2Y"])
        self.assertEqual(self.ctx["fred"]["T10Y2Y"].tolist(), [0, -.2])
        self.assertEqual(get.call_args.args, (fetch.FRED_API,))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(get.call_args.kwargs["params"]["api_key"], secret)
        res = response({"error_message": "invalid api_key " + secret}, 400)
        res.url = "?api_key=" + secret
        get.side_effect = [res, requests.Timeout("api_key=" + secret)] + [res] * 3
        log = io.StringIO()
        with redirect_stderr(log):
            fetch.fetch_fred_batch(self.ctx, ["A", "B", "C"])
            self.assertEqual(get.call_count, 2)
            fetch.fetch_fred_batch(self.ctx, ["Z"])
        self.assertNotIn(secret, log.getvalue() + json.dumps(fetch.errors))

    @patch("requests.get")
    def test_refusal_and_wrong_or_old_series_not_used(self, get):
        self.ctx.update(config={"series": {"key": {"source": "fred", "id": "A"}}},
                        prev={"series": {"key": {"asof": "2026-12-17"}}})
        get.return_value = response(b"observation_date,A\n2026-11-01,2\n2026-12-01,4")
        fetch.fetch_fred_batch(self.ctx, ["A", "B"])
        self.assertEqual(self.ctx["fred"], {})
        get.reset_mock()
        get.side_effect = requests.exceptions.ProxyError()
        fetch.fetch_fred_batch(self.ctx, ["C", "D"])
        get.assert_called_once()
        self.assertEqual(self.ctx["fred_skipped"], {"C", "D"})

    @patch("requests.get")
    def test_treasury_uses_same_day_no_overwrite_no_mixed_curve(self, get):
        get.side_effect = [response(treasury_xml(["2026-12-18", "2026-12-17"])),
                           response(treasury_xml(["2025-12-15"])),
                           response(treasury_xml(["2024-12-15"]))]
        self.ctx["fred"]["DGS2"] = pd.Series([9., 9.])
        wanted = {"DGS10", "DGS2", "DGS30", "T10Y2Y", "T10Y3M"}
        macro.supplement(self.ctx, wanted, self.fail)
        self.assertEqual(self.ctx["fred"]["DGS2"].tolist(), [9, 9])
        self.assertEqual(self.ctx["fred"]["T10Y2Y"].iloc[-1], -.35)
        self.assertEqual(self.ctx["fred"]["T10Y3M"].iloc[-1], .4)
        self.assertNotIn("DGS30", self.ctx["fred"])
        row = fetch.src_fred({"id": "T10Y2Y"}, self.ctx)
        self.assertEqual((row["source"], row["asof"]), ("미국 재무부", "2026-12-18"))
        self.ctx["config"] = {"curve": {"points": [("2", "DGS2"), ("10", "DGS10")]}}
        with self.assertRaises(IndexError):
            fetch.build_curve(self.ctx)
        for k, v in (("DGS2", 4.45), ("DGS10", 4.1)):
            self.ctx["treasury_curve"][k] = pd.Series(v, index=pd.date_range(end="2026-12-18", periods=260))
        curve = fetch.build_curve(self.ctx)
        self.assertEqual((curve["source"], curve["now"]["values"]), ("미국 재무부", [4.45, 4.1]))
        for days in (["2026-12-21"], ["2026-12-10"]*2, ["2023-12-20"]):
            with self.assertRaises(ValueError):
                macro.yield_table(treasury_xml(days), 2026, DAY)

    @patch("requests.post")
    def test_bls_same_units_one_request_per_slot_and_no_skipped_month(self, post):
        months = [dict(period=d.strftime("M%m"), year=d.strftime("%Y"), value=str(i + 10))
                  for i, d in enumerate(pd.date_range("2024-10-01", "2026-11-01", freq="MS"))]
        payload = [dict(seriesID=code, data=list(reversed(months))) for code in macro.SERIES]
        post.return_value = response(dict(status="REQUEST_SUCCEEDED", Results={"series": payload}))
        self.ctx["minimum"] = {"UNRATE": "2026-12-01"}
        macro.supplement(self.ctx, macro.SERIES.values(), self.fail)
        self.assertNotIn("UNRATE", self.ctx["fred"])
        self.assertEqual(self.ctx["fred"]["PAYEMS"].diff().iloc[-1], 1)
        cached = self.ctx["blsCache"]
        del cached["series"]["PAYEMS"]["2026-10-01"]
        self.ctx.update(prev={"blsCache": cached}, fred={})
        macro.supplement(self.ctx, macro.SERIES.values(), self.fail)
        self.assertNotIn("PAYEMS", self.ctx["fred"])
        self.assertIn("CPIAUCSL", self.ctx["fred"])
        post.assert_called_once()


@patch("time.sleep", lambda *_: None)
class SecRecoveryTests(unittest.TestCase):
    def setUp(self):
        sec.begin_collection()
        self.addCleanup(sec.begin_collection)
        self.config = {"watchlist": {"us": [{"ticker": "TEST", "name": "Test"}]}}
        self.prev = {"sec": {"companies": {"TEST": {"cik": 11}}}}

    @patch.dict(os.environ, {"SEC_CONTACT": "test@example.org"})
    @patch("requests.get")
    def test_verified_submission_used_even_if_later_archive_refused(self, get):
        doc = {"cik": "00011", "tickers": ["TEST"], "name": "Test",
               "filings": {"recent": {"form": ["10-Q"], "filingDate": [str(DAY)]}}}
        get.side_effect = [response(doc), response({}, 403)]
        sec.verify_watch(self.config, self.prev, DAY)
        with self.assertRaises(requests.HTTPError):
            sec.get(sec.ARCHIVE)
        self.assertEqual(sec.directory(["TEST"]), {"TEST": (11, "Test")})
        self.assertEqual(sec.recent(11)[0]["form"], "10-Q")
        self.assertEqual(get.call_count, 2)
        self.assertIn("test@example.org", get.call_args.kwargs["headers"]["User-Agent"])
        self.assertNotIn("test@example.org", sec.stopped())
        with patch.dict(os.environ, {"SEC_CONTACT": "bad\nvalue@test.com"}):
            self.assertEqual(sec.headers()["User-Agent"], sec.AGENT)

    @patch("requests.get")
    def test_reused_symbol_not_confirmed(self, get):
        get.side_effect = [response({"cik": "00011", "tickers": ["OTHER"], "name": "Test",
                                     "filings": {"recent": {"form": ["10-Q"]}}}),
                           response({"key": {"ticker": "TEST", "cik_str": 22, "title": "New"}})]
        sec.verify_watch(self.config, self.prev, DAY)
        self.assertEqual(sec.directory(["TEST"])["TEST"], (22, "New"))

    @patch("requests.get", return_value=response({}, 403))
    def test_partial_day_never_consumes_attempt_or_issues_pick(self, get):
        universe = {"fetched": str(DAY), "rows": [{"cik": 11, "t": "TEST", "acc": "a", "end": "2026-09-30"}]}
        previous = {"dailyReview": {"queue": [{"ticker": "OLD", "acc": "b"}], "date": "2026-12-19"}}
        data = {}
        groups = [{"name": "Test", "firms": [], "pool": ["TEST"], "extra": {}}]
        with patch("daily_review.sector_catalog", return_value=groups), patch("daily_review.expand"):
            self.assertEqual(daily_review.run(data, previous, universe, DAY), [])
        self.assertIn("paused", data["dailyReview"])
        self.assertNotIn("results", data["dailyReview"])
        self.assertEqual(data["dailyReview"]["queue"], previous["dailyReview"]["queue"])
        get.assert_called_once()

    def test_stale_same_day_financials_retried(self):
        old = {"fetched": str(DAY), "v": financials.VERSION,
               "companies": {"TEST": {"stale": True, "cik": 11}}}
        with patch("sec.directory", return_value={"TEST": (11, "Test")}), \
                patch("financials.weekly_prices", return_value={}), patch("financials.yf.Ticker"), \
                patch("financials.statements", return_value={}) as statements:
            updated = financials.build(self.config, old, DAY, self.fail, [])
        statements.assert_called_once()
        self.assertNotIn("stale", updated["companies"]["TEST"])

    def test_local_hidden_cache_is_dated_and_never_promoted_on_failure(self):
        rows = [{"cik": 11, "t": "TEST", "acc": "a", "end": "2026-09-30", "tag": "Revenues"}]
        prior = dict(fetched="2026-12-19", quarter="2026Q3", rows=rows, listed=1,
                     directory={"asof": "2026-12-14", "items": [[11, "Test", "TEST", "NYSE"]]})
        self.assertIsNotNone(hidden.reusable_directory(prior, DAY))
        self.assertIsNone(hidden.reusable_directory(prior, DAY + dt.timedelta(days=1)))
        with tempfile.TemporaryDirectory() as dest, patch("hidden.read") as read, \
                patch("hidden.build", side_effect=TimeoutError):
            path = Path(dest) / "previous.json"
            path.write_text(json.dumps(prior))
            got = hidden.update(Path(dest), DAY, lambda *_: None, True, path)
            self.assertTrue(got["stale"])
            self.assertEqual(got["fetched"], prior["fetched"])
            read.assert_not_called()


class SourceHealthTests(unittest.TestCase):
    def test_last_success_belongs_to_the_source_not_a_replay_or_fallback(self):
        first, later = (f"{DAY}T{hour}:10:00+09:00" for hour in (10, 11))
        ids = {"A", "B"}
        ctx = dict(config={"watchlist": {"us": [{}, {}]}}, today=DAY, fred_client=fetch.FredRequests(),
                   fred_at=first, review_at=first, fred={"A": 1, "B": 2})
        firm = dict(fetched=str(DAY), companies={"A": {}, "B": {"stale": True}})
        universe = dict(fetched=str(DAY), checkedAt=first, rows=[{}, {}])
        fresh = dict(sec=firm, dailyReview=dict(date=str(DAY), results=[dict(status="보류")]))
        prior = fetch.source_health(ctx, fresh, firm, universe, ids)
        self.assertEqual(prior["fred"]["lastCompleteAt"], first)
        self.assertEqual(prior["sec"]["filings"], 1)
        self.assertEqual(prior["sec"]["lastReviewAt"], first)
        ctx.update(prev=dict(fresh, sourceHealth=prior), review_at=later, fred_at=later,
                   alternate={"A": "미국 재무부"})
        partial = fetch.source_health(ctx, fresh, firm, universe, ids)
        self.assertEqual(partial["fred"]["lastReceivedAt"], later)
        self.assertEqual(partial["fred"]["lastCompleteAt"], first)
        self.assertEqual(partial["fred"]["received"], 1)
        self.assertEqual(partial["fred"]["missing"], 0)
        self.assertEqual(partial["sec"]["lastReviewAt"], first)
        ctx["prev"] = fresh
        self.assertIsNone(fetch.source_health(ctx, fresh, firm, universe, ids)["sec"]["lastReviewAt"])
        ctx.update(prev=dict(fresh, sourceHealth=partial), fred={}, alternate={}, today=DAY + dt.timedelta(days=1))
        paused = fetch.source_health(ctx, fresh, firm, dict(universe, stale=True), ids)
        self.assertEqual(paused["fred"]["lastCompleteAt"], first)
        self.assertEqual(paused["fred"]["lastReceivedAt"], later)
        self.assertEqual(paused["fred"]["missing"], 2)
        self.assertFalse(paused["sec"]["current"])
        self.assertEqual(paused["sec"]["financials"], 0)
        self.assertEqual(paused["sec"]["lastReviewAt"], first)
        self.assertEqual(paused["sec"]["lastUniverseAt"], first)
