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
