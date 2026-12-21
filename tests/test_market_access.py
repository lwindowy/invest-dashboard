"""Missing listings may explain coverage, never expand the price universe."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from market_publication import sp_reference
from market_refresh import cached_input
from market_sources import parse_manifest, skipped_symbols

DAY = dt.date(2026, 12, 22)


class Coverage(unittest.TestCase):
    def test_alternates_duplicates_and_nonlistings(self):
        directory = {
            "14": {"tickers": ["EX", "EXL", "EX-B", "ODD", "bad", "EX.B", None]},
            "5": {"tickers": ["OLD", "ODD"], "latest_quarter_end": "2026-06-30"},
            "8": {"tickers": ["CHECK"], "latest_quarter_end": "2026-09-30"},
            "6": {"tickers": ["FWD"], "latest_quarter_end": "2027-01-01"},
            "9": {"tickers": ["BAD"], "latest_quarter_end": "2026-02-29"},
            "0": {"tickers": ["ZERO"]},
            "²": {"tickers": ["X"]},
            "12345678901": {"tickers": ["X"]},
        }
        expected = {
            "EXL": ["other", 14, "EX"],
            "EX-B": ["other", 14, "EX"],
            "OLD": ["period", 5, "2026-06-30"],
            "ODD": ["ambiguous"],
            "CHECK": ["filing", 8],
            "FWD": ["period", 6],
            "BAD": ["period", 9],
        }
        rows = {"EX": {"cik": 14, "rank": 1}}
        for keys in (directory, dict(reversed(directory.items()))):
            actual = skipped_symbols(keys, rows, {5: "period", 8: "filing", 6: "period", 9: "period"}, DAY)
            self.assertEqual(actual, expected)
        previous = dict(
            fields=["cik"], rows=rows, accounts="2026-12-22", revision="source", excluded={}, skipped=actual
        )
        self.assertEqual(cached_input(previous)["skipped"], expected)
        self.assertEqual(cached_input(previous)["facts"], {"EX": {"cik": 14}})
        previous.pop("skipped")
        self.assertEqual(cached_input(previous)["skipped"], {})

    def test_partial_directory_fails_closed(self):
        directory = {str(i): {"tickers": []} for i in range(1, 1001)}
        raw = dict(generated_utc="2026-12-20T20:00:00Z", companies=directory)
        self.assertEqual(parse_manifest(raw, DAY)[0], "2026-12-20")
        for item in ({}, {"tickers": "EX"}, {"tickers": [None]}, []):
            directory["1"] = item
            with self.assertRaises(ValueError):
                parse_manifest(raw, DAY)

    def test_date_count_and_unique_codes_and_issuers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "map.json"
            self.assertIsNone(sp_reference(path, DAY))
            path.write_bytes(b'{"universe":')
            self.assertIsNone(sp_reference(path, DAY))
            rows = [dict(t=f"EX-{i}", cik=10000 + i) for i in range(550)]

            def ref(entries, day="2026-12-08"):
                path.write_text(json.dumps(dict(universe=dict(fetched=day, rows=entries))))
                return sp_reference(path, DAY)

            for n in (450, 500, 550):
                self.assertEqual(len(ref(rows[:n])["entries"]), n)
            for malformed in (rows[:449], rows + [{"t": "X", "cik": 42}], None, "invalid"):
                self.assertIsNone(ref(malformed))
            for date in ("2026-12-07", "2026-12-23", "20261218", None, "2026-13-01"):
                self.assertIsNone(ref(rows, date))
            for changes in (
                dict(cik=True),
                dict(cik=10000),
                dict(t="EX-0"),
                dict(t="EX.B"),
                dict(cik="5555"),
                dict(t=None),
            ):
                self.assertIsNone(ref([*rows[:-1], {**rows[-1], **changes}]))
