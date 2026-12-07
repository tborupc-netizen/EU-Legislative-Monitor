"""Exit status of the four-hourly RSS poll. Pure logic, no database needed."""

import unittest

from scripts.backend.rss_inbox import poll_status


def run(*issues):
    return {f"en/C{i}": {"entries": 500, "issue": issue} for i, issue in enumerate(issues)}


class RssPollStatus(unittest.TestCase):
    def test_clean_poll_is_ok(self):
        self.assertEqual(poll_status(run(None, None)), "ok")

    def test_late_schedule_alone_is_delayed_not_partial(self):
        self.assertEqual(poll_status(run("delayed_poll", "delayed_poll", None)), "delayed")

    def test_real_problems_stay_partial(self):
        for issue in ("no_overlap", "empty_window", "delayed_poll,no_overlap",
                      "skipped_after_access_block", "HTTP 503 for https://example.invalid, retry later"):
            with self.subTest(issue=issue):
                self.assertEqual(poll_status(run("delayed_poll", issue)), "partial")


if __name__ == "__main__":
    unittest.main()
