import datetime as dt
import unittest
from copy import deepcopy
from unittest.mock import patch

import industry_inputs as inputs
import industry_scan as scan

DAY = dt.date(2026, 12, 20)
END, CLOSE = "2026-09-30", "2026-12-18"


def filings(n=5):
    rows = [dict(t=f"TEST{i}", cik=i + 1, name=f"기업 {i}", end=END, acc=f"{i+1:010d}-26-000100",
                 sales=12000000, base=10000000, growth=20, prior=10, op=1200000, old=900000,
                 tag="Revenues") for i in range(n)]
    universe = dict(quarter="2026Q3", sicQuarter="2026Q3", fetched=str(DAY), rows=rows,
                    sic={str(r["cik"]): "3674" for r in rows})
    mapping = dict(universe=dict(fetched=str(DAY), rows=[dict(r, i="chips") for r in rows]))
    screen = dict(fetched=str(DAY), rows=[
        dict(ticker=r["t"], asof=CLOSE, price=100, fpe=16 if i == 0 else 20, fcf_yield=3)
        for i, r in enumerate(rows)])
    annual = [dict(start=f"{year}-01-01", end=f"{year}-12-31", revenue=500, op_income=100,
                   ocf=100, capex=10, net_income=100) for year in (2023, 2024, 2025)]
    facts = dict(cik=1, acc=rows[0]["acc"], end=END, checked=str(DAY), liabilitiesPct=50, annual=annual,
                 metrics=dict(liquidity=1.2, cash=900000, dilution=1, margin=-2, dilutedChange=1,
                              flows=dict(end=END, cash=900000, sbcPct=7)))
    board = dict(cik=1, eventDate=str(DAY), events=[], proxy=dict(date="2026-04-11", url="https://www.sec.gov"))
    team = dict(cik=1, people=[dict(name="A", role="CEO", url="https://example.org")], date=str(DAY))
    data = dict(generated_at=str(DAY), dailyReview={}, discoveries=[], sectors=[dict(name="칩", pool=["TEST0"])],
                industryCache=dict(teams={"TEST0": team}, governance={"TEST0": board}, facts={"TEST0": facts}))
    return data, universe, mapping, screen


