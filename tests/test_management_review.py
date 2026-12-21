from datetime import date
from unittest import TestCase
from unittest.mock import patch

import filing_library
import guidance_archive
import management_guidance as parser
import management_review as review


TODAY = date(2026, 12, 21)
ACC = "0001321655-26-000045"
OLD = "0001321655-26-000041"
ROW = dict(t="PLTR", cik=1321655, end="2026-09-30", sales=125e6, acc=ACC)
FIRST = "2026-08-03"
END = ROW["end"]


def source(t="PLTR", acc=ACC):
    return f'https://www.sec.gov/Archives/edgar/data/{parser.ISSUERS[t][0]}/{acc.replace("-", "")}/guide.htm'


def parsed(t, text, issued=FIRST):
    return parser.extract(t, parser.ISSUERS[t][0], issued, source(t), text)


class TemplateTests(TestCase):
    def test_calendar_year_and_fiscal_year_are_distinct(self):
        release = ("Veeva is providing guidance for its fiscal first quarter ending April 30, 2026 as follows: "
                   "•Total revenues between $855 and $858 million. "
                   "Veeva is providing guidance for its fiscal year ending January 31, 2027 as follows: "
                   "•Total revenues between $3,585 and $3,600 million.")
        self.assertEqual([g[1][1] for g in parsed("VEEV", release, "2026-03-04")], ["2026-04-30", "2027-01-31"])
        self.assertEqual(len(parsed("VEEV", release.replace("April 30", "July 31"), "2026-03-04")), 1)
        self.assertEqual(str(parser.fiscal_end("CRDO", 2025, 1)), "2024-08-03")
        self.assertEqual(str(parser.fiscal_end("INTC", 2026, 3)), "2026-09-26")
        self.assertEqual(str(parser.fiscal_end("CSCO", 2027, 1)), "2026-10-24")

    def test_only_exact_currency_scales_and_non_overlapping_periods(self):
        cisco = ("•Q1 FY 2027 Guidance: ◦Revenue: $18.0 billion to $18.2 billion "
                 "•FY 2027 Guidance: ◦Revenue: $72.2 billion to $73.4 billion")
        self.assertEqual([r[1][2:4] for r in parsed("CSCO", cisco)],
                         [[18000, 18200], [72200, 73400]])
        meta = "We expect third quarter 2026 total revenue to be in the range of $61-64 billion."
        self.assertEqual(parsed("META", meta)[0][1][2:4], [61000, 64000])
        self.assertFalse(parsed("META", meta.replace("total revenue", "advertising revenue")))
        vrt = "Third Quarter 2026 Guidance(2)(4) Net sales | $3,650M - $3,850M"
        self.assertEqual(parsed("VRT", vrt)[0][1][2:4], [3650, 3850])
        self.assertFalse(parsed("VRT", vrt.replace("M -", "B -")))
        self.assertFalse(parsed("VRT", vrt.replace("Third Quarter", "Previous Full Year")))

    def test_adjacent_annual_and_quarter_amounts(self):
        text = ("For Q3 2026, we expect: •Revenue of between $2.649 - $2.653 billion. "
                "For full year 2026: •We are raising our revenue guidance to between $8,150 and $8,158 million.")
        self.assertEqual(parsed("PLTR", text), [
            ("quarter", [FIRST, END, 2649, 2653, source()]),
            ("year", [FIRST, "2026-12-31", 8150, 8158, source()])])
        self.assertEqual(len(parsed("PLTR", text+text.replace("2.649", "2.640"))), 1)
        self.assertFalse(parsed("PLTR", text, "2027-01-01"))

    def test_range_must_cover_consolidated_revenue_and_a_single_unit(self):
        text = "For the third quarter of 2026, Rocket Lab expects: • Revenue between $270 million and $290 million."
        self.assertEqual(parsed("RKLB", text)[0][1][2:4], [270, 290])
        for bad in (text.replace("Revenue", "Space Systems revenue"), text.replace("Revenue", "Gross profit"),
                    text.replace("Revenue", "ARR"), text.replace("$270 million", "$0.27 billion"),
                    text.replace("quarter", "month"), text.replace("290", "200"), text.replace("2026", "2027")):
            self.assertFalse(parsed("RKLB", bad))
        for url in (source(), source("RKLB")+"/more", source("RKLB").replace("sec.gov/", "sec.gov.evil/")):
            self.assertFalse(parser.extract("RKLB", 1819994, FIRST, url, text))
        self.assertFalse(parser.extract("PLTR", 1819994, FIRST, source(), text))

    def test_point_plus_minus_52_53_weeks(self):
        nv = ("NVIDIA's outlook for the fourth quarter of fiscal 2027, which includes an additional week, "
              "is as follows: •Revenue is expected to be $130 billion, plus or minus 3%.")
        self.assertEqual(parsed("NVDA", nv, "2026-11-17")[0][1][1:4], ["2027-01-31", 126100, 133900])
        amd = "For the third quarter of 2026, AMD expects revenue to be approximately $13.5 billion, plus or minus $300 million."
        self.assertEqual(parsed("AMD", amd)[0][1][1:4], ["2026-09-26", 13200, 13800])
        sndk = "Business Outlook for Fiscal First Quarter of 2026 Outlook | Revenue ($B) | $2.1 - $2.2"
        self.assertEqual(parsed("SNDK", sndk, "2025-08-06")[0][1][1:4], ["2025-10-03", 2100, 2200])
        self.assertFalse(parsed("SNDK", sndk.replace(" ($B)", ""), "2025-08-06"))

    def test_table_must_match_heading_and_columns(self):
        text = ("guidance for the second quarter and full year fiscal 2026. "
                "Third Quarter Fiscal 2026 Full Year Fiscal 2026 Revenue | $400 to $410 million | $1,500 to $1,600 million")
        self.assertFalse(parsed("MDB", text, "2025-08-27"))
        values = parsed("MDB", text.replace("second", "third"), "2025-08-27")
        self.assertEqual([v[1][1:4] for v in values], [["2025-10-31", 400, 410], ["2026-01-31", 1500, 1600]])

    def test_secondary_slide_must_not_be_attributed_to_the_first_exhibit(self):
        release = dict(url=source(), files=[source(), source().replace("guide", "slide")],
                       text="=== guide.htm ===\nActuals only\n=== slide.htm ===\nFor Q4 2026, we expect: •Revenue")
        self.assertEqual(parser.exhibit_text(release), "=== guide.htm ===\nActuals only")
        self.assertFalse(parser.exhibit_text(dict(release, url=release["files"][1])))

    def test_cached_exhibits_have_exact_period_and_unique_issuer(self):
        self.assertEqual(set(review.HISTORY), {str(cik) for cik, _ in parser.ISSUERS.values()})
        for key, record in review.HISTORY.items():
            t = record["t"]
            self.assertEqual(parser.ISSUERS[t][0], int(key))
            for kind in ("quarter", "year"):
                h = record.get(kind, {})
                periods = set()
                for guide in h.get("guides", []):
                    self.assertTrue(review.valid(guide, kind, date.max), guide)
                    self.assertTrue(review.sec_link(int(key), guide[4]))
                    self.assertNotIn(tuple(guide[:2]), periods)
                    periods.add(tuple(guide[:2]))
                    y = int(guide[1][:4])
                    qs = (4,) if kind == "year" else (1, 2, 3, 4)
                    self.assertIn(guide[1], {str(parser.fiscal_end(t, year, q)) for q in qs for year in (y, y+1)})
                for end, (amount, filed, acc, *nine) in h.get("reported", {}).items():
                    self.assertIn(end, {v[1] for v in periods})
                    self.assertTrue(end <= filed and amount >= 0 and review.ACC.fullmatch(acc))
                    self.assertLessEqual(len(nine), int(kind == "quarter"))


