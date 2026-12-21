"""Test onboarding and subsequent updates without touching live issues, dispatches or secrets."""

import copy
import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import ai_export
import profiles
import watch_history
import watch_research as wr
import watch_sources as sources
from test_watch_sources import REG, STAMP, T, config, event, provider


def report(hours=0, old=None, read=provider, **kwargs):
    now = STAMP + dt.timedelta(hours=hours)
    data = {"generated_at": sources.iso(now), "stocks": {}}
    data.update(kwargs)
    return wr.build(config(), {"watchResearch": old}, data, {}, {}, read=read, direct=False)


def item(x):
    return x["items"][T]


def unavailable(*args):
    raise TimeoutError()


class Registration(TestCase):
    def test_48_scheduled_refreshes_do_not_generate_48_revisions(self):
        a = report()
        first = item(a)
        for i in range(1, 49):
            b = report(i / 2, a)
            self.assertEqual(item(b)["history"], first["history"])
            self.assertEqual(item(b)["changed"], first["firstReport"])
            self.assertEqual(b["requests"]["public"], int(i in (24, 48)))
            a = b
        self.assertEqual(item(a)["revision"], 1)
        self.assertNotEqual(item(a)["evaluated"], first["evaluated"])
        self.assertEqual(first["firstReport"], sources.iso(STAMP))

    def test_deadline_from_registration_and_recovery(self):
        current = None
        for i in range(50):
            current = report(i / 2, current, unavailable)
        x = item(current)
        self.assertEqual(x["deadline"], sources.in_hours(sources.timestamp(REG), 24))
        self.assertNotIn("firstReport", x)
        self.assertEqual(x["history"][0]["changes"][0]["kind"], "delay")
        self.assertEqual(x["revision"], 2)
        self.assertLessEqual(
            (sources.timestamp(x["feed"]["next"]) - sources.timestamp(x["feed"]["attempted"])).total_seconds(),
            6 * 3600,
        )
        y = item(report(31, current))
        self.assertGreater(sources.timestamp(y["firstReport"]), sources.timestamp(y["deadline"]))
        self.assertNotIn("firstComplete", y)
        self.assertEqual(y["revision"], 3)
        self.assertEqual(y["history"][-1], x["history"][-1])

    def test_failed_parser_then_recovery_does_not_change_user_history(self):
        old = report()
        before = copy.deepcopy(old)
        with patch("watch_research.analyze", side_effect=ValueError("bad data")):
            bad = report(1, old)
        self.assertEqual(old, before)
        self.assertTrue(item(bad)["interrupted"])
        self.assertEqual(item(bad)["report"], item(old)["report"])
        again = report(2, bad)
        self.assertNotIn("interrupted", item(again))
        self.assertEqual(item(again)["history"], item(old)["history"])
        offline = report(13, again, unavailable)
        self.assertEqual(item(offline)["history"], item(old)["history"])
        self.assertEqual(item(offline)["feed"]["checked"], item(old)["feed"]["checked"])
        self.assertEqual(item(offline)["feed"]["failures"], 1)

    def test_start_again_after_readdition_no_leak_or_future_baseline(self):
        old = report()
        past = report(-0.25, old, unavailable)
        self.assertNotIn("firstReport", item(past))
        new = config()
        new["watchlist"]["us"][0]["addedAt"] = sources.in_hours(STAMP, 1)
        data = {"generated_at": sources.in_hours(STAMP, 1)}
        other = wr.build(new, {"watchResearch": old}, data, {}, {}, read=unavailable, direct=False)
        self.assertFalse(item(other)["baseline"].get("quarter"))
        self.assertEqual(item(other)["started"], new["watchlist"]["us"][0]["addedAt"])
        self.assertNotIn("firstReport", item(other))
        removed = wr.build(
            {"watchlist": {}}, {"watchResearch": old}, data, {}, {}, read=unavailable, direct=False
        )
        self.assertFalse(removed["items"])

    def test_new_8k_changes_once_then_4_02_stops_the_analysis(self):
        def extra(code):
            def source(path, deadline):
                payload = provider(path, deadline)
                if path.startswith("events/"):
                    payload["events"].insert(
                        0, event(acc="0001193125-26-499999", form="8-K", date="2026-12-21", items=[code])
                    )
                return payload

            return source

        a = report()
        b = report(12, a, extra("5.02"))
        self.assertEqual(item(b)["revision"], 2)
        self.assertEqual(item(b)["history"][0]["changes"][0]["kind"], "filing")
        self.assertEqual(len(item(b)["report"]["leadership"]["events"]), 1)
        unchanged = report(24, b, extra("5.02"))
        self.assertEqual(item(unchanged)["history"], item(b)["history"])
        hold = report(36, unchanged, extra("4.02"))
        self.assertEqual(item(hold)["report"]["state"], "hold")
        self.assertNotIn("backup", item(hold)["feed"])
        self.assertNotIn("quarters", item(hold)["report"]["financial"])
        self.assertEqual(item(hold)["history"][0]["changes"][0]["kind"], "hold")


