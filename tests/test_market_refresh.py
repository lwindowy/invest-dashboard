import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import market_refresh as refresh
import market_track as track
from test_market_screen import DAY, group


class ResearchRefresh(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / refresh.FILENAME
        facts, prices = group()
        for t, f in facts.items():
            f.update(acc="0000000020-26-000011", name=t)
        self.accounts = Mock(return_value=dict(day="2026-12-18", facts=facts, revision="a" * 40, excluded={}))
        prices.update(SPY={"price": 750}, QQQ={"price": 550})
        self.prices = Mock(return_value=dict(day=DAY, quotes=prices))
        self.original = self.run_at({}, "2026-12-18T18:01:00-05:00")
        self.meta = self.original["marketResearch"]
        self.assertNotIn("failed", self.meta)
        self.assertTrue(self.path.is_file())

    def run_at(self, prev, when):
        data = {"generated_at": when}
        refresh.publish(data, prev, {}, self.folder, self.path, accounts=self.accounts, prices=self.prices)
        refresh.verify(self.folder, prev, data)
        return data

    def test_thirty_minutes_does_not_rerequest_daily_files(self):
        data = self.run_at(self.original, "2026-12-18T18:31:00-05:00")
        self.assertEqual(self.meta, data["marketResearch"])
        self.assertEqual(self.accounts.call_count, 1)
        self.assertEqual(self.prices.call_count, 1)
        base = refresh.read_cache(self.path, self.meta)
        self.assertEqual(refresh.cached_input(base)["facts"], self.accounts.return_value["facts"])

    def test_partial_download_and_outage_preserve_ledger(self):
        self.prices.side_effect = TimeoutError()
        data = self.run_at(self.original, "2026-12-21T17:50:00-05:00")
        self.assertEqual(self.meta["digest"], data["marketResearch"]["digest"])
        self.assertTrue(data["marketResearch"]["failed"])
        self.path.write_bytes(b'{"version":1}')
        missed = self.run_at(data, "2026-12-21T18:20:00-05:00")
        self.assertNotIn("digest", missed["marketResearch"])
        self.assertEqual(self.meta["ledger"], missed["marketResearch"]["ledger"])
        self.assertTrue(missed["marketResearch"]["failed"])
        self.prices.side_effect = None
        self.prices.return_value["day"] = "2026-12-21"
        self.accounts.return_value["day"] = "2026-12-21"
        ok = self.run_at(missed, "2026-12-21T22:50:00-05:00")
        self.assertNotIn("failed", ok["marketResearch"])
        self.assertEqual(ok["marketResearch"]["asof"], "2026-12-21")

    def test_lag_does_not_change_positions_and_day_cannot_go_back(self):
        data = self.run_at(self.original, "2026-12-21T17:50:00-05:00")
        self.assertTrue(data["marketResearch"]["lag"])
        self.assertEqual(self.meta["ledger"], data["marketResearch"]["ledger"])
        self.prices.return_value["day"] = "2026-12-17"
        missed = self.run_at(data, "2026-12-21T22:00:00-05:00")
        self.assertTrue(missed["marketResearch"]["failed"])
        self.assertEqual(missed["marketResearch"]["asof"], DAY)

    def test_no_backfill_of_price_at_selection_or_same_session(self):
        cohort = self.meta["ledger"]["2026-12"]
        self.assertEqual(cohort["positions"]["A"], {})
        self.assertTrue(self.meta["tracked"])
        self.prices.return_value["day"] = "2026-12-21"
        self.prices.return_value["quotes"]["A"]["price"] = 115
        after = self.run_at(self.original, "2026-12-21T17:20:00-05:00")
        q = after["marketResearch"]["ledger"]["2026-12"]
        self.assertEqual(q["positions"]["A"]["entry"], 115)
        self.assertEqual(q["selected"][0]["quote"], 100)
        self.assertEqual(q["positions"]["A"]["gain"], 0)
        # A later change on the same day cannot overwrite a recorded entry.
        self.prices.return_value["quotes"]["A"]["price"] = 135
        self.assertEqual(
            after["marketResearch"], self.run_at(after, "2026-12-21T17:55:00-05:00")["marketResearch"]
        )
        self.assertEqual(cohort["positions"]["A"], {})

    def test_block_lost_positions_and_misaligned_summary(self):
        for key in ("ledger", "count", "digest"):
            changed = copy.deepcopy(self.original)
            changed["marketResearch"][key] = {}
            with self.assertRaises(ValueError):
                refresh.verify(self.folder, self.original, changed)
        original = json.loads(self.path.read_bytes())
        original["asof"] = "2026-01-01"
        self.path.write_bytes(refresh.encode(original))
        with self.assertRaises(ValueError):
            refresh.verify(self.folder, self.original, self.original)

    def test_future_input_rejected(self):
        self.prices.return_value["day"] = "2026-12-26"
        curr = self.run_at(self.original, "2026-12-21T17:20:00-05:00")
        self.assertTrue(curr["marketResearch"]["failed"])


class PaperLedger(unittest.TestCase):
    def test_dates_missing_and_reused_code(self):
        self.assertEqual(str(track.due("2024-08-31", 6)), "2025-02-28")
        p = {}
        track.advance(p, "2024-01-02", {"price": 25}, True, True)
        track.advance(p, "2024-01-03", {}, True, False)
        self.assertEqual(p["pending"], "2024-01-03")
        track.advance(p, "2024-07-03", {"price": 23}, True, False)
        self.assertNotIn("pending", p)
        self.assertEqual(p["marks"]["6"]["gain"], -8)
        track.advance(p, "2024-07-03", {"price": 33}, True, False)
        self.assertEqual(p["last"], 23)
        track.advance(p, "2024-07-04", {"price": 45}, "changed", False)
        self.assertEqual(p["stop"], "identity")
        self.assertEqual(p["marks"]["6"]["gain"], -8)

    def test_gaps_are_not_fabricated_losses(self):
        p = {}
        track.advance(p, "2024-01-02", {"price": 25}, True, True)
        track.advance(p, "2024-07-19", {"price": 23}, True, False)
        self.assertEqual(p["marks"]["6"], {"stop": "late"})
        track.advance(p, "2024-08-01", {"price": 230}, True, False)
        self.assertEqual(p["stop"], "basis")
        self.assertEqual(p["last"], 23)

    def test_events_no_repeats_on_same_day(self):
        old = {"XYZ": dict(cik=5, reason="relative", status="growth")}
        new = {"XYZ": dict(cik=5, reason="passed", status="candidate", slot=1)}
        a = track.changes(dict(rows=old), new, DAY)
        self.assertEqual(a[0]["kind"], "entered")
        self.assertEqual(track.changes(dict(rows=old, events=a), new, DAY), a)
        self.assertFalse(track.changes({}, new, DAY))
        self.assertFalse(track.changes(dict(rows=old), {"XYZ": dict(new["XYZ"], cik=7)}, DAY))