class StatementTests(TestCase):
    def test_rounding_requires_same_context_and_declared_precision(self):
        exact = (452_590_000, "-3", "q")
        def resolved(*values):
            return filing_library.exact_amount([exact, *values])
        self.assertEqual(resolved((452_600_000, "-5", "q")), exact[0])
        for observation in [(452_600_000, "-5", "year"), (452_600_000, "-3", "q"),
                            (452_300_000, "-5", "q"), (452_600_000, "INF", "q")]:
            self.assertIsNone(resolved(observation))

    def test_only_matching_first_nine_and_full_year_can_supply_quarter_four(self):
        end = "2026-12-31"
        last = dict(end=end, filed="2027-02-15", acc=ACC, year=[0, 160, "2026-01-01"])
        nine = dict(end=END, filed="2026-11-01", acc=OLD, nine=[0, 105, "2026-01-01"])
        def quarter(rows):
            return guidance_archive.revenue(rows, "quarter", {end})
        self.assertEqual(quarter([last, nine])[end], [55, last["filed"], ACC, OLD])
        for other in (dict(nine, nine=[1, 105, "2026-01-01"]), dict(nine, nine=[0, 105, "2025-12-31"]),
                      dict(nine, filed="2027-02-20"), dict(nine, end="2026-06-30")):
            self.assertFalse(quarter([last, other]))
        self.assertFalse(quarter([last, nine, nine]))
        self.assertEqual(guidance_archive.revenue([last, nine], "year", {end})[end][0], 160)


