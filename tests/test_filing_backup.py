"""Fallbacks must preserve issuer, quarter, source and point-in-time boundaries."""
import copy
import datetime as dt
import unittest
from unittest.mock import Mock, patch

import filing_backup as b

TODAY = dt.date(2026, 12, 21)
PREV = dict(cik=500, end="2026-08-31", t="TEST", acc="0000000500-26-000007", sales=10)
ROWS = {"TEST": PREV}
Q = dict(period_end="2026-11-30", filed="2026-12-18", form="10-Q", revenue=120, operating_income=30)
FUND = dict(fetched=str(TODAY), currency="USD", source="Yahoo Finance", cash=7, debt=8,
            quarters=[dict(date="2025-11-30", revenue=100, op_income=-5),
                      dict(date="2026-11-30", revenue=120, op_income=30, fcf=-40)])


def doc(n, period="2026-11-30", form="10-Q"):
    url = f"https://www.sec.gov/Archives/edgar/data/500/0000000500260000{n:02d}/test.htm"
    return dict(date="2026-12-18", cik=500, tickers=["TEST"], items=["4.01", "9.01"],
                form=form, period=period, url=url)


def events(*docs):
    return dict(generated_utc="2026-12-20T09:00:00Z", days=90,
                rows=list(docs) + [dict(doc(9), tickers=[])] * 1000)


def company():
    return dict(cik=500, tickers=["TEST"], checks=dict(latest_quarter_end=Q["period_end"],
                                                       reconciles="ok", revenue="ok"),
                quarterly=[dict(period_end="2025-11-30", revenue=100, operating_income=20),
                           dict(period_end="2026-08-31", revenue=10), Q.copy()])


def watch(fund=FUND, prev=None, cik=500, end="2026-11-30"):
    data = dict(sec=dict(fetched=str(TODAY), companies={"TEST": dict(cik=cik)}),
                stocks={"TEST": dict(ticker="TEST", market="us", fund=fund)},
                watchlist=dict(us=[dict(ticker="TEST")]))
    stmts = dict(fetched="2026-12-19", companies={"TEST": dict(cik=500, currency="USD",
                 quarterly=[dict(end=end, revenue=120, op_income=28, fcf=-38)])})
    return b.watch(data, stmts, ROWS, prev or {}, TODAY)


