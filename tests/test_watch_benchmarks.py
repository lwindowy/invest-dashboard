import copy
import datetime as dt
from unittest import TestCase

import watch_benchmarks as checks
import watch_history
from test_watch_sources import STAMP, event


def sample(count=5):
    ends = ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30", "2026-12-31"]
    qs = [
        dict(end=end, revenue=n * 1e6, margin=m, fcf=m * 1e6)
        for end, n, m in zip(ends, [100, 140, 150, 160, 120, 180], [15, -2, 5, 1, 10, 4])
    ]
    qs[4].update(base=ends[0], growth=20)
    qs[5].update(base=ends[1])
    return dict(
        financial=dict(currency="USD", end=ends[count - 1], kind="sec", quarters=qs[:count]),
        industry=dict(key="cloud"),
        goals={},
    )


class Comparisons(TestCase):
    def test_compare_to_next_years_base_and_floor_at_zero_growth(self):
        n = sample()
        b = checks.next_test(n)
        self.assertEqual(b["threshold"], 168_000_000)
        self.assertEqual(b["prior"], 140_000_000)
        self.assertEqual(b["margin"], -2)
        self.assertEqual(b["fcf"], -2_000_000)
        n["financial"]["quarters"][-1]["revenue"] = 50_000_000
        b = checks.next_test(n)
        self.assertEqual(b["growth"], -50)
        self.assertEqual(b["threshold"], 140_000_000)
        n["industry"]["key"] = "finance"
        self.assertNotIn("margin", checks.next_test(n))
        self.assertNotIn("fcf", checks.next_test(n))

    def test_missing_or_stale_quarter_does_not_create_a_threshold(self):
        n = sample()
        for k in ("blocked", "waiting", "mismatch", "newer", "aged"):
            self.assertFalse(checks.next_test(dict(n, financial=dict(n["financial"], **{k: True}))))
        self.assertFalse(checks.next_test(sample(4)))
        n["financial"]["quarters"][1]["end"] = "2026-01-30"
        self.assertFalse(checks.next_test(n))
        n = sample()
        n["financial"]["quarters"][0]["revenue"] = 0
        self.assertFalse(checks.next_test(n))

    def test_exact_period_and_latest_confirmed_outlook_only(self):
        n = sample()
        b = checks.next_test(n)
        target = dict(
            issued="2026-11-10",
            end="2026-12-31",
            state="pending",
            url=event()["url"],
            linked=True,
            low=170,
            high=175,
        )
        n["goals"] = {"quarter": dict(latest=[target])}
        self.assertEqual(checks.guidance(n, b)["position"], "below")
        target["revisions"] = [dict(target, low=154, high=163)]
        guidance = checks.guidance(n, b)
        self.assertEqual(guidance["position"], "above")
        self.assertEqual(guidance["lowGrowth"], 10)
        self.assertFalse(checks.guidance(n, dict(b, currency="KRW")))
        target["revisions"][0]["high"] = 173
        self.assertEqual(checks.guidance(n, b)["position"], "within")
        target["revisions"][0]["linked"] = False
        self.assertFalse(checks.guidance(n, b))
        target.pop("revisions")
        target["end"] = "2027-03-31"
        self.assertFalse(checks.guidance(n, b))

    def test_freeze_before_close_then_compare_and_remember_once(self):
        base = {}
        n = sample()
        self.assertFalse(checks.compare(n, base, STAMP))
        saved = copy.deepcopy(base)
        self.assertFalse(checks.compare(n, base, STAMP + dt.timedelta(days=3)))
        self.assertEqual(saved, base)
        later = sample(6)
        after = STAMP + dt.timedelta(days=48)
        change = checks.compare(later, base, after)
        self.assertEqual(change["kind"], "benchmark")
        result = later["priorTest"]
        self.assertEqual(result["gap"], 7.14)
        self.assertEqual(result["fcf"], 6_000_000)
        self.assertEqual(result["margin"], 6)
        self.assertEqual(base["previousTest"], saved["nextTest"])
        self.assertFalse(checks.compare(sample(6), base, after + dt.timedelta(minutes=30)))
        self.assertEqual(base["nextTest"]["end"], "2026-12-31")
        later["financial"]["quarters"][-1]["revenue"] = 170_000_000
        self.assertEqual(checks.compare(later, base, after + dt.timedelta(days=1))["kind"], "benchmark")
        self.assertTrue(later["revisedTest"])

    def test_no_retroactive_score_or_mixed_period(self):
        before = sample()
        later = sample(6)["financial"]
        base = {}
        checks.compare(before, base, STAMP + dt.timedelta(days=10))
        self.assertFalse(checks.outcome(later, base["nextTest"]))
        base = {}
        checks.compare(before, base, STAMP)
        self.assertFalse(checks.outcome(dict(later, currency="KRW"), base["nextTest"]))
        self.assertFalse(checks.outcome(dict(later, quarters=later["quarters"][2:]), base["nextTest"]))
        for i in (0, 1, 4):
            different = copy.deepcopy(later)
            different["quarters"][i]["revenue"] += 1
            self.assertFalse(checks.outcome(different, base["nextTest"]))

    def test_goal_comparison_is_stable_when_actual_fiscal_date_replaces_quarter_label(self):
        target = dict(
            issued="2026-08-05",
            fiscal="2026-09-30",
            end="2026-09-30",
            low=300,
            high=304,
            state="pending",
            url=event()["url"],
        )

        def capture(x):
            return watch_history.goal_snapshot(dict(goals={"quarter": dict(latest=[x])}))

        old = capture(target)
        new = capture(dict(target, end="2026-10-02", state="above", actual=305.01))
        diff = watch_history.compare_goals(new, old)
        self.assertEqual(len(diff), 1)
        self.assertIn("2026년 3분기 실제 매출", diff[0]["text"])
        self.assertIn("최초 목표 상단 초과", diff[0]["text"])