class ComparisonTests(TestCase):
    def test_revisions_dont_replace_the_first_range_or_duplicate_a_period(self):
        guides = {"1321655": [
            ["2026-08-11", END, 120, 130, source()],
            [FIRST, END, 130, 140, source()],
            [FIRST, END, 130, 140, source()],
            ["2026-08-08", END, 135, 145, source()],
            ["2026-11-02", "2026-12-31", 131, 141, source()],
            ["2026-04-15", "2026-06-30", 120, 130, source()],
            ["2026-02-01", "2026-03-31", 100, 120],
        ]}
        firm = dict(cik=ROW["cik"], currency="USD", quarterly=[
            dict(end=END, revenue=125e6), dict(end="2026-03-31", revenue=103e6)])
        result = review.execution(ROW, firm, TODAY, guides)
        self.assertEqual(len(result), 4)
        original = result[2]
        self.assertEqual((original["issued"], original["state"]), (FIRST, "below"))
        self.assertEqual([v["delta"] for v in original["revisions"]], [5, -15])
        self.assertEqual(original["revisions"][-1]["state"], "inside")
        self.assertEqual(review.summarize(result),
                         dict(n=1, total=3, above=0, inside=0, below=1, pending=1, missing=1, rescued=1, cuts=1,
                              changed=1, bias=-7.41, mae=7.41, last=END))
        guides["1321655"].append([FIRST, END, 110, 115, source()])
        self.assertNotIn(END, [x["end"] for x in review.execution(ROW, firm, TODAY, guides)])

    def test_annual_not_mixed_with_quarter_and_late_data(self):
        archive = {"1321655": {"t": "PLTR", "year": {"guides": [
            ["2025-02-03", "2025-12-31", 100, 120, source()],
            ["2025-11-03", "2025-12-31", 115, 125, source()]],
            "reported": {"2025-12-31": [125e6, "2026-02-03", OLD]}}}}
        c = dict(cik=ROW["cik"], currency="USD", quarterly=[dict(end="2025-12-31", revenue=32e6)])
        with patch.object(review, "HISTORY", archive):
            pending = review.execution(ROW, c, date(2026, 1, 1), kind="year")[0]
            self.assertEqual(pending["state"], "unknown")
            known = review.execution(ROW, c, TODAY, kind="year")[0]
            self.assertEqual((known["actual"], known["state"], known["revisions"][0]["state"]),
                             (125, "above", "inside"))
            for r, firm in [(dict(ROW, t="OTHER"), c), (dict(ROW, scopeConflict=True), c),
                            (ROW, dict(c, currency="AUD")), (ROW, dict(c, cik=1))]:
                self.assertFalse(review.execution(r, firm, TODAY, kind="year"))

    def test_result_cik_date_and_accession_guards(self):
        receipt = dict(cik=ROW["cik"], acc=ACC, filed="2026-11-02")
        def report(item, saved=None, financials=()):
            return review.reported(ROW, END, "quarter", saved, financials, item, TODAY)
        self.assertEqual(report(receipt)["actual"], 125)
        for bad in (dict(receipt, cik=0), dict(receipt, acc=OLD), dict(receipt, filed="2027-01-01"),
                    dict(receipt, filed="2026-09-01")):
            self.assertFalse(report(bad))
        self.assertTrue(report(receipt, [120e6, receipt["filed"], ACC])["conflict"])
        self.assertTrue(report(receipt, financials=[dict(revenue=120e6)])["conflict"])
        self.assertFalse(report(None, financials=[dict(revenue=120e6, filed="2027-01-01")]))
        self.assertFalse(report(None, financials=[dict(revenue=120e6)]*2))

    def test_fresh_release_is_preserved_across_failures(self):
        release = dict(url=source(), acc=ACC, date="2026-12-20",
                       text="For Q1 2027, we expect: •Revenue of between $100 and $120 million.")
        firm = dict(currency="USD", cik=ROW["cik"], release=release)
        def refresh(prev, **kwargs):
            return review.refresh(prev, dict(fetched=str(TODAY), companies={"PLTR": dict(firm, **kwargs)}), TODAY)
        initial = refresh({})
        self.assertEqual(initial["1321655"]["quarter"][0][1], "2027-03-31")
        self.assertEqual(refresh(initial), initial)
        self.assertEqual(review.refresh(initial, {}, TODAY), initial)
        for changes in (dict(currency="EUR"), dict(cik=1), dict(stale=True), dict(release=dict(release, acc=OLD)),
                        dict(release=dict(release, date="2026-12-22")), dict(release=dict(release, date="broken"))):
            self.assertFalse(refresh({}, **changes))
        self.assertFalse(review.refresh(initial, {}, date(2032, 1, 1)))


