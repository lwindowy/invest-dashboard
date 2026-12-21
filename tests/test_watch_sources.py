import copy
import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import watch_numbers as numbers
import watch_sources as sources
import watchlist

STAMP = dt.datetime.fromisoformat("2026-12-21T17:00:00+09:00")
TODAY = STAMP.date()
T = "ASTS"
CIK = 1780312
END = "2026-09-30"
FILED = "2026-11-09"
ACC = "0001193125-26-453759"
REG = "2026-12-21T07:58:00+00:00"


def event(cik=CIK, acc=ACC, **changes):
    record = dict(
        accession=acc,
        date=FILED,
        form="10-Q",
        items=[],
        period=END,
        url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/report.htm",
    )
    return dict(record, **changes)


def issuer(t=T, cik=CIK, **more):
    return dict(cik=cik, tickers=[t], **more)


def listing(t=T, cik=CIK):
    return issuer(t, cik, events=[event(cik)])


def docs():
    return sources.events(listing(), T, CIK, TODAY)


def statement(t=T, cik=CIK):
    return issuer(
        t,
        cik,
        checks=dict(latest_quarter_end=END, reconciles="ok", revenue="ok"),
        quarterly=[
            dict(
                period_end=END,
                form="10-Q",
                filed=FILED,
                revenue=42_321_000,
                operating_cash_flow=-169_265_000,
                capex=294_981_000,
                cash=2_798_911_000,
            )
        ],
    )


def config(t=T):
    return {"watchlist": {"us": [dict(ticker=t, name=t, addedAt=REG)]}}


def provider(path, deadline):
    if path == "tickers.json":
        return {T: dict(cik=CIK, name="AST SpaceMobile")}
    if path == f"events/{CIK}.json":
        return listing()
    if path == f"companies/{CIK}.json":
        return statement()
    raise AssertionError(path)


class Admission(TestCase):
    def test_registration_survives_quote_outage_and_saves_a_distinct_time(self):
        with (
            TemporaryDirectory() as temp,
            patch.object(watchlist, "ROOT", Path(temp)),
            patch.object(watchlist, "CONFIG", Path(temp) / "config.json"),
            patch.dict("os.environ", ISSUE_TITLE="종목 추가: asts", ISSUE_BODY=""),
            patch("yfinance.Ticker", side_effect=TimeoutError),
            patch("watch_sources.public_file", side_effect=provider),
            patch("builtins.print"),
            patch("watchlist.dt.datetime", wraps=dt.datetime) as clock,
        ):
            clock.now.return_value = STAMP
            watchlist.CONFIG.write_text('{"watchlist":{"us":[],"kr":[]}}')
            with self.assertRaises(SystemExit):
                watchlist.main()
            record = json.loads(watchlist.CONFIG.read_text())["watchlist"]["us"][0]
            self.assertIsNotNone(sources.timestamp(record["addedAt"]))
            self.assertEqual((record["ticker"], record["name"]), (T, "AST SpaceMobile"))

    def test_no_unverified_quote_fallback(self):
        with (
            patch("yfinance.Ticker", side_effect=TimeoutError),
            patch("builtins.print"),
            patch("watch_sources.public_file", side_effect=[provider("tickers.json", 0), listing(cik=9)]),
        ):
            self.assertIsNone(watchlist.lookup(T))


