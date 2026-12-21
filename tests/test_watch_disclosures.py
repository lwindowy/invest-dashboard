import copy
import datetime as dt
from unittest import TestCase
from unittest.mock import patch

import watch_case
import watch_disclosures as details
import watch_evidence
import watch_outlooks as forecasts
from test_watch_sources import ACC, CIK, END, FILED, TODAY, T, event

BASE = "2025-09-30"
EARLY = "2025-11-10"
FORMER = "0001193125-25-234567"
RPO = "RevenueRemainingPerformanceObligation"
URL = event()["url"]
FIRST = "2026-07-20"
OTHER = "0001193125-26-315763"


def record(prior=False, **kw):
    end, filed, acc, v = (BASE, EARLY, FORMER, 80) if prior else (END, FILED, ACC, 90)
    return dict(dict(end=end, filed=filed, acc=acc, form="10-Q", balances={RPO: v}), **kw)


class Balances(TestCase):
    def test_match_period_tag_form_and_accession(self):
        compare = lambda *reports: details.match(list(reports), END, TODAY)
        a, b = record(), record(True)
        self.assertEqual(compare(a, b)["observations"], [[RPO, 90, 80]])
        for other in [
            dict(b, acc=ACC),
            dict(b, form="10-K"),
            dict(b, form="10-Q/A"),
            dict(b, end="2025-09-01"),
            dict(b, filed=FILED),
            dict(b, balances={RPO: 0}),
            dict(b, balances={RPO: None}),
        ]:
            self.assertFalse(compare(a, other), other)
        keys = ["DeferredRevenueCurrent", "ContractWithCustomerLiabilityCurrent"]
        self.assertFalse(compare(dict(a, balances={keys[0]: 12}), dict(b, balances={keys[1]: 13})))
        self.assertFalse(compare(dict(a, balances=dict.fromkeys(keys, 23)), dict(b, balances={keys[0]: 13})))
        self.assertFalse(compare(a, b, b))
        self.assertFalse(compare(dict(a, filed="2027-01-01"), b))

    def test_companyfacts_original_instant_only(self):
        def extract(rows, cik=CIK, unit="USD"):
            data = dict(cik=cik, facts={"us-gaap": {RPO: {"units": {unit: rows}}}})
            return details.from_companyfacts(data, CIK, [{"end": END}], TODAY)

        a = dict(end=END, filed=FILED, accn=ACC, form="10-Q", val=90)
        b = dict(end=BASE, filed=EARLY, accn=FORMER, form="10-Q", val=80)
        self.assertEqual(extract([a, b, a, dict(a, end=BASE, val=79)])["observations"], [[RPO, 90, 80]])
        self.assertFalse(extract([a, b, dict(a, val=91)]))
        self.assertFalse(extract([a, b], CIK + 1))
        self.assertFalse(extract([a, b], unit="EUR"))
        self.assertFalse(extract([dict(a, start="2026-07-01"), b]))
        self.assertFalse(extract([dict(a, filed="2028-01-01"), b]))

    @patch.object(details, "library", return_value={})
    def test_newer_direct_not_promoted_wrong_currency_or_amended(self, library):
        item = dict(ticker=T, cik=CIK)
        pair = dict(details.match([record(), record(True)], END, TODAY), cik=CIK)
        company = dict(cik=CIK, operatingFacts=pair)
        picture = dict(currency="USD", end=END, quarters=[dict(end=END)], document=dict(acc=ACC))

        def get(docs=(), **change):
            return details.comparable(item, company, dict(picture, **change), docs, TODAY)

        a = get()
        self.assertFalse(a["previous"])
        self.assertFalse(a["archive"])
        self.assertEqual(a["rows"][0]["rate"], 12.5)
        self.assertIn(FORMER, a["priorUrl"])
        self.assertFalse(get([dict(end=BASE, form="10-Q/A", acc=OTHER)]))
        self.assertFalse(get(currency="KRW"))
        self.assertFalse(get(document=dict(acc=OTHER)))
        self.assertFalse(get(mismatch=True))
        self.assertTrue(get(waiting=True)["previous"])
        self.assertTrue(get(end="2026-11-30")["previous"])
        company["cik"] = CIK + 1
        self.assertFalse(get())
        library.return_value = {T: pair}
        self.assertTrue(get()["archive"])
        item["cik"] = CIK + 1
        self.assertFalse(get())

    def test_offline_reference_is_documented_and_well_formed(self):
        pairs = details.library()
        self.assertGreater(len(pairs), 200)
        for ticker, r in pairs.items():
            day = dt.date.fromisoformat(r["filed"])
            item = dict(ticker=ticker, cik=r["cik"])
            actual = details.comparable(
                item, {}, dict(end=r["end"], currency="USD", quarters=[{"end": r["end"]}]), [], day
            )
            self.assertEqual(len(actual["rows"]), len(r["observations"]), ticker)


