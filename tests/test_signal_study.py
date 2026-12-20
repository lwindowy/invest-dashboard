import datetime as dt
import unittest
from copy import deepcopy

import refresh_check
import signal_study as study
import weekly_audit


START = dt.date(2026, 12, 14)
DAY = dt.timedelta(days=1)


def fact(cik, **extra):
    x = dict(t=f"T{cik}", acc=f"A{cik}", cik=cik, end="2026-09-30", tag="Revenues", sales=100)
    return {**x, **extra}


def row(cik, signal):
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/000001000026000001/test.htm"
    checks = {"execution": "We launched a product."} if signal else {"repeat": "Recurring revenue"}
    report = dict(url=url, checks=checks, filed="2026-02-13") if signal is not None else {}
    return dict(ticker=f"T{cik}", acc=f"A{cik}", cik=cik, status="정성 검토", annual=report)


def observe(day, results, prev=None, facts=None, fetched=None):
    if facts is None:
        facts = [fact(n) for n in range(1, 10)]
    data = dict(dailyReview=dict(date=str(day), sector="산업", results=results), discoveries=[])
    weekly_audit.record(data, prev or {}, day)
    study.record(data, prev or {}, dict(fetched=fetched or str(day), rows=facts), day)
    return data


def week():
    data = {}
    for i in range(7):
        # First issuer is repeated with a different signal. The last day is not a candidate.
        items = [row(i + 1, i in (1, 3, 4, 5)), row(1, True)]
        if i == 6:
            items[0]["status"] = "보류"
        data = observe(START + DAY*i, items, data)
    return data


class StudyTests(unittest.TestCase):
    def test_same_day_backfill_only_unknown_and_no_migration_from_old_sectors(self):
        first = observe(START, [row(1, False), row(2, None)])
        later = observe(START, [row(1, True), row(2, True), row(3, True)], first)
        entries = later["signalStudy"]["days"][str(START)]["eligible"]
        self.assertEqual([r.get("execution") for r in entries], [False, True])
        self.assertNotIn("execution", first["signalStudy"]["days"][str(START)]["eligible"][1])
        refresh_check.verify_history(first, later)
        new = observe(START+DAY, [row(2, True)], first)
        self.assertEqual(new["signalStudy"]["days"][str(START)], first["signalStudy"]["days"][str(START)])
        corrupt = deepcopy(new)
        corrupt["signalStudy"]["days"][str(START)]["eligible"][0]["execution"] = True
        with self.assertRaisesRegex(ValueError, "기록 변경"):
            refresh_check.verify_history(new, corrupt)

    def test_comparison_is_prospective_both_arms_have_same_cap_and_sample(self):
        sunday = week()
        self.assertEqual(sunday["signalStudy"]["stats"]["complete"], 0)
        next_day = observe(START + DAY*7, [], sunday)
        stats = next_day["signalStudy"]["stats"]
        self.assertEqual((stats["complete"], stats["mature"], stats["overlap"]), (1, 0, 1))
        self.assertEqual((stats["reviewed"], stats["eligible"], stats["duplicates"]), (14, 13, 7))
        slot = stats["weeks"][str(START)]
        self.assertEqual(slot["base"], ["A1", "A2", "A3"])
        self.assertEqual(slot["execution"], ["A2", "A4", "A5"])
        self.assertEqual(len(slot["pool"]), 6)
        self.assertFalse(next_day["discoveries"])
        self.assertFalse(next_day["weeklyAudit"][str(START)]["picks"])

    def test_failures_and_missing_dates_exclude_week_without_adding_later_candidates(self):
        failed = observe(START, [dict(row(1, True), status="수집 실패")])
        self.assertFalse(failed["signalStudy"]["days"][str(START)]["complete"])
        retry = observe(START, [row(1, True)], failed)
        self.assertTrue(retry["signalStudy"]["days"][str(START)]["complete"])
        stale = observe(START+DAY, [row(2, True)], retry, fetched=str(START))
        self.assertNotIn(str(START+DAY), stale["signalStudy"]["days"])
        stats = observe(START+14*DAY, [], stale)["signalStudy"]["stats"]
        self.assertEqual((stats["complete"], stats["incomplete"]), (0, 2))
        self.assertEqual(stats["groups"]["base"]["count"], 0)
        with self.assertRaises(ValueError):
            observe(START, [], stale)

    def test_unmatched_filing_and_unknown_remain_unclassified_on_both_arms(self):
        items = [row(n, True) for n in range(1, 9)]
        items[0]["annual"]["filed"] = str(START+DAY)
        items[1]["annual"]["url"] = items[2]["annual"]["url"]
        items[2]["annual"]["checks"] = {}
        items[3]["acc"] = "mismatch"
        items[4]["cik"] = 77
        facts = [fact(n, sales=0 if n==6 else 100) for n in range(1, 9)]
        data = observe(START, items, facts=facts)
        for i in range(1, 7):
            data = observe(START+i*DAY, [dict(row(1, True), status="자료 부족")], data)
        stats = observe(START+7*DAY, [], data)["signalStudy"]["stats"]
        self.assertEqual(stats["unknown"], 6)
        self.assertEqual(stats["weeks"][str(START)]["pool"], ["A7", "A8"])
        self.assertEqual(stats["groups"]["execution"]["count"], 2)

    def test_sales_require_same_issuer_tag_and_quarter_then_wait_full_year(self):
        seen = dt.date(2027, 11, 30)
        facts = [fact(1, t="RENAMED", end="2027-10-10", acc="X1", sales=200),
                 fact(2, end="2027-10-11", acc="X2", sales=201),
                 fact(3, end="2027-09-30", acc="X3", sales=0),
                 fact(4, end="2027-09-30", acc="X4", sales=300, tag=study.SALES[0]),
                 fact(5, end="2027-09-30", acc="X5", sales=201),
                 fact(55, t="T6", end="2027-09-30", acc="X6", sales=999)]
        data = observe(seen, [], week(), facts)
        self.assertEqual(set(data["signalStudy"]["outcomes"]), {"A1", "A3", "A5"})
        self.assertEqual(data["signalStudy"]["stats"]["groups"]["pool"]["due"], 0)
        facts[0]["sales"] = 1
        later = observe(dt.date(2027, 12, 20), [], data, facts)
        groups = later["signalStudy"]["stats"]["groups"]
        self.assertEqual(groups["pool"], dict(count=6, due=6, observed=3, doubled=2))
        self.assertEqual(groups["base"], dict(count=3, due=3, observed=2, doubled=1))
        self.assertEqual(groups["execution"], dict(count=3, due=3, observed=1, doubled=1))
        self.assertEqual(study.anniversary(dt.date(2028, 2, 29)), dt.date(2029, 2, 28))
        later["signalStudy"]["outcomes"]["A1"] = {}
        with self.assertRaisesRegex(ValueError, "후속 매출"):
            refresh_check.verify_history(data, later)