class SourceTests(TestCase):
    def test_public_facts_require_issuer_report_period_and_reconciliation(self):
        ok = statement()
        self.assertEqual(sources.statements(ok, T, CIK, docs(), TODAY)["quarterly"][-1]["fcf"], -464246000)
        for obj in (
            dict(ok, cik=0),
            dict(ok, tickers=["X"]),
            dict(ok, currency="EUR"),
            dict(ok, checks=dict(ok["checks"], reconciles="failed")),
            dict(ok, quarterly=ok["quarterly"] * 2),
            dict(ok, quarterly=[dict(ok["quarterly"][0], filed="2026-11-08")]),
        ):
            with self.assertRaises(ValueError):
                sources.statements(obj, T, CIK, docs(), TODAY)
        for invalid in (
            [],
            [dict(docs()[0], form="10-K")],
            [*docs(), dict(docs()[0], form="10-Q/A")],
            [*docs(), dict(docs()[0], form="8-K", codes=["4.02"])],
            docs() * 2,
        ):
            with self.assertRaises(ValueError):
                sources.statements(ok, T, CIK, invalid, TODAY)

    def test_rejects_outside_or_unmatched_addresses_and_future_events(self):
        for doc in (
            event(url="https://example.org/"),
            event(1),
            event(date="2026-12-22"),
            event(url=event()["url"] + "?go=elsewhere"),
            event(url=event()["url"].replace("report", "../file")),
        ):
            with self.assertRaises(ValueError):
                sources.events(issuer(events=[doc]), T, CIK, TODAY)
        with self.assertRaises(ValueError):
            sources.public_file("../../public", 0)
        with self.assertRaises(TimeoutError):
            sources.public_file("events/123.json", 0)

    def test_direct_requires_columns_identity_and_does_not_guess_dates(self):
        columns = dict(
            filingDate=[FILED],
            form=["8-K"],
            items=["2.02, 5.02"],
            reportDate=[""],
            accessionNumber=[ACC],
            primaryDocument=["doc.htm"],
        )
        data = issuer(cik="0001780312", filings={"recent": columns})
        result = sources.events(data, T, CIK, TODAY, True)
        self.assertEqual(result[0]["codes"], ["2.02", "5.02"])
        self.assertIsNone(result[0]["end"])
        columns["items"].append("4.02")
        with self.assertRaises(ValueError):
            sources.events(data, T, CIK, TODAY, True)

    def test_coherent_fourth_quarter_only(self):
        obj = statement()
        end = "2026-12-31"
        dates = ["2026-03-31", "2026-06-30", END, end]
        obj["quarterly"] = [dict(period_end=d, revenue=11, form="10-Q", filed="2027-02-01") for d in dates]
        obj["quarterly"][-1]["form"] = "10-K (derived from YTD)"
        obj["annual"] = [dict(period_end=end, revenue=44, filed="2027-02-01")]
        obj["checks"]["latest_quarter_end"] = end
        reports = [dict(docs()[0], end=end, date="2027-02-01", form="10-K")]

        def build():
            return sources.statements(obj, T, CIK, reports, dt.date(2027, 2, 1))

        self.assertTrue(build()["quarterly"][-1]["derived"])
        obj["annual"][0]["revenue"] = 45
        with self.assertRaises(ValueError):
            build()


class QueueTests(TestCase):
    def run_at(self, prev=None, hours=0, read=provider, settings=None):
        return sources.collect(
            settings or config(), prev, {}, {}, {}, STAMP + dt.timedelta(hours=hours), read, False
        )

    def test_delist_retry_readd_and_old_data_is_immutable(self):
        first = self.run_at()
        initial = copy.deepcopy(first)
        record = first["items"][T]
        self.assertEqual(sources.timestamp(record["deadline"]) - sources.timestamp(REG), dt.timedelta(hours=24))
        self.assertEqual(first["requests"]["public"], 3)
        self.assertEqual(self.run_at(first, 1)["requests"]["public"], 0)
        outage = self.run_at(first, 12, Mock(side_effect=TimeoutError))
        self.assertEqual(outage["items"][T]["feed"]["issue"], "network")
        self.assertEqual(outage["items"][T]["feed"]["backup"], record["feed"]["backup"])
        self.assertEqual(self.run_at(outage, 12.5)["requests"]["public"], 0)
        recovered = self.run_at(outage, 13)
        self.assertNotIn("issue", recovered["items"][T]["feed"])
        self.assertEqual(self.run_at(recovered, 14, settings={"watchlist": {}})["items"], {})
        changed = config()
        changed["watchlist"]["us"][0]["addedAt"] = sources.iso(STAMP + dt.timedelta(hours=14))
        new = self.run_at(recovered, 14, settings=changed)
        self.assertEqual(new["requests"]["public"], 3)
        self.assertEqual(first, initial)

    def test_identity_conflict_does_not_carry_over_previous_company(self):
        old = self.run_at()
        old["items"][T]["history"] = [1]
        record = sources.seed(
            config()["watchlist"]["us"][0], "us", {}, {}, {T: {"cik": 2}}, old["items"], STAMP
        )
        self.assertNotIn("feed", record)
        self.assertNotIn("history", record)
        result = sources.collect(config(), old, {}, {"companies": {T: dict(cik=4)}}, {T: dict(cik=2)}, STAMP)
        self.assertTrue(result["items"][T]["conflict"])
        self.assertEqual(sum(result["requests"].values()), 0)

    def test_full_queue_bounded_and_prioritizes_new_ticker(self):
        keys = {f"C{n}": dict(cik=1000 + n) for n in range(40)}
        cfg = {"watchlist": {"us": [dict(ticker=t) for t in keys]}}
        cfg["watchlist"]["us"][-1]["addedAt"] = REG

        def many(path, deadline):
            if path == "tickers.json":
                return keys
            cik = int(path.split("/")[-1][:-5])
            return (listing if path.startswith("events") else statement)(f"C{cik - 1000}", cik)

        data = None
        for n in range(10):
            data = self.run_at(data, n / 2, many, cfg)
            self.assertLessEqual(data["requests"]["public"], sources.PUBLIC_LIMIT)
            self.assertIn("backup", data["items"]["C39"]["feed"])
        self.assertEqual(sum(bool(x["feed"].get("backup")) for x in data["items"].values()), 40)

    def test_primary_stop_and_no_escalation_to_public_approval(self):
        with patch("watch_sources.sec.stopped", return_value="HTTP 403"), patch("watch_sources.sec.get") as get:
            data = sources.collect(config(), None, {}, {}, {}, STAMP, provider)
            get.assert_not_called()
            self.assertTrue(data["items"][T]["feed"]["backup"])
            self.assertNotIn("dailyReview", data)
            self.assertEqual(data["requests"]["primary"], 0)