class Outlooks(TestCase):
    def test_exact_period_and_units_and_no_implied_quarter(self):
        def parse(line, calendar=False):
            return forecasts.extract(T, CIK, FIRST, URL, line, calendar)

        line = "For the quarter ending September 30, 2026, the company expects revenue between $1.15 billion and $1.20 billion."
        self.assertEqual(parse(line), [("quarter", [FIRST, END, 1150, 1200, URL])])
        plain = "Q3 2026 Outlook: Revenue of $600 to $630 million"
        self.assertFalse(parse(plain))
        self.assertEqual(parse(plain, True)[0][1][:4], [FIRST, END, 600, 630])
        for wrong in [
            "segment revenue",
            "non-GAAP revenue",
            "adjusted revenue",
            "revenue growth",
            "organic revenue",
        ]:
            self.assertFalse(parse(line.replace("revenue", wrong)))
        for invalid in [
            line.replace("$1.15 billion", "$1.15 million"),
            line.replace("30,", "31,"),
            line.replace("2026", "2025"),
            line.replace("2026", "2027"),
            line.replace("billion", "dollars"),
            line + " " + line.replace("1.15", "1.14"),
            "Forward-Looking Statements " + line,
            "Previously, " + line,
            line.replace("billion.", "billion excluding a subsidiary."),
        ]:
            self.assertFalse(parse(invalid), invalid)
        self.assertFalse(forecasts.extract(T, CIK + 1, FIRST, URL, line))
        self.assertFalse(forecasts.extract(T, CIK, "a", URL, line))

    def test_calendar_period_requires_two_earlier_years_and_no_fiscal_shift(self):
        release = dict(
            date=FIRST, acc=ACC, url=URL, text="Q3 2026 Guidance: Revenue between $400 and $410 million."
        )
        years = [dict(end="2024-12-31"), dict(end="2025-12-31")]
        result = lambda rows: watch_evidence.extract(T, CIK, release, TODAY, rows)["goals"]
        self.assertEqual(result(years)[0]["end"], END)
        self.assertFalse(result(years[:1]))
        self.assertFalse(result([dict(end="2024-01-31"), dict(end="2025-01-31")]))
        self.assertFalse(result([*years, dict(end="2026-01-31", filed="2026-02-20")]))
        self.assertFalse(result([years[0], dict(years[1], filed="2026-10-11")]))

    @patch.object(forecasts, "library", return_value={})
    def test_chain_preserves_first_prioritizes_observed_not_future_or_other_issuer(self, _):
        item = dict(ticker=T, cik=CIK)
        first = dict(kind="quarter", issued=FIRST, end=END, low=100, high=120, url=URL)
        cut = dict(first, issued="2026-09-01", low=85, high=95, url=event(acc=OTHER)["url"])
        for goal in [
            first,
            first,
            cut,
            dict(first, issued="2026-12-29", end="2027-03-31"),
            dict(first, url=event(cik=CIK + 1)["url"]),
        ]:
            forecasts.retain(item, {"release": {"goals": [goal]}}, TODAY)
        forecasts.retain(item, {}, TODAY)
        self.assertEqual(len(item["promises"]), 2)
        self.assertFalse(forecasts.observed(item, "quarter", dt.date(2026, 5, 1)))
        picture = dict(currency="USD", quarters=[dict(end=END, revenue=90_000_000)], years=[], kind="public")
        result = watch_case.track(item, {}, picture, {}, {}, TODAY)["quarter"]
        self.assertTrue(result["mirror"])
        self.assertEqual(result["latest"][0]["state"], "below")
        self.assertEqual(result["summary"]["rescued"], 1)
        self.assertFalse(watch_case.track(item, {}, dict(picture, currency="KRW"), {}, {}, TODAY))
        before = copy.deepcopy(item)
        forecasts.retain(item, {}, dt.date(2032, 1, 1))
        self.assertNotIn("promises", item)
        forecasts.retain(before, {}, TODAY)
        before["conflict"] = True
        forecasts.retain(before, {}, TODAY)
        self.assertNotIn("promises", before)

    def test_sourced_revisions_have_matching_issuer(self):
        t = "NOVT"
        entries = forecasts.library()[t]
        item = dict(ticker=t, cik=entries["cik"])
        self.assertEqual(len(forecasts.observed(item, "year", dt.date(2026, 4, 30))), 1)
        self.assertEqual(len(forecasts.observed(item, "year", TODAY)), 2)
        self.assertFalse(forecasts.observed(dict(item, cik=CIK), "quarter", TODAY))

    def test_numbered_quarter_must_be_a_complete_sequence_and_explicit_date_never_moves(self):
        company = dict(
            annual=[{"end": "2024-12-31"}, {"end": "2025-12-31"}],
            quarterly=[{"end": "2026-04-03"}, {"end": "2026-07-03"}, {"end": "2026-10-02"}],
        )
        by_number = ["fiscal", FIRST, END, 300, 304, URL]
        item = dict(ticker=T, cik=CIK, promises=[by_number, ["quarter", *by_number[1:]]])
        periods = {}
        observed = forecasts.observed(item, "quarter", TODAY, company, periods)
        self.assertEqual([x[1] for x in observed], ["2026-10-02", END])
        self.assertEqual(by_number[2], END)
        self.assertEqual(periods[(FIRST, URL, "2026-10-02")], END)
        self.assertEqual(forecasts.fiscal_end(END, dict(company, annual=[])), END)
        self.assertEqual(forecasts.fiscal_end(END, dict(company, quarterly=company["quarterly"][1:])), END)
        company["quarterly"][-1]["end"] = "2026-10-08"
        self.assertEqual(forecasts.fiscal_end(END, company), END)