class Changes(TestCase):
    def setUp(self):
        self.target = item(report())
        self.note = copy.deepcopy(self.target["report"])
        self.start = copy.deepcopy(self.target["history"][-1])

    def step(self, days=0):
        watch_history.update(self.target, copy.deepcopy(self.note), STAMP + dt.timedelta(days=days))

    def test_same_source_revision_then_new_period_and_no_missing_zero(self):
        q = self.note["financial"]["quarters"][-1]
        q["revenue"] += 1_000_000
        self.step(1)
        self.assertIn("수치 변경", self.target["history"][0]["changes"][0]["text"])
        self.note["financial"]["end"] = q["end"] = "2026-12-31"
        q.pop("fcf")
        q.update(revenue=49_000_000)
        self.step(60)
        row = self.target["history"][0]
        self.assertEqual(row["quarter"]["end"], q["end"])
        self.assertNotIn("잉여현금", row["changes"][0]["text"])
        self.assertIn("새 결산", row["changes"][0]["text"])
        self.assertEqual(self.target["history"][-1], self.start)

    def test_weekly_and_monthly_snapshots_not_price_noise(self):
        self.note["valuation"] = dict(price=100, asof="2026-12-18", currency="USD")
        self.step()
        self.note["valuation"]["price"] = 114.9
        self.step(1)
        self.assertEqual(self.target["revision"], 1)
        self.note["valuation"]["price"] = 116
        self.step(2)
        self.assertEqual(self.target["history"][0]["changes"][0]["kind"], "price")
        self.step(7)
        self.assertEqual(self.target["history"][0]["review"], "weekly")
        self.step(30)
        self.assertEqual(self.target["history"][0]["review"], "monthly")
        for i in range(31, 61):
            self.note["financial"]["quarters"][-1]["revenue"] += 1_000_000
            self.step(i)
        self.assertEqual(len(self.target["history"]), watch_history.MAX_HISTORY)
        self.assertEqual(self.target["history"][-1], self.start)
        self.assertEqual(self.target["history"][0]["number"], self.target["revision"])

    def test_missing_coverage_never_creates_a_reconfirmation_loop(self):
        known = self.note["coverage"].copy()
        self.note["coverage"] = {}
        self.step(1)
        self.note["coverage"] = known
        self.step(2)
        self.assertEqual(self.target["revision"], 1)

    def test_revisions_and_outcomes_do_not_replace_first_promise(self):
        initial = dict(end="2026-12-31", kind="quarter", low=60, high=68, url=event()["url"], state="pending")
        self.note["goals"] = {"quarter": {"latest": [initial]}}
        self.step(1)
        initial["revisions"] = [dict(low=55, high=60, url=event()["url"])]
        self.step(2)
        self.assertIn("60.00~68.00 → 55.00~60.00", self.target["history"][0]["changes"][0]["text"])
        initial.update(actual=58, state="below")
        self.step(30)
        self.assertIn("최초 목표 하단 미달", self.target["history"][0]["changes"][0]["text"])


class ProfileBridge(TestCase):
    def test_missing_price_worker_input_and_public_report_refresh(self):
        record = report()
        entry = dict(ticker=T, name="A", market="us", currency="USD", price=None, error=True)
        data = dict(
            generated_at=sources.iso(STAMP),
            watchlist=dict(us=[entry]),
            site=dict(repo="example/example"),
            watchResearch=record,
            stocks={},
        )
        queue = profiles.build_queue(data, {}, STAMP.date(), {T: entry})
        self.assertEqual(queue["items"][0]["mode"], "new")
        self.assertEqual(queue["items"][0]["reports"][0]["url"], event()["url"])
        prof = {"items": {T: {"updated": "2026-10-10"}}}
        self.assertEqual(
            profiles.build_queue(data, prof, STAMP.date(), {T: entry})["items"][0]["mode"], "review"
        )
        with TemporaryDirectory() as work:
            out = Path(work) / "data" / "ai"
            ai_export.write(data, {}, out, {T: entry})
            path = Path(work) / queue["items"][0]["ai_file"]
            note = json.loads(path.read_text())
            self.assertIsNone(note["price"]["price"])
            self.assertEqual(note["ticker"], T)
            self.assertEqual(json.loads((out / "index.json").read_text())["stocks"], [])
            ai_export.write(data, {}, out, {})
            self.assertFalse(path.exists())
        prof["items"][T]["checked"] = "2026-11-10"
        self.assertFalse(profiles.build_queue(data, prof, STAMP.date(), {T: entry})["count"])