class NumberTests(TestCase):
    def test_only_contiguous_periods_and_known_fields(self):
        def quarter(end, revenue, shares):
            return dict(
                end=end,
                revenue=revenue,
                shares_diluted=shares,
                ocf=-10,
                capex=15,
                op_income=4,
                current_assets=30,
                current_liabilities=20,
                cash=200,
                debt=70,
            )

        rows = [quarter(end, 100, 10) for end in ("2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30")]
        rows.append(quarter(END, 150, 20))

        def build(series):
            return numbers.financial_picture(
                numbers.dated_rows(series, TODAY, "quarter", shares=True), [], TODAY
            )

        result = build(rows)
        last = result["quarters"][-1]
        self.assertEqual((last["growth"], last["dilution"], last["perGrowth"]), (50, 100, -25))
        self.assertEqual((result["ttm"]["fcf"], result["months"], result["currentRatio"]), (-100, 24, 1.5))
        self.assertNotIn("months", build(rows[:-2] + rows[-1:]))
        self.assertNotIn("months", build([*rows[:-1], dict(rows[-1], ocf=None)]))
        self.assertNotIn("growth", build([rows[0], *rows])["quarters"][-1])
        self.assertNotIn(
            "perGrowth",
            numbers.financial_picture(numbers.dated_rows(rows, TODAY, "quarter"), [], TODAY)["quarters"][-1],
        )

    def test_three_year_and_two_share_scales(self):
        rows = [dict(end=str(y) + "-12-31", fcf=5, sbc=2, revenue=300, buyback=1) for y in (2023, 2024, 2025)]
        self.assertEqual(numbers.capital(rows)["fcf"], 15)
        self.assertNotIn("remaining", numbers.capital(rows))
        self.assertEqual(numbers.capital([dict(x, dividends=2) for x in rows])["remaining"], 6)
        self.assertFalse(numbers.capital([rows[0], rows[2], rows[2]]))

    def test_no_cross_source_sums_or_automatic_currency_translation(self):
        mirror = sources.statements(statement(), T, CIK, docs(), TODAY)
        item = dict(ticker=T, cik=CIK, market="us", feed=dict(docs=docs(), backup=mirror))
        orig = dict(cik=CIK, currency="USD", quarterly=[dict(end=END, revenue=55)])

        def picture(company=orig):
            return numbers.financials(item, {}, company, str(TODAY), TODAY)

        self.assertEqual(picture()["kind"], "sec")
        self.assertNotIn("fcf", picture()["quarters"][0])
        self.assertEqual(picture({})["kind"], "public")
        self.assertEqual(picture(dict(orig, currency="AUD"))["blocked"], "currency")
        self.assertEqual(picture(dict(orig, cik=5))["blocked"], "identity")
        item["feed"]["docs"][0]["codes"] = ["4.02"]
        self.assertEqual(picture()["blocked"], "correction")

    def test_foreign_issuer_retains_6k_and_yahoo_quarters(self):
        firm = dict(cik=CIK, currency="USD", quarterly=[], annual=[dict(end="2025-12-31", revenue=60)])
        stock = dict(
            fund=dict(
                currency="USD", fetched=str(TODAY), quarters=[dict(date=END, revenue=20, fcf=-4, capex=-5)]
            )
        )
        sec_firm = dict(cik=CIK, filings=[dict(form="6-K", date=FILED, acc=ACC, url=event()["url"])])
        cached = sources.cached_events(T, CIK, sec_firm, TODAY)
        item = dict(ticker=T, market="us", cik=CIK)
        reader = Mock(side_effect=TimeoutError)
        sources.update(item, firm, STAMP, sources.Budget(reader, False), cached)
        reader.assert_not_called()
        self.assertEqual(item["feed"]["kind"], "retained")
        result = numbers.financials(item, stock, firm, str(TODAY), TODAY)
        self.assertEqual((result["kind"], result["yearKind"]), ("yahoo", "sec"))
        self.assertEqual(result["quarters"][-1]["capex"], 5)
        self.assertNotIn("debt", result["quarters"][-1])
