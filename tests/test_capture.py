"""Prospective misses and later discoveries use the same two operating tests as replay."""
from copy import deepcopy
import datetime as dt
import unittest

import industry_history
import refresh_check

START = dt.date(2026, 12, 20)
UNIT = 1_000_000


def fact(cik=1, **changes):
    row = dict(t="X" + str(cik), cik=cik, acc=f"{cik:010}-26-000100", end="2026-09-30", sic="3674",
               sales=120*UNIT, base=100*UNIT, prior=15, tag="Revenues", op=12*UNIT, old=6*UNIT)
    row.update(changes)
    row["growth"] = round(100*(row["sales"]/row["base"]-1), 2)
    return row


def observe(previous, *facts, day=START, fresh=True):
    # Even if the archive contains a product signal, do not apply it to the capture study.
    rows = [dict(r, signal=None, growthPass=False, value={}, book={"mix": {"archived": True}})
            for r in facts]
    scan = dict(day=str(day), fresh=fresh, rows=rows)
    return industry_history.observe(previous, scan, {r["t"]: r for r in facts}, day)


class Capture(unittest.TestCase):
    def test_one_opportunity_per_issuer_without_requiring_a_signal_or_price(self):
        log = observe({}, fact(), fact(2, op=8*UNIT), fact(3, prior=1), fact(4, op=-UNIT))
        self.assertEqual([(v["growth"], v["signal"]) for v in log["firstLook"].values()],
                         [(True, "leverage"), (True, None), (False, "leverage"), (False, None)])
        self.assertEqual(log["firstLook"]["1"]["due"], "2029-12-20")
        self.assertEqual(observe(log, fact(prior=2, op=-UNIT)), log)
        self.assertEqual(observe({}, fact(), fresh=False), {})
        self.assertIs(observe(log, fact(), fresh=False), log)

    def test_unknown_inputs_do_not_become_negatives(self):
        for changes in ({"sic": None}, {"sic": "6199"}, {"sic": "9001"}, {"op": None},
                        {"prior": None}, {"old": None}, {"scopeConflict": True}, {"tag": "partial"},
                        {"base": 9*UNIT}, {"sales": 0}, {"end": "2026-12-21"}):
            self.assertEqual(observe({}, fact(**changes))["firstLook"], {}, changes)
        leap = observe({}, fact(end="2023-12-31"), day=dt.date(2024, 2, 29))
        self.assertEqual(leap["firstLook"]["1"]["due"], "2027-02-28")

    def test_first_repeat_and_first_subsequent_detection_are_distinct(self):
        log = observe({}, fact(op=-UNIT), fact(2))
        unchanged = deepcopy(log)
        quiet = fact(end="2026-12-31", acc="0000000001-27-000010", op=-UNIT)
        mid = observe(log, quiet, day=START+dt.timedelta(days=95))
        self.assertEqual(mid["firstReturn"]["1"]["acc"], quiet["acc"])
        self.assertFalse(mid["firstDetection"])
        self.assertEqual(log, unchanged)
        good = fact(end="2027-09-30", t="NEW", acc="0000000001-27-000110")
        at_limit = START+dt.timedelta(days=365)
        updated = observe(mid, good, fact(2, end=good["end"], acc="0000000002-27-000110"), day=at_limit)
        self.assertEqual(updated["firstReturn"], mid["firstReturn"])
        self.assertEqual(updated["firstDetection"]["1"]["ticker"], "NEW")
        self.assertEqual(updated["firstDetection"]["1"]["signal"], "leverage")
        self.assertEqual(updated["firstLook"], log["firstLook"])
        self.assertEqual(observe(mid, good, day=at_limit+dt.timedelta(days=1))["firstDetection"], {})
        for override in ({"scopeConflict": True}, {"tag": "Other"}, {"end": "2026-09-30"},
                         {"acc": fact()["acc"]}, {"cik": 3}, {"old": None}):
            self.assertFalse(observe(mid, dict(good, **override), day=at_limit)["firstDetection"])
        self.assertFalse(observe(mid, good, day=at_limit, fresh=False)["firstDetection"])

    def test_real_zero_is_an_outcome_and_subsequent_revisions_cannot_rewrite_it(self):
        log = observe({}, fact(op=-UNIT), fact(2))
        target = START.replace(year=2029)
        follow = fact(t="NEW", sales=0, end="2029-09-30", acc="0000000001-29-000100")
        for changes in ({"end": "2029-08-31"}, {"tag": "Other"}, {"op": None}, {"scopeConflict": True},
                        {"acc": fact()["acc"]}, {"cik": 2, "t": "X2", "end": "2027-09-30"}):
            self.assertFalse(observe(log, dict(follow, **changes), day=target)["thirdYear"])
        updated = observe(log, follow, day=target)
        self.assertEqual(updated["thirdYear"]["1"]["sales"], 0)
        self.assertEqual(updated["firstLook"]["1"]["ticker"], "X1")
        self.assertEqual(updated["thirdYear"]["1"]["ticker"], "NEW")
        self.assertEqual(observe(updated, dict(follow, sales=300*UNIT), day=target), updated)
        self.assertFalse(log["thirdYear"])

    def test_refresh_protects_each_stage_separately(self):
        for name in ("firstLook", "firstReturn", "firstDetection", "thirdYear"):
            old = {"industryHistory": {name: {"1": dict(day="2026-12-20")}}}
            with self.assertRaisesRegex(ValueError, "산업별"):
                refresh_check.verify_history(old, dict(industryHistory={}, weeklyAudit={}))

    def test_refresh_rejects_unrelated_or_out_of_window_followups(self):
        start = observe({}, fact(op=-UNIT))
        first = fact(end="2027-03-31", acc="0000000001-27-000045")
        second = observe(start, first, day=START+dt.timedelta(days=170))
        later = fact(end="2029-09-30", acc="0000000001-29-000065")
        log = observe(second, later, day=START.replace(year=2029))
        refresh_check.verify_capture(log, log["asOf"])
        for name, changes in (("firstLook", {"growth": True}), ("firstReturn", {"day": "2028-02-01"}),
                              ("firstDetection", {"signal": None, "growth": False}),
                              ("thirdYear", {"end": "2027-03-31"}), ("thirdYear", {"op": None})):
            bad = deepcopy(log)
            bad[name]["1"].update(changes)
            with self.assertRaises(ValueError):
                refresh_check.verify_capture(bad, log["asOf"])
        with self.assertRaises(ValueError):
            refresh_check.verify_capture(dict(log, firstLook={}), log["asOf"])
        with self.assertRaisesRegex(ValueError, "관찰 보류"):
            refresh_check.verify_history({}, {"industryHistory": log, "industryScan": {"fresh": False}})
