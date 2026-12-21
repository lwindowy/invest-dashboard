import copy
from unittest import TestCase
from unittest.mock import patch

import watch_case as case
import watch_evidence as evidence
import watch_markets as market
import watch_numbers as numbers
import watch_research as wr
import watch_sectors as sectors
import watch_sources as sources
from test_watch_sources import (
    ACC,
    CIK,
    END,
    FILED,
    REG,
    STAMP,
    TODAY,
    T,
    config,
    docs,
    event,
    provider,
)


class Markets(TestCase):
    def setUp(self):
        self.picture = dict(
            currency="USD", quarters=[{"dilution": 15}], ttm=dict(revenue=500, net_income=25, end=END)
        )
        self.value = dict(currency="USD", market_cap=1000)

    def test_profit_sales_and_dilution_have_different_units(self):
        result = market.cases(self.picture, self.value)
        self.assertEqual((result["method"], result["start"]), ("profit", 40))
        self.assertLess(result["examples"][1]["annual"], 0)
        self.assertEqual(market.project(25, 10, 10, 25)["change"], 0)
        self.assertEqual(market.project(25, 10, 0, 25)["need"], 10)
        self.assertFalse(market.project(25, 10, -100, 25))
        self.picture["ttm"]["net_income"] = -5
        result = market.cases(self.picture, self.value)
        self.assertEqual((result["method"], result["start"]), ("sales", 2))
        self.assertFalse(market.cases(self.picture, self.value, special=True))
        self.assertFalse(market.cases(self.picture, dict(self.value, currency="KRW")))
        for key in ("aged", "mismatch", "blocked", "newer"):
            self.assertFalse(market.cases(dict(self.picture, **{key: True}), self.value))
        self.picture["ttm"].pop("net_income")
        self.assertFalse(market.cases(self.picture, self.value))

    def test_observations_require_real_dates_unique_ticker_same_close(self):
        pool = [
            dict(
                ticker=t,
                industry="Machines",
                price=75,
                asof=str(TODAY),
                market_cap=100,
                fpe=10,
                ps=3,
                fcf_yield=4,
            )
            for t in ("X", "A", "B", "C", "D", "D", "E")
        ]
        pool[-1].update(asof="2026-12-18")
        rows = market.observations(dict(rows=pool, fetched=str(TODAY)), TODAY)
        self.assertNotIn("D", rows)
        self.assertFalse(market.observations(dict(rows=pool, fetched="2026-12-22"), TODAY))
        item = dict(market="us", cik=10)
        self.assertFalse(market.screen_quote("X", rows, item, dict(currency="KRW")))
        self.assertFalse(market.screen_quote("X", rows, dict(market="us"), self.picture))
        stock = market.screen_quote("X", rows, item, self.picture)
        value = numbers.valuation(stock, self.picture, TODAY)
        market.context(value, stock, {}, {}, rows, TODAY, {})
        self.assertEqual(len(value["comparisons"]), 3)
        self.assertEqual(value["comparisons"][0]["peers"], ["A", "B", "C"])
        value = numbers.valuation(stock, self.picture, TODAY)
        market.context(value, stock, {}, {"A": {"cik": 11}, "B": {"cik": 11}}, rows, TODAY, {})
        self.assertNotIn("comparisons", value)

    def test_industry_restrictions_and_stale_value(self):
        stock = dict(
            ticker="X",
            currency="USD",
            price=10,
            asof="2026-12-20",
            fund=dict(fetched=str(TODAY), currency="USD", market_cap=100, forward_per=20),
        )
        value = numbers.valuation(stock, self.picture, TODAY)
        basis = dict(group="칩", median=15, dated=list("ABCD"), peers=list("ABC"))
        row = dict(value=basis, cik=1)
        market.context(value, stock, row, {}, {}, TODAY, {"X": dict(cik=1, asof=stock["asof"], fpe=20)})
        self.assertEqual(value["comparisons"][0]["peers"], list("ABC"))
        self.assertEqual(value["comparisons"][0]["gap"], 33.3)
        value = numbers.valuation(dict(stock, stale=True), self.picture, TODAY)
        market.context(value, stock, row, {}, {}, TODAY, {"X": dict(cik=1, asof=stock["asof"], fpe=20)})
        self.assertNotIn("comparisons", value)
        self.assertFalse(numbers.valuation(stock, dict(self.picture, mismatch=True), TODAY))

    def test_proxy_financials_do_not_mislabel_incomplete_cash(self):
        today = TODAY
        bad = dict(ticker="IREN", market="us", cik=1878848)
        quote = dict(
            fund=dict(fetched=str(today), currency="USD", quarters=[dict(revenue=27, date=END, fcf=30)])
        )
        self.assertFalse(numbers.financials(bad, quote, {}, None, today))
        self.assertTrue(numbers.financials(dict(bad, ticker="Y", cik=CIK), quote, {}, None, today)["quarters"])


