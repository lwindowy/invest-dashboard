import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import market_refresh as refresh
import market_sources as sources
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
        self.assertEqual(self.meta["initialLedger"], missed["marketResearch"]["initialLedger"])
        self.assertTrue(missed["marketResearch"]["failed"])
        self.prices.side_effect = None
        self.prices.return_value["day"] = "2026-12-21"
        self.accounts.return_value["day"] = "2026-12-21"
        ok = self.run_at(missed, "2026-12-21T22:50:00-05:00")
        self.assertNotIn("failed", ok["marketResearch"])
        self.assertEqual(ok["marketResearch"]["asof"], "2026-12-21")

    def test_watch_added_after_daily_analysis_requires_matching_cik(self):
        items = {s: dict(ticker=s, cik=i + 1, market="us") for i, s in enumerate("ABCD")}
        items["B"]["cik"] = 1
        items["C"]["conflict"] = True
        items["D"]["market"] = "kr"
        data = dict(generated_at="2026-12-18T18:31:00-05:00", watchResearch=dict(items=items))
        refresh.publish(
            data, self.original, {}, self.folder, self.path, accounts=self.accounts, prices=self.prices
        )
        refresh.verify(self.folder, self.original, data)
        self.assertEqual(data["marketResearch"]["watch"], {"A": 1})
        self.assertEqual(self.meta["watch"], {})
        self.assertEqual(self.prices.call_count, 1)
        data["marketResearch"]["watch"]["B"] = 1
        with self.assertRaisesRegex(ValueError, "관심기업"):
            refresh.verify(self.folder, self.original, data)

    def test_corrupt_sidecar_and_vendor_failure_do_not_erase_events_or_entry_day(self):
        self.path.write_text("{}")
        self.prices.side_effect = TimeoutError
        missed = self.run_at(self.original, "2026-12-21T17:31:00-05:00")
        self.assertEqual(missed["marketResearch"]["checkpoint"], self.meta["checkpoint"])
        self.assertNotIn("digest", missed["marketResearch"])
        self.prices.side_effect = None
        q = self.prices.return_value
        q["recovered"] = {"2026-12-21": copy.deepcopy(q["quotes"])}
        q["recovered"]["2026-12-21"]["A"]["price"] = 120
        q["day"] = "2026-12-22"
        q["quotes"]["A"]["price"] = 200
        after = self.run_at(missed, "2026-12-22T17:35:00-05:00")["marketResearch"]
        entry = after["ledger"]["2026-12"]["positions"]["A"]
        self.assertEqual((entry["entry"], entry["start"]), (120, "2026-12-21"))
        self.assertTrue(any(e["t"] == "A" and e["kind"] == "left" for e in after["events"]))

    def test_delayed_partial_report_cannot_be_the_next_alert_baseline(self):
        self.path.write_text("{}")
        self.prices.return_value["quotes"]["A"]["price"] = 200
        lag = self.run_at(self.original, "2026-12-21T17:31:00-05:00")
        self.assertTrue(lag["marketResearch"]["lag"])
        self.assertEqual(lag["marketResearch"]["initialLedger"], self.meta["initialLedger"])
        self.assertEqual(lag["marketResearch"]["checkpoint"], self.meta["checkpoint"])
        self.prices.return_value["day"] = "2026-12-21"
        healthy = self.run_at(lag, "2026-12-21T22:00:00-05:00")
        self.assertTrue(any(e["t"] == "A" and e["kind"] == "left" for e in healthy["marketResearch"]["events"]))

    def test_older_report_without_first_ledger_uses_actual_upgrade_time(self):
        older = copy.deepcopy(self.original)
        older["marketResearch"].pop("initialLedger")
        timestamp = "2026-12-18T18:38:00-05:00"
        meta = self.run_at(older, timestamp)["marketResearch"]
        self.assertEqual(list(meta["initialLedger"]), [timestamp])
        self.assertEqual(meta["ledger"], self.meta["ledger"])
        self.assertEqual(len(meta["initialLedger"][timestamp]["selected"]), meta["comparable"])
        self.assertEqual(self.accounts.call_count, 1)

    def test_existing_same_day_file_can_seed_a_checkpoint_without_requery(self):
        older = copy.deepcopy(self.original)
        expected = older["marketResearch"].pop("checkpoint")
        upgraded = self.run_at(older, "2026-12-18T18:03:00-05:00")
        self.assertEqual(upgraded["marketResearch"]["checkpoint"], expected)
        self.assertEqual(self.prices.call_count, 1)
        self.assertNotIn("checkpoint", older["marketResearch"])
        bad = copy.deepcopy(upgraded)
        del bad["marketResearch"]["checkpoint"]["rows"]["A"]
        with self.assertRaisesRegex(ValueError, "비교 기준"):
            refresh.verify(self.folder, older, bad)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            refresh.restore(bad["marketResearch"]["checkpoint"])

    def test_baseline_preserves_blocked_comparisons_and_never_reuses_market_values(self):
        import market_evidence

        before = refresh.read_cache(self.path, self.meta)
        r = before["rows"]["A"]
        r["discrepancy"] = {"sales": 1}
        r["attention"] = ["orders", "discrepancy"]
        r["early"] = dict(stage="relative")
        r["step"] = "pass"
        prev = refresh.restore(refresh.checkpoint(before, self.meta))
        for key in ("price", "sales", "pe", "rank", "model"):
            self.assertNotIn(key, prev["rows"]["A"])
        rows = market_evidence.reconcile(self.accounts.return_value["facts"], {}, prev)
        self.assertEqual(rows["A"]["discrepancy"], {"sales": 1})
        self.assertEqual(track.changes(prev, before["rows"], DAY), [])
        out = track.changes(prev, dict(before["rows"], A=dict(r, step="price", early={})), DAY)
        self.assertEqual({x["kind"] for x in out}, {"turnLost", "growthLost"})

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

    def test_lag_never_moves_the_alert_comparison_forward(self):
        self.prices.return_value["quotes"]["A"]["price"] = 200
        delayed = self.run_at(self.original, "2026-12-21T17:50:00-05:00")
        self.assertTrue(delayed["marketResearch"]["lag"])
        self.assertEqual(delayed["marketResearch"]["digest"], self.meta["digest"])
        self.prices.return_value["day"] = "2026-12-21"
        healthy = self.run_at(delayed, "2026-12-21T22:05:00-05:00")["marketResearch"]
        self.assertFalse(healthy["lag"])
        self.assertTrue(any(x["kind"] == "left" and x["t"] == "A" for x in healthy["events"]))

    def test_preserve_on_an_unexpected_partial_loss_of_coverage(self):
        self.prices.return_value["day"] = "2026-12-21"
        for t in ("A", "B"):
            del self.prices.return_value["quotes"][t]
        partial = self.run_at(self.original, "2026-12-21T17:50:00-05:00")["marketResearch"]
        self.assertTrue(partial["failed"])
        self.assertEqual(partial["events"], self.meta["events"])
        self.assertEqual(partial["digest"], self.meta["digest"])

    def test_release_verifier_rejects_mixed_and_corrupted_detail_buckets(self):
        for path in (self.folder / "market-list.json", self.folder / "market-detail-01.json"):
            saved = path.read_bytes()
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "불완전한"):
                refresh.verify(self.folder, {}, self.original)
            path.write_bytes(saved)
        self.assertNotIn("events", json.loads((self.folder / "market-list.json").read_bytes())["rows"]["A"])
        self.assertNotIn("model", json.loads((self.folder / "market-list.json").read_bytes())["rows"]["A"])

    def test_notices_keep_material_events_after_the_sixth_filing(self):
        import datetime as dt

        docs = [dict(date=DAY, codes=["2.02"], url="filing") for _ in range(7)]
        docs.extend([dict(date="2026-11-22", codes=[x], url="file") for x in ["1.03", "5.02"]])
        docs.append(dict(date="2024-09-23", codes=["4.01"], url="file"))
        result = sources.notices_for(docs, dt.date.fromisoformat(DAY))
        self.assertEqual(len(result), 8)
        self.assertEqual(result[-2]["codes"], ["1.03"])

    def test_nonreliance_and_bankruptcy_veto_even_high_score(self):
        for code in ("1.03", "4.02"):
            self.accounts.return_value["facts"]["A"]["events"] = [dict(date=DAY, codes=[code], url="filing")]
            meta = self.run_at({}, "2026-12-18T18:01:00-05:00")["marketResearch"]
            row = json.loads(self.path.read_bytes())["rows"]["A"]
            self.assertEqual((row["status"], row["reason"]), ("hold", "notice"))
            for k in ("rank", "slot", "early", "reference", "step"):
                self.assertNotIn(k, row)
            for k in ("ledger", "turnLedger", "growthLedger"):
                for entry in meta[k].values():
                    self.assertNotIn("A", entry["positions"])

    def test_inflections_have_a_separate_membership_and_no_margin_only_income_hurdle(self):
        import datetime as dt

        now = dt.datetime.fromisoformat("2026-12-18T18:15:00-05:00")
        sample = json.loads(self.path.read_bytes())["rows"]
        sample["B"].update(
            early=dict(stage="relative", code="breakeven"), model=dict(cases=[{}, dict(mode="margin", need=20)])
        )
        sample["A"].update(early=dict(stage="premium", code="step"))
        ledger = track.ledger({}, now, DAY, sample, self.prices.return_value["quotes"], "discountTurn")
        picks = ledger["2026-12"]["selected"]
        self.assertEqual([x["t"] for x in picks], ["B"])
        self.assertNotIn("hurdle", picks[0])
        self.assertEqual(picks[0]["turn"], "breakeven")
        with self.assertRaises(ValueError):
            refresh.verify_observations(ledger, {})
        invalid = copy.deepcopy(ledger)
        invalid["2026-12"]["selected"][0]["t"] = "C"
        with self.assertRaises(ValueError):
            refresh.verify_observations(ledger, invalid)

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


