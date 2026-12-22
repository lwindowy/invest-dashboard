"""Prospective first sightings are separate from monthly strategy holdings."""

import copy
import unittest
from datetime import datetime

import market_refresh
import market_track


class InitialDecision(unittest.TestCase):
    def setUp(self):
        self.rows = {
            t: dict(
                t=t,
                cik=i + 1,
                sic="3560",
                acc="0000000001-26-000001",
                industry="기계",
                reason="relative",
                growth=15,
                prior=10,
                price=10,
            )
            for i, t in enumerate(("A", "B", "C", "D", "E"))
        }
        self.rows["A"].update(slot=1, rank=1, reason="pass")
        self.rows["C"].update(early=dict(stage="relative"), prior=9.9999)
        self.rows["D"].update(step="pass", growth=14.9999)
        self.rows["E"]["wait"] = "price"
        self.quotes = {t: {"price": 10} for t in [*self.rows, "SPY", "QQQ"]}
        self.original = self.run_at({}, "2026-12-19T08:40:00+09:00", "2026-12-18")
        self.key = next(iter(self.original["initialLedger"]))

    def run_at(self, before, created, day):
        book = market_track.ledger(
            before.get("initialLedger", {}),
            datetime.fromisoformat(created),
            day,
            self.rows,
            self.quotes,
            "initial",
        )
        current = dict(initialLedger=book, generated=created, asof=day)
        market_refresh.verify_firsts(before, current, self.rows)
        return current

    def test_later_qualification_waits_for_next_ny_date_and_never_changes_first_list(self):
        group = self.original["initialLedger"][self.key]
        self.assertEqual((group["observed"], group["expected"]), ("2026-12-18", "2026-12-21"))
        self.assertEqual([x["flags"] for x in group["selected"]], [19, 16, 4, 8])
        self.rows["B"].update(step="pass", acc="0000000002-26-000008")
        same = self.run_at(self.original, "2026-12-19T13:30:00+09:00", "2026-12-18")
        self.assertEqual(same["initialLedger"], self.original["initialLedger"])
        self.rows["E"].pop("wait")
        added = self.run_at(same, "2026-12-21T11:00:00-05:00", "2026-12-18")
        self.assertEqual(len(added["initialLedger"]), 2)
        prior = added["initialLedger"][self.key]
        self.assertEqual(prior["selected"], group["selected"])
        self.assertEqual(
            prior["later"],
            {"B": dict(observed="2026-12-21", reference="2026-12-18", flags=24, acc="0000000002-26-000008")},
        )
        self.assertNotIn("marked", prior)
        self.rows["B"]["rank"] = 4
        marked = self.run_at(added, "2026-12-21T17:15:00-05:00", "2026-12-21")
        result = marked["initialLedger"][self.key]
        self.assertEqual(result["positions"]["B"]["entry"], 10)
        self.assertEqual(result["later"], prior["later"])
        self.assertEqual(group["later"], {})
        for key in ("observed", "reference", "acc", "flags"):
            bad = copy.deepcopy(marked)
            bad["initialLedger"][self.key]["later"]["B"][key] = None
            with self.assertRaises(ValueError):
                market_refresh.verify_firsts(added, bad, self.rows)

    def test_ticker_change_and_reuse_do_not_reassign_a_missed_winner(self):
        self.rows["BB"] = dict(self.rows["B"], t="BB", rank=1)
        self.rows["B"].update(cik=900, step="pass")
        self.quotes["BB"] = dict(price=100)
        self.quotes["B"] = dict(price=500)
        after = self.run_at(self.original, "2026-12-21T17:05:00-05:00", "2026-12-21")
        first, new = after["initialLedger"].values()
        self.assertEqual(first["later"], {})
        self.assertEqual(first["positions"]["B"], {"stop": "identity"})
        self.assertEqual([x["cik"] for x in new["selected"]], [900])
        duplicate = copy.deepcopy(after)
        list(duplicate["initialLedger"].values())[1]["selected"][0]["cik"] = 2
        with self.assertRaisesRegex(ValueError, "중복"):
            market_refresh.verify_firsts(self.original, duplicate, self.rows)

    def test_previous_decision_cannot_be_erased_relabelled_or_backdated(self):
        valid = self.run_at(self.original, "2026-12-21T17:10:00-05:00", "2026-12-21")
        with self.assertRaises(ValueError):
            market_refresh.verify_firsts({}, dict(self.original, initialLedger={}), self.rows)
        for field, value in (
            ("due", []),
            ("later", {"A": {}}),
            ("selected", []),
            ("positions", dict(SPY={}, QQQ={})),
        ):
            copy_of = copy.deepcopy(valid)
            copy_of["initialLedger"][self.key][field] = value
            with self.assertRaises(ValueError):
                market_refresh.verify_firsts(self.original, copy_of, self.rows)
        bad = copy.deepcopy(self.original)
        bad["initialLedger"][self.key]["selected"][1]["flags"] |= 8
        with self.assertRaisesRegex(ValueError, "판정"):
            market_refresh.verify_firsts({}, bad, self.rows)
        for status in ("lag", "failed"):
            market_refresh.verify_firsts(self.original, dict(self.original, **{status: True}))
            with self.assertRaisesRegex(ValueError, "지연"):
                market_refresh.verify_firsts(self.original, dict(valid, **{status: True}))