class IndustryScanTests(unittest.TestCase):
    def setUp(self):
        self.d, self.h, self.m, self.s = filings()

    def build(self):
        return scan.build(self.d, self.h, self.m, self.s, DAY)

    def first(self):
        return self.build()["rows"][0]

    def test_thresholds_are_inclusive_without_rewriting_approvals(self):
        original = deepcopy((self.d, self.h, self.m, self.s))
        r = self.first()
        self.assertEqual(r["status"], "research")
        self.assertEqual(r["value"]["peers"], ["TEST1", "TEST2", "TEST3", "TEST4"])
        self.assertTrue(r["value"]["robust"])
        self.assertAlmostEqual(r["value"]["gap"], 20)
        self.assertLess(r["value"]["hurdle"], 0)
        self.assertEqual(original, (self.d, self.h, self.m, self.s))
        self.s["rows"][0]["fpe"] = 16.0001
        self.assertFalse(self.first()["value"]["cheap"])

    def test_incomplete_growth_never_qualifies_and_missing_is_unknown(self):
        self.h["rows"][0]["prior"] = None
        self.assertIsNone(self.first()["growthPass"])
        self.h["rows"][0].update(prior=25, op=1080000)
        self.assertFalse(self.first()["growthPass"])
        self.h["rows"][0].update(op=2e6, base=5e6, growth=140)
        self.assertFalse(self.first()["growthPass"])

    def test_rejects_mixed_dates_stale_and_loss_multiples(self):
        self.s["rows"].pop()
        for change in [dict(asof="2026-12-17"), dict(asof="2027-01-01"), dict(fpe=-1), dict(fpe=None),
                       dict(stale=True), dict(fpe=True), dict(price=0), dict(fpe=float("inf"))]:
            with self.subTest(change=change):
                self.s["rows"][1] = dict(filings()[3]["rows"][1], **change)
                self.assertNotIn("gap", self.first()["value"])
        self.s = filings()[3]
        self.s["rows"][0]["fpe"] = -2
        self.assertNotIn("gap", self.first()["value"])

    def test_sensitive_comparison_requires_another_peer_or_flags_risk(self):
        self.s["rows"][1]["fpe"] = 14
        self.s["rows"][2]["fpe"] = 14
        self.s["rows"][3]["fpe"] = 30
        self.s["rows"][4]["fpe"] = 30
        row = self.first()
        self.assertTrue(row["value"]["cheap"])
        self.assertFalse(row["value"]["robust"])
        self.assertEqual(row["status"], "risk")
        self.s["rows"][1]["fpe"] = None
        self.assertNotIn("robust", self.first()["value"])
        self.assertEqual(self.first()["status"], "incomplete")

    def test_stale_does_not_create_current_research(self):
        self.h["stale"] = True
        self.assertEqual(self.first()["status"], "paused")
        self.assertEqual(self.build()["stats"]["research"], 0)
        self.h.pop("stale")
        self.d["dailyReview"]["paused"] = "SEC"
        self.assertFalse(self.build()["fresh"])
        self.h["fetched"] = "2026-12-10"
        self.assertEqual(self.build()["stats"]["comparable"], 0)

    def test_issuer_ticker_and_filing_checks(self):
        self.m["universe"]["rows"][0]["cik"] = 1234
        self.assertNotIn("TEST0", {x["t"] for x in self.build()["rows"]})
        self.m = filings()[2]
        self.h["rows"][0]["acc"] = "0000000001-26-000101"
        self.assertNotIn("cash", self.first()["financial"])
        self.assertEqual(self.first()["status"], "incomplete")
        self.h["rows"][1]["cik"] = 1
        self.assertEqual(self.build()["stats"]["count"], 3)

    def test_alternate_share_classes_do_not_add_peers(self):
        self.m["universe"]["rows"].append(dict(t="TESTX", cik=2, i="chips"))
        self.s["rows"].append(dict(self.s["rows"][0], ticker="TESTX", fpe=999))
        self.assertEqual(len(self.first()["value"]["peers"]), 4)
        self.assertNotIn("TESTX", self.first()["value"]["peers"])

    def test_drops_misleading_rows(self):
        for change in [dict(end="2026-12-31"), dict(tag="partial"), dict(growth=75), dict(base=0),
                       dict(acc="broken"), dict(sales=-1), dict(end="2025-09-30")]:
            self.h["rows"][0] = dict(filings()[1]["rows"][0], **change)
            self.assertEqual(self.build()["stats"]["excluded"], 1)

    def test_metric_vetoes_and_no_missing_as_zero(self):
        facts = self.d["industryCache"]["facts"]["TEST0"]
        original = facts["metrics"]
        for k, value in (("cash", -1), ("dilution", 11), ("dilutedChange", 15), ("margin", -3),
                         ("liquidity", 1.1), ("flows", dict(end=END, cash=900000, sbcPct=16))):
            facts["metrics"] = dict(original, **{k: value})
            self.assertEqual(self.first()["status"], "risk", k)
        facts["metrics"] = dict(original, cash=None)
        self.assertEqual(self.first()["status"], "incomplete")
        self.assertNotIn("cash", self.first()["financial"])
        facts.update(metrics=original, liabilitiesPct=83)
        self.assertEqual(self.first()["status"], "risk")
        facts.update(liabilitiesPct=50)
        self.s["rows"][0]["fcf_yield"] = 2
        self.assertEqual(self.first()["status"], "risk")

    def test_three_year_cash_record_is_not_inferred_from_one_good_quarter(self):
        records = self.d["industryCache"]["facts"]["TEST0"]["annual"]
        records[1]["ocf"] = 0
        self.assertEqual(self.first()["status"], "risk")
        records[0]["capex"] = 120
        self.assertEqual(self.first()["track"]["positiveYears"], 1)
        records[1]["start"] = "2024-01-02"
        self.assertNotIn("track", self.first())
        self.assertEqual(self.first()["status"], "incomplete")

    def test_management_evidence_changes_disposition(self):
        c = self.d["industryCache"]
        c["teams"]["TEST0"]["cik"] = 4
        self.assertEqual(self.first()["status"], "incomplete")
        c["teams"]["TEST0"]["cik"] = 1
        gov = c["governance"]["TEST0"]
        gov["events"] = [dict(items=["주주총회 결과"], codes=["5.07"])]
        self.assertEqual(self.first()["status"], "research")
        check = self.first()
        check["book"] = {"events": [dict(codes=["5.07"], names=["주주총회 표결 결과"])]}
        self.assertEqual(scan.evaluate(check, self.build()["quotes"]["TEST0"], DAY)[0], "research")
        gov["events"] = [dict(items=["임원·이사 변동"])]
        self.assertEqual(self.first()["status"], "incomplete")
        for label in ("채무 발생", "미등록 증권 판매"):
            gov["events"] = [dict(items=[label])]
            self.assertEqual(self.first()["status"], "incomplete")
        gov["events"] = [dict(items=["재무제표 정정"])]
        self.assertEqual(self.first()["status"], "risk")
        gov.update(events=[], eventDate="2026-12-12")
        self.assertEqual(self.first()["status"], "incomplete")

    def test_sec_classification_and_financials_need_other_methods(self):
        self.h["sic"]["1"] = "6021"
        self.assertEqual(self.first()["status"], "special")
        self.h["sic"]["1"] = "3674"
        self.m = {}
        self.assertEqual(self.first()["status"], "incomplete")
        self.h["sicQuarter"] = "2026Q2"
        self.assertEqual(self.first()["industry"], "업종 미확인")

    def test_quarter_multiple_is_not_annualized_and_never_substitutes_for_pe(self):
        self.s = {}
        self.h["rows"].pop()
        self.m.update(asof=CLOSE, rows=[], closes={}, shares={})
        for r in self.h["rows"]:
            t = r["t"]
            cap = 12000000 if t == "TEST0" else 24000000
            self.m["rows"].append([t, t, "IT", "chips", cap])
            self.m["closes"][t] = dict(cik=r["cik"], asof=CLOSE, price=10)
            self.m["shares"][t] = dict(v=cap / 10, fetched=str(DAY))
        row = self.first()
        self.assertEqual(row["quarterValue"]["multiple"], 1)
        self.assertEqual(row["quarterValue"]["gap"], 50)
        self.assertNotIn("cheap", row["value"])
        self.assertEqual(self.build()["stats"]["both"], 0)
        self.m["closes"]["TEST1"]["cik"] = 4
        self.assertNotIn("quarterValue", self.first())
        self.m["closes"]["TEST1"]["cik"] = 2
        self.m["shares"]["TEST1"]["v"] *= 3
        self.assertNotIn("quarterValue", self.first())