class ForwardCheck(unittest.TestCase):
    def setUp(self):
        self.names = ["X" + chr(65 + i // 26) + chr(65 + i % 26) for i in range(104)]
        self.head = "ticker,shortName,lastPrice,marketCap,forwardPE\n"
        self.quotes = {t: dict(price=50, market=500e6) for t in self.names}
        self.facts = {t: dict(name="The " + t + " Inc. /DE/", matched=True, shares=10e6) for t in self.names}

    def csv(self, n=104, aligned=104):
        return self.head + "".join(
            f"{t},{t} Corp.,{50 if i < aligned else 55},500000000,20.2\n" for i, t in enumerate(self.names[:n])
        )

    def test_compare_same_vintage_then_each_name_and_price(self):
        def read(text):
            return sources.forward_data(text, self.quotes)

        self.assertEqual(read(self.csv(n=99)), {})
        self.assertEqual(read(self.csv(aligned=77)), {})
        self.assertEqual(len(read(self.csv(aligned=78))), 78)
        self.assertEqual(read(self.csv().replace("forwardPE", "PE")), {})
        self.assertNotIn("XAA", read(self.csv() + "XAA,XAA,50,500000000,12\n"))
        for invalid in ("nan", "Infinity", "-1", "0", "1000", ""):
            self.assertNotIn("XAA", read(self.csv().replace(",20.2", "," + invalid, 1)))
        batch = dict(quotes=self.quotes, estimates=read(self.csv()))
        self.quotes["XAB"]["market"] = 400e6
        self.facts["XAC"]["name"] = "Somebody else"
        self.quotes["XAD"].update(forward=15, forwardSource="daily")
        self.quotes["XAE"].update(forward=21, forwardSource="daily")
        self.quotes["XAF"].update(conflict=True)
        self.quotes["XAG"].pop("market")
        self.quotes["XAH"].pop("market")
        self.facts["XAH"]["matched"] = False
        sources.attach_forward(self.facts, batch)
        for t in ("XAA", "XAG"):
            self.assertEqual(self.quotes[t]["forward"], 20.2)
            self.assertEqual(self.quotes[t]["forwardSource"], "screen")
        for t in ("XAB", "XAC", "XAD", "XAF", "XAH"):
            self.assertNotIn("forward", self.quotes[t])
        self.assertEqual(self.quotes["XAD"]["forwardSource"], "conflict")
        self.assertEqual(self.quotes["XAE"]["forward"], 21)


class PaperLedger(unittest.TestCase):
    def test_sustained_growth_preserves_the_original_threshold_and_signed_evidence(self):
        first = dt.datetime.fromisoformat("2026-12-18T20:00:00-05:00")
        threshold = dict(need=4, unit="sales", known=27, reached=19, median=6, sector=dict(known=3))
        a = dict(
            t="XYZ",
            cik=51,
            sic="3312",
            growth=31,
            acc="a",
            reference={"scale": threshold},
            price=33,
            step="pass",
            reason="loss",
        )
        quotes = {t: dict(price=42) for t in ("SPY", "QQQ", "XYZ", "HH")}
        rows = {"XYZ": a, "HH": dict(a, t="HH", cik=53, step="risk", slot=1)}
        run = track.ledger({}, first, "2026-12-18", rows, quotes, "room")
        self.assertEqual([r["t"] for r in run["2026-12"]["selected"]], ["XYZ"])
        revision = dict(a, step="price", acc="b", reference={"scale": dict(threshold, need=7)})
        later = track.ledger(run, first + dt.timedelta(days=3), "2026-12-21", {"XYZ": revision}, quotes, "room")
        self.assertEqual(later["2026-12"]["selected"][0]["scale"], threshold)
        self.assertEqual(later["2026-12"]["positions"]["XYZ"]["entry"], 42)
        self.assertEqual(run["2026-12"]["positions"]["XYZ"], {})
        lost = track.changes(dict(rows={"XYZ": a}), {"XYZ": revision}, "2026-12-21")
        self.assertEqual(lost[0]["kind"], "growthLost")
        self.assertEqual(lost[0]["step"], "price")

    def test_dates_missing_and_reused_code(self):
        self.assertEqual(str(track.due("2024-08-31", 6)), "2025-02-28")
        p = {}
        track.advance(p, "2024-01-03", {"price": 25}, True, True)
        track.advance(p, "2024-01-04", {}, True, False)
        self.assertEqual(p["pending"], "2024-01-04")
        track.advance(p, "2024-07-03", {"price": 23}, True, False)
        self.assertNotIn("pending", p)
        self.assertEqual(p["marks"]["6"]["gain"], -8)
        track.advance(p, "2024-07-03", {"price": 33}, True, False)
        self.assertEqual(p["last"], 23)
        track.advance(p, "2024-07-05", {"price": 45}, "changed", False)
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

    def test_new_warning_and_changed_membership_are_both_visible(self):
        first = dict(cik=12, slot=1, status="candidate", reason="passed", acc="a", attention=["4.01"])
        next_day = dict(
            cik=12,
            status="candidate",
            reason="passed",
            acc="b",
            attention=["4.01", "3.01"],
            early=dict(stage="relative", code="step"),
        )
        change = track.changes(dict(rows={"X": first}), {"X": next_day}, DAY)
        self.assertEqual([x["kind"] for x in change], ["left", "turn", "report", "caution"])
        self.assertEqual(change[-1]["added"], ["3.01"])
        removed = track.changes(dict(rows={"X": dict(next_day, status="risk")}), {}, DAY)
        self.assertEqual(removed[0]["kind"], "turnLost")
        self.assertEqual(removed[0]["reason"], "absent")
        self.assertFalse(track.changes(dict(rows={"X": first}, events=change), {"X": first}, "2027-06-01"))
