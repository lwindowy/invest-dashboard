import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kr_peers
from weekly_audit import record


SUNDAY = dt.date(2026, 12, 20)
MONDAY = SUNDAY + dt.timedelta(days=1)
WEEK = "2026-12-14"


def dashboard(day=SUNDAY, status="보류"):
    return dict(reviewDay=str(day), dailyReview=dict(date=str(day), results=[dict(status=status)]),
                discoveries=[dict(ticker="TEST", acc="a", sector="s", source="src",
                                  status="approved", date=str(day), reason="original")])


class AuditTests(unittest.TestCase):
    def test_sunday_job_finishing_after_midnight(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "site/data/dashboard.json")
            path.parent.mkdir(parents=True)
            data = dashboard()
            path.write_text(json.dumps(data))
            Path(temp, "prev.json").write_text('{"weeklyAudit":{"2026-12-07":{"days":[],"picks":[]}}}')
            script = Path(__file__).resolve().parents[1] / "scripts/weekly_audit.py"
            subprocess.run([sys.executable, script], cwd=temp, env=dict(os.environ, RUNNER_TEMP=temp),
                           check=True)
            out = json.loads(path.read_text())
            self.assertEqual(set(out["weeklyAudit"]), {WEEK, "2026-12-07"})
            self.assertEqual(out["weeklyAudit"][WEEK]["picks"][0]["seen"], str(SUNDAY))
            self.assertEqual([p["ticker"] for p in out["weeklyAudit"][WEEK]["picks"]], ["TEST"])
            self.assertTrue(out["replay"]["examples"])

    def test_migrating_prior_week_and_reapproval(self):
        old = dict(ticker="TEST", acc="a", sector="s", source="src", seen=WEEK)
        previous = dict(weeklyAudit={WEEK: dict(days=[WEEK], picks=[old])})
        data = dashboard()
        data["discoveries"][0]["acc"] = "new"
        record(data, previous, SUNDAY)
        self.assertEqual(data["weeklyAudit"][WEEK]["picks"], [old])
        self.assertEqual(data["weeklyAudit"][WEEK]["days"], [WEEK, str(SUNDAY)])
        self.assertEqual(previous["weeklyAudit"][WEEK]["days"], [WEEK])

    def test_week_boundary_and_late_approval(self):
        first = dashboard()
        first["discoveries"][0]["date"] = WEEK
        record(first, {}, SUNDAY)
        later = dashboard(MONDAY)
        later["discoveries"].extend([*first["discoveries"],
            dict(later["discoveries"][0], ticker="LATE", date="2026-12-22")])
        record(later, first, MONDAY)
        weeks = later["weeklyAudit"]
        self.assertEqual(weeks[WEEK]["picks"][0]["seen"], str(SUNDAY))
        self.assertEqual([x["seen"] for x in weeks[str(MONDAY)]["picks"]], [str(MONDAY)])
        self.assertNotIn(str(MONDAY), first["weeklyAudit"])

    def test_failed_day_and_retry_preserve_evidence(self):
        first = dashboard(status="수집 실패")
        record(first, {}, SUNDAY)
        slot = first["weeklyAudit"][WEEK]
        self.assertEqual(slot["days"], [])
        self.assertEqual(slot["incomplete"], [str(SUNDAY)])
        next_run = dashboard()
        next_run["discoveries"][0]["reason"] = "changed"
        record(next_run, first, SUNDAY)
        updated = next_run["weeklyAudit"][WEEK]
        self.assertEqual(updated["days"], [str(SUNDAY)])
        self.assertEqual(updated["incomplete"], [])
        self.assertEqual([x["reason"] for x in updated["picks"]], ["original"])
        self.assertEqual(slot["days"], [])

    def test_daily_batch_retries_and_first_complete_counts(self):
        first = dashboard(status="알 수 없음")
        first["dailyReview"].update(sector="산업", korea=dict(date=WEEK, items=[{}]))
        record(first, {}, SUNDAY)
        slot = first["weeklyAudit"][WEEK]
        self.assertEqual(slot["days"], [])
        batch = slot["batches"][str(SUNDAY)]
        self.assertEqual((batch["failed"], batch["kr"]), (1, None))
        retry = dashboard(status="정성 검토")
        retry["dailyReview"].update(sector="산업", korea=dict(date=str(SUNDAY), items=[{}]))
        retry["dailyReview"]["results"].append(dict(status="조건부 검토"))
        record(retry, first, SUNDAY)
        fixed = retry["weeklyAudit"][WEEK]["batches"][str(SUNDAY)]
        self.assertEqual(fixed, dict(sector="산업", us=2, kr=1, review=1,
                                     conditional=1, failed=0, connected=True))
        self.assertEqual(batch["failed"], 1)
        changed = dashboard(status="자료 부족")
        record(changed, retry, SUNDAY)
        self.assertEqual(changed["weeklyAudit"][WEEK]["batches"][str(SUNDAY)], fixed)

    def test_disconnected_feed_is_not_an_empty_observation(self):
        data = dashboard()
        del data["discoveries"]
        record(data, {}, SUNDAY)
        self.assertEqual(data["weeklyAudit"][WEEK]["days"], [])
        data["discoveries"] = []
        record(data, data, SUNDAY)
        self.assertEqual(data["weeklyAudit"][WEEK]["days"], [str(SUNDAY)])

    def test_paused_stale_and_partial(self):
        initial = dashboard()
        initial["discoveries"] = []
        initial["dailyReview"]["results"].append(dict(status="수집 실패"))
        record(initial, {}, SUNDAY)
        self.assertEqual(initial["weeklyAudit"][WEEK]["days"], [])
        for current in (dashboard(), dashboard(MONDAY)):
            current["dailyReview"]["paused"] = current["reviewDay"] == str(MONDAY)
            record(current, initial, MONDAY)
            self.assertEqual(current["weeklyAudit"], initial["weeklyAudit"])


class KoreanComparisonTests(unittest.TestCase):
    def test_missing_prior_and_consensus(self):
        def get(code):
            dates = ["202609", "202509", "202612"]
            titles = [dict(key=d, isConsensus="Y" if d == "202612" else "N") for d in dates]
            if code == "000660":
                titles.pop(1)
            rows = [dict(title=t, columns={d: dict(value=str(v)) for d in dates})
                    for t, v in [("매출액", 100), ("영업이익", 0)]]
            return dict(financeInfo=dict(itemCode=code, trTitleList=titles, rowList=rows))
        result = kr_peers.compare(0, SUNDAY, get)
        self.assertEqual([(x["code"], x["period"], x["margin"]) for x in result["items"]],
                         [("005930", "202609", 0)])