class ShareholderTests(TestCase):
    def test_option_expense_is_not_a_cash_payment_and_unknowns_are_not_zero(self):
        years = [dict(end=f"{2024+i}-06-30", fcf=cash, sbc=2, shares_diluted=shares, revenue=sales)
                 for i, (cash, shares, sales) in enumerate([(-10, 10, 40), (0, 12, 60), (30, 20, 100)])]
        def analyze(rows=years, company=None, source_type="watch"):
            return review.owner_outcomes(dict(years=rows, yearsSource=source_type), company or {"splits":[]})
        out = analyze()
        self.assertEqual((out["positive"], out["fcf"], out["afterSbc"], out["expense"]), (1, 20, 14, 3))
        self.assertEqual((out["salesGrowth"], out["sharesGrowth"], out["perShare"]), (150, 100, 25))
        self.assertEqual(out["cashPerShare"], [-1, 0, 1.5])
        self.assertNotIn("buyback", out)
        self.assertNotIn("afterPayout", out)
        self.assertNotIn("perShare", analyze(source_type="annual"))
        self.assertNotIn("perShare", analyze(company={"splits":None}))
        self.assertFalse(analyze(years[1:]))
        self.assertFalse(analyze(years[:2]+[dict(years[-1], end="2027-06-30")]))
        self.assertNotIn("fcf", analyze(years[:2]+[dict(years[-1], fcf=None)]))
        self.assertEqual(analyze([dict(y, dividends=1, buyback=3) for y in years])["afterPayout"], 8)