class InputTests(unittest.TestCase):
    def setUp(self):
        self.d, self.h, self.m, self.s = filings()
        self.row = self.h["rows"][0]

    def test_all_balance_values_are_issuer_document_and_instant_specific(self):
        def tag(n):
            return {"units": {"USD": [dict(end=END, accn=self.row["acc"], val=n),
                                      dict(end=END, accn="older", val=77)]}}
        gaap = dict(Assets=tag(500), Liabilities=tag(250), StockholdersEquity=tag(250))
        facts = dict(cik=1, facts={"us-gaap": gaap})
        self.assertEqual(inputs.facts_for(self.row, facts, DAY)["liabilitiesPct"], 50)
        gaap["Liabilities"]["units"]["USD"].append(dict(end=END, accn=self.row["acc"], val=220))
        self.assertIsNone(inputs.facts_for(self.row, facts, DAY)["liabilitiesPct"])
        facts["cik"] = 2
        with self.assertRaises(ValueError):
            inputs.facts_for(self.row, facts, DAY)

    def test_annual_extraction_respects_filing_dates_ambiguity_and_fiscal_period(self):
        rows = [dict(form="10-K", filed="2026-02-01", accn=self.row["acc"],
                     start="2025-01-01", end="2025-12-31", val=100)]
        gaap = {"Revenues": {"units": {"USD": rows}}}
        rows.append(dict(rows[0], filed="2027-01-01", val=999))
        rows.append(dict(rows[0], start="2025-10-01", val=888))
        self.assertEqual(scan.industry_track.annuals(gaap, "Revenues", DAY)[0]["revenue"], 100)
        rows.append(dict(rows[0], val=80))
        self.assertNotIn("revenue", scan.industry_track.annuals(gaap, "Revenues", DAY)[0])

    def test_8k_and_proxy_identity_and_history(self):
        docs = dict(form=["8-K/A", "DEF 14A"], filingDate=[CLOSE, "2026-02-21"],
                    accessionNumber=[self.row["acc"], "0000000001-26-000004"], items=["4.02, 5.02", ""])
        data = dict(cik="0000000001", tickers=["TEST0"], filings={"recent": docs})
        result = inputs.governance_for(self.row, data, DAY)
        self.assertEqual(result["events"][0]["items"], ["기존 재무제표 신뢰 철회", "임원·이사 변동"])
        self.assertEqual(result["proxy"]["date"], "2026-02-21")
        for change in [dict(cik=3), dict(tickers=["OTHER"])]:
            with self.assertRaises(ValueError):
                inputs.governance_for(self.row, dict(data, **change), DAY)
        docs["items"][0] = ""
        with self.assertRaises(ValueError):
            inputs.governance_for(self.row, data, DAY)
        docs["items"].pop()
        with self.assertRaises(ValueError):
            inputs.governance_for(self.row, data, DAY)

    def test_quote_budget_and_issuer_cache(self):
        d, h, m, _ = filings(14)
        p = scan.context(h, m, DAY)

        class Client:
            stopped, cache = None, {}

            def info(self, symbol):
                return dict(symbol=symbol, currency="USD", regularMarketPrice=200,
                            regularMarketTime=1797627600, forwardPE=20,
                            companyOfficers=[dict(name="Test", title="CEO")])
        first = inputs.expand(d, {}, {}, DAY, p, Client())
        self.assertEqual(first["quoteRequests"], inputs.QUOTE_RUN)
        self.assertEqual(len(first["teams"]), 8)
        second = inputs.expand({}, d, {}, DAY, p, Client())
        self.assertEqual(second["quoteRequests"], 6)
        self.assertEqual(len(second["teams"]), 14)
        self.assertEqual(inputs.expand({}, {"industryCache": second}, {}, DAY, p, Client())["quoteRequests"], 0)

    @patch.object(inputs.sec, "stopped", return_value=None)
    def test_failed_sec_never_counts_as_empty_governance(self, _):
        class Client:
            stopped, cache = True, {}

        def broken(url):
            raise TimeoutError()

        p = scan.context(self.h, self.m, DAY)
        cache = inputs.expand(self.d, {}, self.s, DAY, p, Client(), broken)
        self.assertEqual(cache["secRequests"], 2)
        self.assertEqual(cache["governance"], {})
        self.assertEqual(cache["failures"], 2)
        self.assertEqual(inputs.expand({}, self.d, self.s, DAY, p, Client(), broken)["secRequests"], 0)



    @patch.object(inputs.sec, "stopped", return_value=None)
    def test_full_fresh_response_and_stale_transition(self, _):
        from collections import defaultdict

        rows = defaultdict(lambda: {"units": defaultdict(list)})
        doc = self.row["acc"]
        for tag, val in {"Assets": 500, "Liabilities": 100, "StockholdersEquity": 400,
                         "AssetsCurrent": 200, "LiabilitiesCurrent": 100}.items():
            rows[tag]["units"]["USD"].append(dict(accn=doc, end=END, val=val))
        for year in (2025, 2026):
            for key, val, unit in [("WeightedAverageNumberOfSharesOutstandingBasic", 1000, "shares"),
                                   ("WeightedAverageNumberOfDilutedSharesOutstanding", 1020, "shares"),
                                   ("GrossProfit", 4000000 if year == 2025 else 5000000, "USD")]:
                rows[key]["units"][unit].append(dict(start=f"{year}-07-01", end=f"{year}-09-30", accn=doc, val=val))
        for key, n in [("Revenues", 36000000), ("NetCashProvidedByUsedInOperatingActivities", 10000000),
                       ("PaymentsToAcquirePropertyPlantAndEquipment", 3000000), ("ShareBasedCompensation", 1800000)]:
            rows[key]["units"]["USD"].append(dict(accn=doc, val=n, start="2026-01-01", end=END))
        for year in (2023, 2024, 2025):
            for key, n in [("Revenues", 42000000), ("NetCashProvidedByUsedInOperatingActivities", 8000000),
                           ("PaymentsToAcquirePropertyPlantAndEquipment", 2000000), ("NetIncomeLoss", 7000000)]:
                rows[key]["units"]["USD"].append(dict(accn="0000000001-26-000001", val=n, form="10-K",
                                                       filed="2026-02-01", start=f"{year}-01-01", end=f"{year}-12-31"))
        recent = dict(form=["8-K", "DEF 14A"], filingDate=[CLOSE, "2026-03-11"],
                      accessionNumber=[doc, "0000000001-26-000004"], items=["2.02", ""])

        def response(url):
            if "companyfacts" in url:
                return dict(cik=1, facts={"us-gaap": rows})
            return dict(cik=1, tickers=["TEST0"], filings={"recent": recent})

        class Client:
            cache = {"TEST0": dict(symbol="TEST0", companyOfficers=[dict(name="Officer", title="CEO")])}
            stopped = True

            def info(self, symbol):
                return self.cache[symbol]

        p = scan.context(self.h, self.m, DAY)
        inputs.expand(self.d, {}, self.s, DAY, p, Client(), response)
        result = scan.build(self.d, self.h, self.m, self.s, DAY, p)
        self.assertEqual(result["stats"]["research"], 1, result["rows"][0])
        self.assertEqual(result["rows"][0]["financial"]["sbcPct"], 5)
        self.assertEqual(result["rows"][0]["track"]["positiveYears"], 3)
        self.assertEqual(result["rows"][0]["management"]["people"][0]["role"], "CEO")
        self.assertEqual(self.d["industryCache"]["quoteRequests"], 0)
        self.assertEqual(self.d["discoveries"], [])
        self.h["stale"] = True
        self.assertEqual(scan.build(self.d, self.h, self.m, self.s, DAY, p)["stats"]["research"], 0)