class Operating(TestCase):
    def test_bound_forecast_scope_and_ambiguous_values(self):
        def metrics(line):
            return evidence.metrics(CIK, line)

        self.assertEqual(
            metrics("Annual recurring revenue (“ARR”) was $2.5 billion.")[0]["value"], 2_500_000_000
        )
        self.assertEqual(
            metrics("Remaining performance obligations totaled $188 million.")[0]["value"], 188_000_000
        )
        for text in (
            "Current remaining performance obligations were $3.5 billion.",
            "Government remaining performance obligations were $3.5 billion.",
            "Annual recurring revenue was $55 million to $65 million.",
            "Annual recurring revenue was $55 million. Annual recurring revenue was $65 million.",
            "The forecast annual recurring revenue was $50 million.",
            "Forward-Looking Statements. Annual recurring revenue was $55 million.",
            "Total backlog was 18 billion.",
            "Total backlog was $30 thousand.",
            "Optum Insight revenues grew and the revenue backlog was $32.9 billion.",
            "The contract revenue backlog was $32.1 billion.",
        ):
            with self.subTest(text=text):
                self.assertEqual(metrics(text), [])
        self.assertFalse(metrics("Total launch backlog of 98 launches"))
        heading = "Additional Third Quarter 2026 Financial Highlights Revenue backlog 1 was approximately $132.5 billion."
        self.assertFalse(metrics(heading))
        self.assertEqual(evidence.metrics(1769628, heading)[0]["value"], 132_500_000_000)
        self.assertFalse(
            evidence.metrics(
                2488,
                "For the full year 2025, Data Center segment revenue was a record $16.6 billion, up 32% year-over-year.",
            )
        )
        self.assertEqual(evidence.metrics(1819994, "Total launch backlog of 98 launches")[0]["value"], 98)

    def test_release_issuer_primary_file_and_older_material(self):
        x = event()
        body = dict(date=FILED, acc=ACC, url=x["url"], text="Total orders were $3.8 billion.")
        self.assertFalse(evidence.extract(T, CIK + 1, body, TODAY))
        self.assertFalse(evidence.extract(T, CIK, dict(body, date="2027-01-01"), TODAY))
        self.assertFalse(evidence.extract(T, CIK, dict(body, files=[x["url"]]), TODAY))
        body.update(
            files=[x["url"]],
            text="=== report.htm ===\n" + body["text"] + "\n=== slides.htm ===\nTotal orders were $66 billion.",
        )
        record = evidence.extract(T, CIK, body, TODAY)
        self.assertEqual(record["measures"][0]["value"], 3_800_000_000)
        new = dict(docs()[0], form="8-K", codes=["2.02"], date="2026-12-07")
        op = evidence.operating(
            dict(ticker=T, cik=CIK), {}, {}, dict(cik=CIK, release=body), dict(end=END), [new], TODAY
        )
        self.assertTrue(op["release"]["archived"])
        self.assertIn("newRelease", op)
        self.assertNotIn("text", record)

    def test_sec_supplement_is_bounded_and_does_not_request_a_mirror_link(self):
        item = dict(ticker=T, cik=CIK, feed={})
        x = dict(docs()[0], form="8-K", codes=["2.02"])
        budget = sources.Budget(provider, True)
        with (
            patch("watch_sources.sec.stopped", return_value=None),
            patch(
                "research_receipts.release", return_value=(event()["url"], "Total orders were $1.5 billion.")
            ) as get,
        ):
            budget.release(item, {}, [x], TODAY)
            budget.release(item, {}, [x], TODAY)
            get.assert_called_once_with(CIK, ACC)
            self.assertEqual(budget.primary, 2)
            self.assertEqual(item["feed"]["exhibit"]["measures"][0]["value"], 1.5e9)
        with (
            patch("watch_sources.sec.stopped", return_value="HTTP 403"),
            patch("research_receipts.release") as get,
        ):
            budget.release(dict(item, feed={}), {}, [x], TODAY)
            get.assert_not_called()

    def test_drivers_need_reconciled_totals(self):
        item = dict(ticker=T, cik=CIK)
        row = dict(
            sales=11, base=12, end=END, book=dict(drivers=dict(filed=FILED, lines=[dict(now=10, prior=12)]))
        )

        def read():
            return evidence.operating(item, {}, row, {}, dict(end=END), [], TODAY)

        self.assertNotIn("drivers", read())
        row["sales"] = 10
        self.assertIn("drivers", read())
        row["end"] = "2026-06-30"
        self.assertNotIn("drivers", read())


