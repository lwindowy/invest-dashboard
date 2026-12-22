import subprocess
import unittest
from unittest.mock import Mock, patch

import pages_ready as pages


class PagesAvailability(unittest.TestCase):
    def test_zero_results_then_right_id_does_not_repeat_a_deployment(self):
        current = dict(id=20, name="github-pages", expired=False, size_in_bytes=5_000_000)
        calls = []
        fetch = Mock(side_effect=[[], [dict(current, id=19)], [dict(current, size_in_bytes=0)], [current]])
        self.assertTrue(pages.wait_for("20", fetch=fetch, pause=calls.append))
        self.assertEqual(calls, list(pages.DELAYS))

    def test_separate_metadata_service_can_be_late_without_blocking_pages(self):
        calls = []
        self.assertFalse(
            pages.wait_for("20", fetch=Mock(side_effect=subprocess.TimeoutExpired("gh", 5)), pause=calls.append)
        )
        self.assertLess(sum(calls) + 5 * len(calls), 60)

    def test_missing_id_and_expired_current_files_are_errors(self):
        for artifact_id in ("", "0", "-1", "NaN"):
            with self.assertRaises(ValueError):
                pages.wait_for(artifact_id, pause=Mock())
        for item in (dict(id=1, name="other"), dict(id=1, name="github-pages", expired=True)):
            with self.assertRaises(ValueError):
                pages.wait_for("1", fetch=lambda: [item], pause=Mock())

    @patch.dict("os.environ", GITHUB_REPOSITORY="owner/example", GITHUB_RUN_ID="555")
    @patch("subprocess.run")
    def test_only_checks_metadata_for_the_active_run(self, run):
        run.return_value.stdout = b'{"artifacts":[]}'
        self.assertEqual(pages.listing(), [])
        self.assertEqual(
            run.call_args.args[0],
            ["gh", "api", "repos/owner/example/actions/runs/555/artifacts?name=github-pages&per_page=100"],
        )
