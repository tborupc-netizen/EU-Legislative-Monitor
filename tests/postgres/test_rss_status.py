"""Exit status of the four-hourly RSS poll and its checks in the daily run. Pure logic, no database."""

import unittest
from datetime import datetime

from scripts.backend.rss_inbox import issue_status, poll_checks, poll_status
from scripts.monitor.model import Batch
from scripts.monitor.sources import document_feeds as feeds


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



class Rows:
    """The two read queries of poll_checks: the latest poll per channel, then issues of the last 24 h."""

    def __init__(self, latest, recent_issues):
        self.answers = [latest, recent_issues]

    def execute(self, sql, params=None):
        return self.answers.pop(0)


class DailyRunPollChecks(unittest.TestCase):
    def test_issue_status(self):
        self.assertEqual(issue_status("delayed_poll"), "delayed")
        for issue in ("no_overlap", "delayed_poll,no_overlap", "empty_window", "HTTP 503, retry later"):
            with self.subTest(issue=issue):
                self.assertEqual(issue_status(issue), "partial")

    def test_late_poll_is_a_warning_not_a_problem(self):
        channels = list(feeds.CHANNELS)
        late, broken, stale = channels[:3]
        when = datetime(2026, 12, 7, 2, 0)
        latest = [(c, None, False) for c in channels[3:]] + [
            (late, "delayed_poll", False), (broken, "delayed_poll,no_overlap", False), (stale, None, True)]
        batch = Batch(observed="2026-12-07T09:15:56+00:00")
        poll_checks(Rows(latest, [(late, when, "delayed_poll"), (broken, when, "delayed_poll,no_overlap")]), batch)
        found = sorted((c["feed"], c["status"], c["error"]) for c in batch.checks)
        self.assertEqual(found, sorted([
            (late, "delayed", "delayed_poll"), (late, "delayed", "delayed_poll"),
            (broken, "partial", "delayed_poll,no_overlap"), (broken, "partial", "delayed_poll,no_overlap"),
            (stale, "partial", "missing_recent_poll"),
        ]))


if __name__ == "__main__":
    unittest.main()