class Business(TestCase):
    def test_sector_without_scan_and_conflict(self):
        self.assertEqual(
            sectors.industry(dict(ticker=T, cik=CIK, market="us"), {}, {}, {}, TODAY)["key"], "satellite"
        )
        for group, key in [
            ("Software - Application", "software"),
            ("Banks - Regional", "finance"),
            ("REIT - Specialty", "reit"),
            ("Biotechnology", "drug"),
            ("Hospital & Medical Service Plans", "finance"),
            ("Electrical Machinery & Equipment", "industrial"),
            ("Aerospace & Defense", "aerospace"),
            ("Medical Care Facilities", "provider"),
            ("Entertainment", "media"),
            ("Business Services", "services"),
            ("Telecom Services", "carrier"),
            ("Oil & Gas Exploration", "petroleum"),
            ("Unknown", "other"),
        ]:
            identity = dict(ticker="NEW", cik=42, market="us")
            self.assertEqual(sectors.classify(identity, dict(industry=group), {}, [])[0], key)
            self.assertEqual(
                sectors.classify(dict(identity, conflict=True), dict(industry=group), {}, [])[0], "other"
            )
        self.assertEqual(len(sectors.PLAYBOOK), 26)
        insurer = dict(ticker="TEST", cik=999, market="us", feed=dict(sic="6324"))
        self.assertEqual(sectors.classify(insurer, dict(industry="Medical Devices"), {}, [])[0], "finance")
        self.assertEqual(sectors.classify(dict(insurer, feed=dict(sic="6798")), {}, {}, [])[0], "reit")

    def test_sources_and_officers_without_speculation(self):
        item = dict(ticker=T, cik=CIK, market="us")
        person = dict(name="A", role="CEO", src=[1])
        p = dict(
            ticker=T,
            updated="2026-10-17",
            management=[person],
            one_liner=dict(text="기업 소개", src=[1]),
            sources=[dict(url=event()["url"], date="2026-09-10")],
        )
        profile, people = case.identity(item, dict(profile=p), docs(), TODAY)
        self.assertEqual(people[0]["name"], "A")
        self.assertTrue(profile["outdated"])
        for url in ("javascript:alert(1)", "https://someone@example.org", event(cik=1)["url"]):
            self.assertFalse(case.issuer_url(url, CIK))
        p["sources"] = [dict(url=event(cik=1)["url"])]
        profile, people = case.identity(item, dict(profile=p), docs(), TODAY)
        self.assertFalse(people)
        self.assertNotIn("business", profile)

    def test_recent_named_news_only_and_earnings_dates(self):
        doc = dict(url="https://example.org/abc", named=True, title="A", title_ko="공시", at=REG)
        rows = [
            doc,
            dict(doc, at="2027-05-01T06:00:00Z", url="https://example.org/d"),
            dict(doc, url="https://example.org/b", named=False),
            dict(doc, dup_of="x", url="https://example.org/c"),
        ]
        stock = dict(news={"items": rows}, fund=dict(fetched=str(TODAY), earnings={"next": "2026-12-27"}))
        self.assertEqual([e["title"] for e in case.articles(stock, STAMP)], ["공시"])
        dates = case.calendar(dict(ticker=T), stock, [], {}, {}, STAMP)
        self.assertEqual(dates[0]["date"], "2026-12-27")
        stock["fund"]["earnings"]["stale"] = True
        self.assertFalse(case.calendar(dict(ticker=T), stock, [], {}, {}, STAMP))

    def test_site_receives_full_case_without_stock_or_scan(self):
        data = dict(generated_at=STAMP.isoformat(), stocks={}, dailyReview={"paused": "SEC"})
        before = copy.deepcopy(data)
        record = wr.build(config(), None, data, {}, {}, read=provider, direct=False)["items"][T]
        self.assertEqual(before, data)
        self.assertIn("firstReport", record)
        self.assertNotIn("firstComplete", record)
        report = record["report"]
        self.assertEqual(report["state"], "partial")
        self.assertEqual(report["industry"]["key"], "satellite")
        self.assertNotIn("score", report)
        self.assertNotIn("url", report["identity"])
        self.assertEqual(report["financial"]["quarters"][0]["fcf"], -464246000)
