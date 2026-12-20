import datetime as dt
import unittest
from unittest.mock import Mock, patch

import requests

import etf_flows as etf

DAY = dt.date(2026, 6, 29)
CIK, SERIES = etf.FUNDS["LIT"]
REGULAR = "0002048251-26-005515"
AMENDED = "0002048251-26-005686"


def feed(amendment=False):
    def entry(acc, form, hour):
        return f"""<entry><content><accession-number>{acc}</accession-number>
            <filing-date>2026-06-29</filing-date><filing-type>{form}</filing-type></content>
            <updated>2026-06-29T{hour}:00:00-04:00</updated></entry>"""
    return f"""<feed xmlns="http://www.w3.org/2005/Atom">
        <company-info><cik>{CIK}</cik></company-info>{entry(REGULAR, 'NPORT-P', 10)}
        {entry(AMENDED, 'NPORT-P/A', 17) if amendment else ''}</feed>""".encode()


def filing(amendment=False):
    link = f"<accessionNumber>{REGULAR}</accessionNumber>" if amendment else ""
    return f"""<edgarSubmission xmlns="http://www.sec.gov/edgar/nport">
        <headerData><submissionType>NPORT-P{'/A' if amendment else ''}</submissionType>
        <isConfidential>false</isConfidential>{link}</headerData>
        <formData><genInfo><regCik>{CIK}</regCik><seriesId>{SERIES}</seriesId>
        <repPdDate>2026-01-31</repPdDate><repPdEnd>2026-10-31</repPdEnd></genInfo>
        <fundInfo><mon1Flow sales="30.336" redemption="80" reinvestment="2"/>
        <mon2Flow sales="20.336" redemption="0" reinvestment="12"/>
        <mon3Flow sales="0.006" redemption="1" reinvestment="0"/>
        </fundInfo></formData></edgarSubmission>""".encode()


class EtfFlowsTest(unittest.TestCase):
    def test_date_and_net_sum_before_rounding(self):
        row = etf.collect("LIT", None, DAY, Mock(side_effect=[feed(), filing()]))
        self.assertEqual((row["start"], row["end"]), ("2025-11-01", "2026-01-31"))
        self.assertEqual((row["sales"], row["redemption"], row["reinvestment"], row["net"]),
                         (50.68, 81, 14, -30.32))
        self.assertIn(REGULAR, row["url"])
        get = Mock(return_value=feed())
        self.assertEqual(etf.collect("LIT", row, DAY, get)["net"], -30.32)
        get.assert_called_once_with(etf.browse(SERIES))

    def test_corrected_report_before_original_in_same_day_feed(self):
        row = etf.collect("LIT", None, DAY, Mock(side_effect=[feed(True), filing(True)]))
        self.assertEqual(row["acc"], AMENDED)
        self.assertEqual(row["original"], REGULAR)
        prior = filing(True).replace(REGULAR.encode(), b"0002048251-26-000001")
        row = etf.collect("LIT", None, DAY, Mock(side_effect=[feed(True), prior, filing()]))
        self.assertEqual(row["acc"], REGULAR)

    def test_foreign_series_private_invalid_and_incomplete_reports_are_not_zero(self):
        for a, b in [(b"mon3Flow", b"x"), (b"false", b"true"), (CIK.encode(), b"0000000000"),
                     (SERIES.encode(), b"S000000123"), (b"30.336", b"NaN"), (b"30.336", b"-1"),
                     (b"2026-01-31", b"2026-01-30"), (b"2026-01-31", b"2026-10-31"),
                     (b'reinvestment="2"', b"")]:
            with self.subTest(field=a), self.assertRaises(ValueError):
                etf.collect("LIT", None, DAY, Mock(side_effect=[feed(), filing().replace(a, b)]))
        with self.assertRaises(ValueError):
            etf.latest(feed(), CIK, DAY - dt.timedelta(days=1))
        with self.assertRaises(ValueError):
            etf.latest(feed(), "0000000000", DAY)

    def test_budget_and_access_denial_stop_requests_and_preserve_checked_date(self):
        previous = etf.collect("LIT", None, DAY, Mock(side_effect=[feed(), filing()]))
        previous["checked"] = DAY.isoformat()
        for status in (403, 429):
            response = requests.Response()
            response.status_code = status
            get = Mock(side_effect=requests.HTTPError(response=response))
            warn = Mock()
            next_day = DAY + dt.timedelta(days=1)
            result = etf.update({"etfFlows":{"rows":[previous]}}, next_day, warn, get)
            self.assertEqual(result["rows"], [{**previous, "stale":True}])
            self.assertEqual(etf.update({"etfFlows":result}, next_day, warn, get), result)
            get.assert_called_once()
            warn.assert_called_once()
        with patch("etf_flows.time.monotonic", side_effect=[0, 16]):
            get = Mock()
            self.assertEqual(etf.update({}, DAY, Mock(), get)["rows"], [])
            get.assert_not_called()
