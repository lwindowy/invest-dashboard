import datetime as dt
import unittest
from unittest.mock import patch

import requests
import fetch_data as fetch


def response(code):
    result = requests.Response()
    result.status_code = code
    result._content = b"date,value\n2026-11-01,2\n2026-12-01,3\n"
    return result


class FredFailureTests(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(fred={}, today=dt.date(2026, 12, 20),
                        prev={"series": {"B": dict(value=0, asof="2026-12-17")}})
        self.series = {k: dict(name=k, id=k, source="fred", freq="M") for k in "ABC"}
        errors = patch.object(fetch, "errors", [])
        errors.start()
        self.addCleanup(errors.stop)

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.requests.get")
    def test_forbidden_keeps_success_and_prior_zero(self, get, sleep):
        get.side_effect = [response(200), response(403)]
        fetch.fetch_fred_batch(self.ctx, self.series)
        rows, history = fetch.build_series(self.ctx, self.series)
        self.assertEqual(get.call_count, 2)
        sleep.assert_not_called()
        self.assertEqual(rows["A"]["value"], 3)
        self.assertEqual(set(history), {"A"})
        self.assertTrue(rows["B"]["stale"])
        self.assertEqual((rows["B"]["value"], rows["B"]["asof"]), (0, "2026-12-17"))
        self.assertIsNone(rows["C"]["value"])
        self.assertTrue(rows["C"]["error"])
        self.assertEqual(len(fetch.errors), 1)

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.requests.get")
    def test_throttle_does_not_disable_next_run(self, get, sleep):
        get.side_effect = [response(429), response(200)]
        fetch.fetch_fred_batch(self.ctx, self.series)
        self.assertFalse(self.ctx["fred"])
        fresh = dict(fred={})
        fetch.fetch_fred_batch(fresh, ["B"])
        self.assertIn("B", fresh["fred"])
        sleep.assert_not_called()

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.requests.get")
    def test_transient_error_can_recover(self, get, sleep):
        get.side_effect = [response(503), response(200)]
        fetch.fetch_fred_batch(self.ctx, ["A"])
        self.assertIn("A", self.ctx["fred"])
        sleep.assert_called_once_with(3)

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.requests.get")
    def test_release_page_refusal_does_not_invalidate_observations(self, get, sleep):
        self.ctx["prev"]["series"]["C"] = {"next_release": "2026-12-23"}
        get.side_effect = [response(200), response(200), response(200), response(403)]
        fetch.fetch_fred_batch(self.ctx, self.series)
        rows, history = fetch.build_series(self.ctx, self.series)
        self.assertEqual(get.call_count, 4)
        self.assertEqual(len(history), 3)
        self.assertEqual(rows["C"]["next_release"], "2026-12-23")
        self.assertIsNone(rows["B"]["next_release"])
        self.assertTrue(all(r["value"] == 3 for r in rows.values()))
        sleep.assert_not_called()

    @patch("fetch_data.requests.get")
    def test_same_release_requested_once_and_past_date_ignored(self, get):
        r = response(200)
        r._content = b"Next Release Date: <b>Dec 19, 2026</b>"
        get.return_value = r
        client = fetch.FredRequests()
        for _ in range(2):
            self.assertIsNone(fetch.next_release("A", None, self.ctx["today"], client))
        self.assertEqual(get.call_count, 1)

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.time.monotonic")
    @patch("fetch_data.requests.get")
    def test_repeated_timeouts_stop_after_a_shared_allowance(self, get, clock, sleep):
        current = 0
        clock.side_effect = lambda: current

        def timeout(url, timeout, **kwargs):
            nonlocal current
            current += timeout
            raise requests.Timeout()
        get.side_effect = timeout
        fetch.fetch_fred_batch(self.ctx, [str(n) for n in range(40)])
        self.assertLessEqual(current + sum(a.args[0] for a in sleep.call_args_list), 90)
        self.assertGreaterEqual(len(self.ctx["fred_skipped"]), 38)

    @patch("fetch_data.time.sleep")
    @patch("fetch_data.requests.get")
    def test_missing_series_does_not_disable_other_releases(self, get, sleep):
        get.side_effect = [response(404), response(200)]
        fetch.fetch_fred_batch(self.ctx, ["A", "B"])
        self.assertEqual(set(self.ctx["fred"]), {"B"})
        sleep.assert_not_called()
