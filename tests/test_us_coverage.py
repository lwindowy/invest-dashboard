import datetime as dt
import json
import unittest
from pathlib import Path

import us_coverage as us
from weekly_audit import observation_coverage


def filing(number, cik, day="20210901", form="10-Q", role="filer"):
    return (f"0000000001-21-{number:06d}", form, day, role, cik)


def exit_row(cik="1", ticker="ABC"):
    return dict(cik=cik, symbol=ticker, form25_type="25-NSE", form25_date="2021-11-03",
                form25_url="https://www.sec.gov/Archives/edgar/data/1/000000000121000002/")


def snapshot(*rows):
    return dict(fields=["cik", "ticker", "exchange"], data=list(rows))


class CoverageTests(unittest.TestCase):
    def test_joint_and_repeated_filings_and_partial_years(self):
        rows = [filing(1, 1), filing(1, "0000000002"), filing(1, "1"),
                filing(2, 1, "20221103"), filing(3, 3, "20161213"),
                filing(4, 4, "20261001"), filing(5, 5, form="10-Q/A"), filing(6, None),
                filing(1, "bad CI"), filing(1, 0)]
        result = us.report(rows, snapshot(), snapshot((1, "A", "NYSE"), (1, "B", "Nasdaq"),
                                               (2, "C", "OTC")), [])
        self.assertEqual(result["total"], dict(issuers=2, matched=1, other=1, missing=0, laterNotice=0))
        self.assertEqual(result["years"]["2021"]["issuers"], 2)
        self.assertEqual(result["years"]["2022"]["issuers"], 1)
        self.assertEqual(result["snapshotIssuers"], 1)
        self.assertEqual((result["documents"], result["unlinked"], result["partial"]), (3, 1, 1))

    def test_two_lists_track_ciks_separately_from_symbols_and_security_classes(self):
        old = snapshot((1, "A", "NYSE"), (1, "B", "NYSE"), (2, "C", "Nasdaq"),
                       (3, "D", "Nasdaq"), (4, "E", "CBOE"), (5, "F", "OTC"))
        current = snapshot((1, "B", "NYSE"), (2, "A", "NYSE"), (3, "D", None),
                           (5, "C", "TXSE"), (6, "C", "Nasdaq"))
        rows = [filing(1, 3, "20241203", "25"), filing(2, 4, "20241204", "25"),
                filing(3, 3, "20261001", "25"), filing(4, 5, "20251201", "25")]
        x = us.report(rows, old, current, [])["listings"]
        self.assertEqual(x, dict(archived="2024-12-03", issuers=4, matched=2, other=1,
                                 missing=1, laterNotice=1, added=2, changedSymbols=1, changedIssuers=2))

    def test_missing_archive_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "Missing 2016 entities"):
            us.archive_parts(Path(__file__).parent)


    def test_exchange_is_not_the_issuer(self):
        rows = [filing(1, 1), filing(3, 3),
                filing(2, 1, "20211103", "25-NSE", "subject-company"),
                filing(2, 3, "20211103", "25-NSE", "filed-by")]
        result = us.report(rows, snapshot(), snapshot((99, "ABC", "Nasdaq")), [exit_row()])
        self.assertEqual(result["total"]["laterNotice"], 1)
        exits = result["exits"]
        self.assertEqual(exits["verified"], 1)
        self.assertEqual(exits["absentIssuer"], 1)
        self.assertEqual(exits["reused"][0]["current"], [99])

    def test_last_filing_precedes_notice_and_amendment_is_not_a_new_event(self):
        rows = [filing(1, 1), filing(2, 1, "20211103", "25"),
                filing(3, 1, "20221103"), filing(4, 1, "20230103", "25/A"),
                filing(5, 2), filing(6, 2, "20210901", "25")]
        result = us.report(rows, snapshot(), snapshot(), [])
        self.assertEqual(result["total"]["laterNotice"], 0)
        self.assertEqual(result["years"]["2021"]["laterNotice"], 1)
        self.assertEqual(result["years"]["2022"]["laterNotice"], 0)

    def test_multiple_classes_and_exact_notice_matching(self):
        rows = [filing(2, 1, "20211103", "25-NSE", "subject-company")]
        exits = [exit_row(), exit_row(ticker="NEW"), exit_row(cik=""),
                 dict(exit_row(), form25_date="2021-11-02"), dict(exit_row(), form25_type="25"),
                 dict(exit_row(), form25_url=""), dict(exit_row(), form25_date="2026-10-01"),
                 dict(exit_row(), form25_url=exit_row()["form25_url"].replace("002/", "003/")),
                 exit_row(cik="2")]
        result = us.report(rows, snapshot(), snapshot((1, "NEW", "NYSE")), exits)["exits"]
        self.assertEqual(result, dict(rows=9, noCIK=1, noForm=1, outside=1, unmatched=4,
                                     verified=2, otherSymbol=1, samePair=1, absentIssuer=0, reused=[]))

    def test_approval_gaps_use_only_full_calendar_weeks_and_real_observations(self):
        first = dt.date(2026, 11, 30)
        days = [str(first + dt.timedelta(days=n)) for n in range(8)]
        log = {days[0]: dict(days=days + [days[0]]),
               days[7]: dict(days=[], picks=[dict(seen="2026-12-08")]),
               "2026-12-14": dict(days=["2026-12-07"], incomplete=["2026-12-15"]),
               "2026-12-21": dict(days=["2026-12-21"])}
        self.assertEqual(observation_coverage(log, first - dt.timedelta(days=2), dt.date(2026, 12, 24)),
                         dict(complete=1, partial=1, unknown=1))

    def test_published_counts_reconcile(self):
        data = json.loads((Path(__file__).resolve().parents[1]/"scripts/us_coverage.json").read_text())
        self.assertEqual(list(data["years"]), list(map(str, range(2016, 2027))))
        base = data["listings"]
        self.assertEqual(base["added"] + base["matched"], data["snapshotIssuers"])
        self.assertLessEqual(base["changedSymbols"], base["matched"])
        for period in [base, data["total"], *data["years"].values()]:
            self.assertEqual(period["issuers"], period["matched"] + period["other"] + period["missing"])
            self.assertLessEqual(period["laterNotice"], period["other"] + period["missing"])
        x = data["exits"]
        self.assertEqual(x["verified"], x["absentIssuer"] + x["otherSymbol"] + x["samePair"])
        self.assertEqual(x["rows"], sum(x[k] for k in ("verified", "noCIK", "noForm", "outside", "unmatched")))
