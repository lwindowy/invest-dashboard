import datetime as dt
import unittest
import uuid
from unittest.mock import Mock, patch

import launches as l


NOW = l.instant("2026-12-19T21:00:00Z")


def launch(i, net="2026-12-20T17:31:30Z", precision="Minute", status="Go for Launch"):
    return dict(id=str(uuid.UUID(int=i)), name="Test vehicle | Sample",
                net=net, net_precision=dict(name=precision), status=dict(name=status))


def payload(*rows):
    return dict(count=len(rows), results=list(rows))


class ScheduleTests(unittest.TestCase):
    def test_only_dated_launches_are_in_calendar(self):
        rows = l.parse(payload(
            launch(1, "2026-12-19T20:00:00Z"), launch(2, status="Launch Successful"),
            launch(3, status="To Be Determined"), launch(4, precision="Month"),
            launch(5, precision="Hour", status="To Be Confirmed"),
            launch(6, "2026-12-20T15:00:00Z"), launch(7, "2027-01-30T16:00:00Z"),
            launch(8, status="On Hold"), launch(9, precision="Day")), NOW)
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]["date"], rows[0]["local"]), ("2026-12-21","한국 00:00"))
        self.assertEqual((rows[1]["timing"], rows[1]["local"]), ("확인 중","한국 02시대"))

    def test_request_limits_failure_backoff_and_expiration(self):
        getter = Mock(return_value=payload(launch(1),launch(2,"2026-12-19T23:00:00Z")))
        warn = Mock()
        first = l.update({}, NOW, warn, getter)
        def later(old, hours):
            return l.update(dict(launches=old), NOW+dt.timedelta(hours=hours), warn, getter)
        self.assertEqual(len(first["rows"]), 2)
        self.assertEqual(len(later(first, 3)["rows"]), 1)
        getter.assert_called_once()
        getter.side_effect = TimeoutError()
        stale = later(first, 6)
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["checked"], first["checked"])
        self.assertEqual(later(stale, 6.5), stale)
        self.assertEqual(getter.call_count, 2)
        warn.assert_called_once()
        self.assertNotIn("rows", later(stale,24))

    def test_duplicate_missing_timezone_and_invalid_id(self):
        for obj in (payload(launch(1),launch(1)), payload(launch(1,"2026-12-21")),
                    payload(dict(launch(1),id="x")), {"count":50, "results":[]}):
            with self.assertRaises(ValueError):
                l.parse(obj, NOW)

    @patch("launches.requests.get")
    def test_single_list_request_without_credentials(self, get):
        get.return_value.json.return_value = payload()
        self.assertEqual(l.fetch(), payload())
        get.assert_called_once()
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["hide_recent_previous"], "true")
        self.assertEqual(params["limit"], 50)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