class ObservationTests(unittest.TestCase):
    def setUp(self):
        import industry_history
        self.observe = industry_history.observe
        d, h, m, s = filings()
        self.prepared = scan.context(h, m, DAY)
        self.data = scan.build(d, h, m, s, DAY, self.prepared)
        self.rows = self.prepared[1]
        self.log = self.observe({}, self.data, self.rows, DAY)

    def test_first_observation_is_immutable_and_not_a_pick(self):
        self.assertEqual(len(self.log["samples"]), 5)
        self.assertEqual(sum(r["cheap"] for r in self.log["samples"].values()), 1)
        self.data["quotes"]["TEST0"]["price"] = 77
        updated = self.observe(self.log, self.data, self.rows, DAY)
        self.assertEqual(updated["samples"]["1/2026-09-30"]["price"], 100)
        self.assertEqual(self.log, updated)
        import refresh_check
        updated["samples"].pop("1/2026-09-30")
        with self.assertRaisesRegex(ValueError, "산업별"):
            refresh_check.verify_history(dict(industryHistory=self.log), dict(industryHistory=updated, weeklyAudit={}))

    def test_outcomes_match_issuer_tag_and_fiscal_date_including_zero(self):
        day = dt.date(2027, 12, 20)
        facts = {k: dict(r, acc=f"{r['cik']:010d}-27-000100", end="2027-09-30", sales=0)
                 for k, r in self.rows.items()}
        facts["TEST1"]["tag"] = "Other"
        facts["TEST2"]["end"] = "2027-08-31"
        facts["TEST3"]["acc"] = self.rows["TEST3"]["acc"]
        facts.pop("TEST4")  # No follow-up filing for the fifth company.
        facts["RENAME"] = facts.pop("TEST0")
        report = dict(fresh=True, day=str(day), rows=[])
        log = self.observe(self.log, report, facts, day)
        self.assertEqual(list(log["outcomes"]), ["1/2026-09-30"])
        self.assertIsNone(log["outcomes"]["1/2026-09-30"]["margin"])
        facts["RENAME"]["sales"] = 45000000
        self.assertEqual(self.observe(log, report, facts, day), log)

    def test_no_backfill_during_pause(self):
        self.data["fresh"] = False
        self.assertEqual(self.observe({}, self.data, self.rows, DAY), {})
        self.assertEqual(self.observe(self.log, self.data, self.rows, DAY), self.log)
