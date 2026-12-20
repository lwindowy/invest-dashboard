import datetime as dt
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

import capital_metrics
import daily_review
import research_profiles
import sec


DAY = dt.date(2026, 12, 20)
COMPANY = dict(t="AMD", cik=2488, end="2026-09-26", acc="example", sales=300, base=200, tag="Revenues")
ITEM = dict(ticker="AMD", acc="example", end="2026-09-26", cik=2488)
REPORT = dict(**ITEM, status="정성 검토", metrics={"cash": 45}, scale={"end": ITEM["end"]})


def evidence():
    gaap = {}
    current = ("2025-12-28", "2026-09-26")
    prior = ("2024-12-29", "2025-09-27")
    for k, first, second in ((capital_metrics.OCF, 45, 30), (capital_metrics.CAPEX, 15, 10),
                             ("NetIncomeLoss", 40, 25), ("ShareBasedCompensation", 6, 5),
                             ("Revenues", 600, 500)):
        gaap[k] = {"units": {"USD": [dict(start=a, end=b, val=v, accn="example")
                                    for (a, b), v in ((current, first), (prior, second))]}}
    for k, first, second in (("WeightedAverageNumberOfSharesOutstandingBasic", 100, 90),
                             ("WeightedAverageNumberOfDilutedSharesOutstanding", 110, 105)):
        gaap[k] = {"units": {"shares": [dict(start=a, end=b, val=v, accn="example") for a, b, v in [
            ("2026-06-28", "2026-09-26", first), ("2025-06-29", "2025-09-27", second)]]}}
    return {"cik": 2488, "facts": {"us-gaap": gaap}}


