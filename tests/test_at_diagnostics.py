"""The access diagnostic for the Austrian EU database (scripts/diagnostics/at_access.py), without network.

The HTTP requests must be the production client's own, sent without its retry, at most five, at least
four seconds apart, and the diagnostic must stop at access limitation signals.
"""

import json
import unittest
from email.message import Message
from unittest.mock import patch

from test_parlament_at import ROBOTS, page, result, row

from scripts.diagnostics import at_access as diag
from scripts.monitor.sources import parlament_at as at


class Response:
    def __init__(self, status, body, ctype):
        self.status, self.body = status, body
        self.headers = Message()
        self.headers["Content-Type"] = ctype

    def read(self, limit):
        return self.body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    """Answers in order; records every request (URL, method, User-Agent, body, timeout)."""

    def __init__(self, answers):
        self.answers, self.sent = list(answers), []

    def open(self, req, timeout=None):
        self.sent.append((req.full_url, req.get_method(), req.get_header("User-agent"), req.data, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Diagnostic(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.sleeps = []
        stubs = [
            patch.object(diag, "dns", return_value={"order": [], "elapsed_s": 0, "IPv4": {}, "IPv6": {}}),
            patch.object(diag, "tcp", return_value=[]),
            patch.dict(diag.os.environ, {v: "" for v in diag.PROXY_VARS}),
            patch.object(diag.time, "monotonic", lambda: self.now),
            patch.object(diag.time, "sleep", self.sleep),
            patch.object(diag, "Timing", lambda: type("T", (), {"current": None})()),
        ]
        for s in stubs:
            s.start()
            self.addCleanup(s.stop)

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def run_with(self, answers):
        opener = Opener(answers)
        real = diag.production_request

        def production_request(method, url, accept, payload=None):
            _, req, timeout = real(method, url, accept, payload)
            return opener, req, timeout

        with patch.object(diag, "production_request", production_request):
            return diag.run(), opener

    def test_same_request_as_the_production_client(self):
        _, req, timeout = diag.production_request("POST", diag.SEARCH_URL, "application/json", diag.SEARCH_BODY)
        self.assertEqual(req.get_header("User-agent"),
                         "EU-Legislative-Monitor/0.1 (+https://github.com/tborupc-netizen/EU-Legislative-Monitor)")
        self.assertEqual((req.get_method(), timeout), ("POST", 16))
        body = json.loads(req.data)
        self.assertEqual({k: body[k] for k in at.BASE_QUERY}, at.BASE_QUERY)
        self.assertEqual(body["JAMO"], ["2026"])

    def test_three_requests_four_seconds_apart_with_json_checks(self):
        item = page(95971, "WK 14963/26", "Synthetic title")
        search = result([row(95971, "WK 14963/26", "Synthetic title")])
        report, opener = self.run_with([
            Response(200, ROBOTS, "text/plain"),
            Response(200, json.dumps(item).encode(), "application/json"),
            Response(200, json.dumps(search).encode(), "application/json"),
        ])
        self.assertEqual([s[1] for s in opener.sent], ["GET", "GET", "POST"])
        self.assertEqual(opener.sent[1][0], diag.ITEM)
        self.assertTrue(all(s[4] == 16 for s in opener.sent))
        waits = [s for s in self.sleeps if s > 0]  # the client's own interval sleep is 0 when capturing
        self.assertEqual(waits, [4.0, 4.0])
        self.assertEqual(report["http"][1]["validation"]["expected_json"], True)
        self.assertEqual(report["http"][2]["validation"], {"expected_json": True, "count": 1, "pages": 1, "rows": 1})
        self.assertIn("| GET robots.txt |", diag.markdown(report))

    def test_challenge_page_is_not_accepted_as_json_and_stops(self):
        challenge = b"<html><title>Browser check</title>captcha</html>"
        report, opener = self.run_with([Response(200, ROBOTS, "text/plain"), Response(200, challenge, "text/html")])
        self.assertEqual(len(opener.sent), 2)
        self.assertEqual(report["http"][1]["validation"]["expected_json"], False)
        self.assertEqual(report["http"][1]["signals"]["challenge_markers"], ["Browser check", "captcha"])
        self.assertIn("stopped", report)

    def test_rate_limit_stops_without_retry(self):
        error = diag.HTTPError(at.ROBOTS, 429, "Too Many Requests", Message(), None)
        error.headers["Retry-After"] = "120"
        error.read = lambda n=-1: b""
        report, opener = self.run_with([error])
        self.assertEqual(len(opener.sent), 1)
        self.assertEqual((report["http"][0]["http"], report["http"][0]["signals"]["retry-after"]), (429, "120"))
        self.assertTrue(report["http"][0]["access_limited"])

    def test_network_error_is_recorded_once_and_nothing_else_is_sent(self):
        unreachable = diag.URLError(OSError(101, "Network is unreachable"))
        report, opener = self.run_with([unreachable])
        self.assertEqual(len(opener.sent), 1)
        self.assertEqual(report["http"][0]["network_error"]["errno"], 101)
        self.assertIn("stopped", report)

    def test_proxy_means_no_http(self):
        with patch.dict(diag.os.environ, {"HTTPS_PROXY": "http://proxy.invalid:8080"}):
            report, opener = self.run_with([])
        self.assertEqual(opener.sent, [])
        self.assertIn("http_skipped", report)

    def test_python_reports_the_last_connection_error(self):
        # The basis for reading "[Errno 101]" in the production run as the last of several attempts.
        self.assertTrue(diag.environment()["create_connection_raises_last_error"])


if __name__ == "__main__":
    unittest.main()