class TestBackup(unittest.TestCase):
    def test_independent_sources_and_periods(self):
        snapshot = copy.deepcopy(FUND)
        x = watch()["TEST"]
        self.assertEqual((x["growth"], x["margin"], x["change"]), (20, 25, 30))
        self.assertEqual((x["fcf"], x["official"]["fcf"]), (-40, -38))
        self.assertEqual(x["official"]["different"], ["op", "fcf"])
        self.assertEqual(watch(end="2026-11-24")["TEST"]["official"]["period"], "near")
        self.assertNotIn("different", watch(end="2026-11-22")["TEST"]["official"])
        self.assertNotIn("different", watch(end="2026-12-01")["TEST"]["official"])
        self.assertEqual(FUND, snapshot)
        self.assertFalse(watch(cik=502))
        self.assertFalse(watch(dict(FUND, currency="KRW")))

    def test_ambiguous_baseline_never_makes_growth(self):
        old, latest = FUND["quarters"]
        result = watch(dict(FUND, quarters=[old, dict(old, date="2025-11-29"), latest]))
        self.assertNotIn("growth", result["TEST"])
        self.assertFalse(watch(dict(FUND, quarters=[latest, latest])))
        self.assertFalse(watch(dict(FUND, quarters=[dict(latest, revenue=float("nan"))])))
        self.assertFalse(watch(dict(FUND, quarters=[dict(latest, date="2027-01-31")])))
        self.assertFalse(watch(dict(FUND, fetched="2026-12-22")))

    def test_partial_failure_keeps_dated_cache_only(self):
        cached = watch(dict(FUND, fetched="2026-12-18"))
        keep = watch(dict(FUND, quarters=[]), cached)
        self.assertEqual(keep["TEST"]["fetched"], "2026-12-18")
        self.assertTrue(keep["TEST"]["retained"])
        self.assertFalse(watch({}, {"TEST": dict(cached["TEST"], fetched="2026-11-01")}))
        self.assertFalse(watch({}, {"TEST": dict(cached["TEST"], cik=501)}))
        self.assertFalse(watch({}, cached, cik=501))

    def test_new_filing_validated_without_promoting_a_screen(self):
        docs = events(doc(7, PREV["end"], "10-K"), doc(8), doc(9, form="8-K"))
        before = copy.deepcopy(ROWS)
        read = Mock(side_effect=[docs, company()])
        result = b.refresh({}, ROWS, TODAY, read)
        self.assertEqual(result["records"]["TEST"]["quarter"]["growth"], 20)
        self.assertEqual(result["records"]["TEST"]["events"][0][-1], ["4.01"])
        self.assertEqual(b.refresh(result, ROWS, TODAY, read), result)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(ROWS, before)
        self.assertNotIn("fresh", result)
        self.assertNotIn("current", result)
        self.assertNotIn("status", result)

    def test_wrong_dates_and_mismatched_accession_ignored(self):
        for record in [dict(doc(8), tickers=["OTHER"]), dict(doc(8), cik=400),
                       dict(doc(8), url="https://example.org/anything"), doc(7)]:
            result = b.refresh({}, ROWS, TODAY, Mock(return_value=events(record)))
            self.assertTrue(result["unavailable"])
        record = b.index(events(doc(8)), ROWS, TODAY)["records"]["TEST"]
        for bad in [dict(company(), cik=123), dict(company(), tickers=["YY"]), dict(company(), checks={}),
                    dict(company(), quarterly=[dict(period_end=PREV["end"], revenue=10), dict(Q, filed="2026-12-19")]),
                    dict(company(), quarterly=[dict(period_end=PREV["end"], revenue=11), Q])]:
            self.assertIsNone(b.extract(bad, "TEST", record, PREV))

    def test_amendment_suppresses_amounts(self):
        read = Mock(return_value=events(doc(8), doc(9, form="10-Q/A")))
        record = b.refresh({}, ROWS, TODAY, read)["records"]["TEST"]
        self.assertTrue(record["new"]["amended"])
        self.assertNotIn("quarter", record)
        self.assertEqual(read.call_count, 1)

    def test_nonreliance_holds_even_cached_quarter_and_preserves_link(self):
        old = b.refresh({}, ROWS, TODAY, Mock(side_effect=[events(doc(8)), company()]))
        self.assertIn("quarter", old["records"]["TEST"])
        warning = dict(doc(9, form="8-K"), items=["4.02"])
        read = Mock(return_value=events(doc(8), warning))
        record = b.refresh(old, ROWS, TODAY + dt.timedelta(1), read)["records"]["TEST"]
        self.assertTrue(record["new"]["withdrawal"])
        self.assertEqual(record["events"][0][-1], ["4.02"])
        self.assertNotIn("quarter", record)
        self.assertEqual(read.call_count, 1)

    def test_foreign_currency_substrings_and_future_comparative_do_not_qualify(self):
        record = b.index(events(doc(8)), ROWS, TODAY)["records"]["TEST"]
        different = company()
        different["quarterly"][0]["filed"] = "2026-12-25"
        for data in (dict(company(), currency="KRW"), dict(company(), tickers="OTHERTEST"), different):
            self.assertFalse(b.extract(data, "TEST", record, PREV))

    def test_recovery_and_second_interruption_on_the_same_day(self):
        read = Mock(side_effect=[events(doc(8)), company()])
        first = b.build({}, {}, ROWS, {}, TODAY, True, read)
        healthy = b.build({}, {}, ROWS, first, TODAY, False, read)
        self.assertNotIn("index", healthy)
        self.assertEqual(b.summary(healthy)["reports"], 0)
        again = b.build({}, {}, ROWS, healthy, TODAY, True, read)
        self.assertEqual(again, first)
        self.assertEqual(read.call_count, 2)

    def test_bad_index_keeps_older_date_not_a_success(self):
        old = b.refresh({}, ROWS, TODAY, Mock(side_effect=[events(doc(8)), company()]))
        for response in [{}, events(), dict(events(doc(8)), generated_utc="2026-12-18T04:00:00Z"),
                         dict(events(doc(8)), generated_utc="2099-12-22T04:00:00Z")]:
            response = b.refresh(old, ROWS, TODAY+dt.timedelta(1), Mock(return_value=response))
            self.assertTrue(response["unavailable"])
            self.assertEqual(response["asof"], "2026-12-20")
            self.assertEqual(response["records"], old["records"])
        expired = b.refresh(old, ROWS, TODAY+dt.timedelta(20), Mock(side_effect=TimeoutError()))
        self.assertNotIn("records", expired)

    def test_no_network_if_healthy_and_no_follow_on_block(self):
        read = Mock(side_effect=TimeoutError())
        self.assertNotIn("index", b.build({}, {}, ROWS, {}, TODAY, False, read))
        read.assert_not_called()
        failed = b.refresh({}, ROWS, TODAY, read)
        b.refresh(failed, ROWS, TODAY, read)
        read.assert_called_once()
        with patch("filing_backup.requests.get") as get:
            response = get.return_value.__enter__.return_value
            response.status_code = 403
            with self.assertRaises(ValueError):
                b.download("events_recent.json", b.time.monotonic()+1)
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            with self.assertRaises(ValueError):
                b.download("companies/../../other.json", b.time.monotonic()+1)
            get.assert_called_once()