class SupplementalResearch(unittest.TestCase):
    def setUp(self):
        sec.begin_collection()
        self.addCleanup(sec.begin_collection)
        self.universe = dict(fetched=str(DAY), rows=[COMPANY])
        self.review = dict(queue=[ITEM], bySector={"sector": dict(results=[deepcopy(REPORT)])})
        self.data = dict(dailyReview=self.review, discoveries=[], alerts=[])

    def test_matching_fiscal_calendar_and_share_counts(self):
        m = daily_review.metrics(COMPANY, evidence())
        self.assertAlmostEqual(m["dilution"], 100*(100/90-1))
        self.assertAlmostEqual(m["dilutedChange"], 100*(110/105-1))
        self.assertAlmostEqual(m["dilutedPremium"], 10)
        self.assertEqual(m["flows"]["sbcPct"], 1)
        self.assertEqual(m["flows"]["prior"]["fcf"], 20)
        self.assertEqual(m["flows"]["fcf"], 30)
        self.assertEqual(m["flows"]["conversion"], 112.5)

    def test_wrong_quarter_and_conflicting_comparisons_suppressed(self):
        facts = evidence()["facts"]["us-gaap"]
        facts[capital_metrics.CAPEX]["units"]["USD"][1]["accn"] = "other"
        self.assertIsNone(capital_metrics.year_to_date(COMPANY, facts)["prior"]["fcf"])
        ocf = facts[capital_metrics.OCF]["units"]["USD"]
        ocf.append(dict(ocf[1], end="2025-09-28"))
        self.assertNotIn("prior", capital_metrics.year_to_date(COMPANY, facts))
        ocf.pop()
        ocf[1]["start"] = "2025-06-29"
        self.assertNotIn("prior", capital_metrics.year_to_date(COMPANY, facts))

    def test_question_bank_and_matching_prior_filing(self):
        profiles = research_profiles.PROFILES
        self.assertEqual(len(profiles), len({q["cik"] for q in profiles.values()}))
        self.assertEqual(len(profiles), len({q["title"] for q in profiles.values()}))
        for question in profiles.values():
            self.assertTrue(all(question[k] for k in ("title", "topic", "idea", "risk", "next")))
        original = deepcopy(self.data)
        get = Mock(return_value=evidence())
        research_profiles.apply(self.data, self.universe, DAY, get=get)
        found = self.data["issuerResearch"]["AMD"]
        self.assertEqual(found["question"]["cik"], 2488)
        self.assertEqual(found["capital"]["flows"]["fcf"], 30)
        self.assertEqual({k: self.data[k] for k in original}, original)
        research_profiles.apply(self.data, self.universe, DAY, deepcopy(self.data), get)
        get.assert_called_once_with(daily_review.FACTS % 2488)
        self.assertEqual(found, self.data["issuerResearch"]["AMD"])

    def test_no_new_calls_on_pause_or_rejected_identity(self):
        get = Mock(return_value=evidence())
        for change in ({"cik": 1234}, {"end": "2026-06-30"}, {"acc": "wrong"}):
            self.review["queue"] = [dict(ITEM, **change)]
            research_profiles.apply(self.data, self.universe, DAY, get=get)
            self.assertNotIn("AMD", self.data["issuerResearch"])
        self.review.update(queue=[ITEM], paused="stopped")
        research_profiles.apply(self.data, self.universe, DAY, get=get)
        get.assert_not_called()
        self.assertIn("question", self.data["issuerResearch"]["AMD"])
        self.assertNotIn("capital", self.data["issuerResearch"]["AMD"])

    def test_stopped_call_failures_and_different_cash_never_replace_original(self):
        get = Mock(return_value=evidence())
        with patch("sec.stopped", return_value="HTTP 403"):
            research_profiles.apply(self.data, self.universe, DAY, get=get)
        get.assert_not_called()
        self.review["bySector"]["sector"]["results"][0]["metrics"]["cash"] = 3
        research_profiles.apply(self.data, self.universe, DAY, get=get)
        self.assertNotIn("capital", self.data["issuerResearch"]["AMD"])
        research_profiles.apply(self.data, self.universe, DAY, deepcopy(self.data), get)
        get.assert_called_once()


    def test_evidence_requires_original_excerpt_document_and_company(self):
        for symbol, src in research_profiles.EVIDENCE.items():
            with self.subTest(symbol=symbol):
                self.assertEqual(src["cik"], research_profiles.PROFILES[symbol]["cik"])
                self.assertRegex(src["url"], rf"^https://www\.sec\.gov/Archives/edgar/data/{src['cik']}/\d{{18}}/[\w.-]+\.html?$")
                self.assertTrue(src["summary"] and src["text"])
                doc = dict(url=src["url"], filed=src["filed"], checks={src["field"]: src["text"]},
                           evidence=[dict(kind=0, text=src["text"])])
                match = research_profiles.receipt
                self.assertEqual(match(symbol, src["cik"], [{"annual": doc}]), src)
                self.assertIsNone(match(symbol, src["cik"] + 1, [{"annual": doc}]))
                for edits in (dict(checks={}, evidence=[]), dict(filed="2020-01-01"), dict(url="other")):
                    self.assertIsNone(match(symbol, src["cik"], [{"annual": dict(doc, **edits)}]))

    def test_restatement_or_nonstandard_scope_cannot_replace_reviewed_income(self):
        amounts = dict(COMPANY, op=60, old=20)
        ref = dict(REPORT, scale=dict(growth=50, margin=20, before=10, change=10))
        income = research_profiles.income
        self.assertEqual(income(amounts, [ref]), dict(sales=300, base=200, op=60, old=20))
        self.assertNotIn("op", income(dict(amounts, old=40), [ref]))
        self.assertIsNone(income(dict(amounts, sales=350), [ref]))
        self.assertIsNone(income(dict(amounts, tag="partial"), [ref]))

    def test_historical_evidence_survives_a_prolonged_pause_without_qualifying_the_price(self):
        self.review.update(queue=[{"ticker": "AMD", "acc": "example"}], paused="SEC 중단")
        later = DAY + dt.timedelta(days=12)
        research_profiles.apply(self.data, self.universe, later, get=self.fail)
        self.assertIn("income", self.data["issuerResearch"]["AMD"])
        self.assertNotIn("AMD", research_profiles.review_prices.samples(self.data, self.universe, {}, later)[1])

    def test_spending_comparison_requires_same_five_buyers_and_periods(self):
        capex = dict(fetched=str(DAY), source="Yahoo Finance",
                     companies=[dict(ticker=t, quarters={"26.09": 4, "25.09": 3})
                                for t in research_profiles.BUYERS])
        spending = research_profiles.spending
        self.assertEqual(spending(capex, DAY)["period"], "2026-09")
        self.assertIsNone(spending(dict(capex, stale=True), DAY))
        self.assertIsNone(spending(dict(capex, companies=capex["companies"][:-1]), DAY))
        self.assertIsNone(spending(capex, DAY + dt.timedelta(days=8)))
        capex["companies"][0]["quarters"].pop("25.09")
        self.assertIsNone(spending(capex, DAY))
