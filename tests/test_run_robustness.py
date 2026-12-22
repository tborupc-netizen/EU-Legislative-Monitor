"""Operational robustness after production run 47788094253 (7 December 2026).

Synthetic data only, no network: the RSS number grammar for declassified versions, the circuit
breaker for the Austrian EU database and the internal time budget. Nothing queued may be lost.
"""

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from test_monitor import CASE as RSS_CASE
from test_monitor import PDF, PROOF, REF, Reply, small_pdf
from test_parlament_at import CASE, ITEMS, AtCase, Scripted, searches
from test_phase_1b import Download

from scripts.monitor import deadline, measurement, pdf, report
from scripts.monitor.http import SourceError
from scripts.monitor.model import Batch, reference
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.sources import rss, wk_lists
from scripts.monitor.store import Store
from scripts.monitor.targets import Study

UNREACHABLE = "<urlopen error [Errno 101] Network is unreachable>"
LD = "https://data.consilium.europa.eu/doc/document/{}/en/pdf"


def item(guid, title, link=""):
    return (f"<item><guid>{guid}</guid><title>{title}</title><link>{link}</link>"
            f"<description>Synthetic file {RSS_CASE}</description></item>")


class DeclassifiedRssNumbers(unittest.TestCase):
    """The four titles that the production feed parser rejected (x 10 cases = 40 report lines)."""

    TITLES = {
        "ST 16537 2026 INIT": "ST-16537-2026-INIT",
        "ST 16537 2026 ADD 1": "ST-16537-2026-ADD-1",
        "ST 16537 2026 DCL 1": "ST-16537-2026-DCL-1",
        "ST 16537 2026 ADD 1 DCL 1": "ST-16537-2026-ADD-1-DCL-1",
        "ST 16538 2026 DCL 1": "ST-16538-2026-DCL-1",
        "WK 16138 2023 REV 2 DCL 1": "WK-16138-2023-REV-2-DCL-1",
    }

    def feed(self, extra=""):
        items = "".join(item(i, t, LD.format(p)) for i, (t, p) in enumerate(self.TITLES.items()))
        return f'<rss xmlns:a="http://www.w3.org/2005/Atom"><channel>{items}{extra}</channel></rss>'.encode()

    def test_declassified_versions_parse_as_separate_versions(self):
        b = Batch(observed="2026-12-07T09:15:56+00:00")
        rss.feed(b, Reply(self.feed()), "documents", RSS_CASE, [], [], set(), {}, date(2026, 12, 7))
        self.assertEqual([c for c in b.checks if c.get("unparsed")], [])
        versions = {key for kind, key, _, _ in b.facts if kind == "version"}
        # Every version keeps its own key: a declassification is never merged into INIT or ADD 1.
        self.assertEqual(versions, {"ST 16537/2026 INIT", "ST 16537/2026 ADD 1", "ST 16537/2026 DCL 1",
                                    "ST 16537/2026 ADD 1 DCL 1", "ST 16538/2026 DCL 1",
                                    "WK 16138/2023 REV 2 DCL 1"})
        # The listed English PDF belongs to the declassified version itself.
        languages = {key: v["url"] for kind, key, _, v in b.facts if kind == "language"}
        self.assertEqual(languages["ST 16537/2026 ADD 1 DCL 1@en"], LD.format("ST-16537-2026-ADD-1-DCL-1"))
        self.assertEqual(languages["ST 16537/2026 INIT@en"], LD.format("ST-16537-2026-INIT"))
        self.assertEqual(reference("ST 16537 2026 DCL 1", document_feed=True).base,
                         reference("ST 16537 2026 INIT").base)

    def test_feed_window_members_carry_declassified_versions(self):
        members = rss.members(rss.read(Reply(self.feed()), "documents"))
        self.assertEqual(sum(not m[2] for m in members), 0)
        self.assertIn("ST 16537/2026 ADD 1 DCL 1", {m[2] for m in members})

    def test_unknown_suffix_is_still_reported_not_guessed(self):
        b = Batch(observed="2026-12-07T09:15:56+00:00")
        xml = self.feed(item("x", "ST 16539 2026 XYZ 1"))
        rss.feed(b, Reply(xml), "documents", RSS_CASE, [], [], set(), {}, date(2026, 12, 7))
        self.assertEqual([c["unparsed"] for c in b.checks if c.get("unparsed")], ["ST 16539 2026 XYZ 1"])
        self.assertNotIn("ST 16539/2026 INIT", {key for kind, key, _, _ in b.facts if kind == "version"})


class Unreachable(Scripted):
    """Every request after robots.txt fails without an HTTP response, as on 7 December 2026."""

    def __init__(self, batch, searches, items, down=True):
        super().__init__(batch, searches, items)
        self.down = down  # True, or a set of item paths that fail

    def _drop(self, source, url):
        self.batch.check(source, url, "failed", http=None, error=UNREACHABLE, attempt=2)
        raise SourceError(UNREACHABLE)

    def get(self, source, url, accept, limit=5_000_000):
        path = url.removeprefix(at.ROOT).removesuffix("?json=TRUE")
        if url != at.ROBOTS and (self.down is True or path in self.down):
            self.calls.append(("GET", url))
            self._drop(source, url)
        return super().get(source, url, accept, limit)

    def post_json(self, source, url, payload, limit=5_000_000):
        if self.down is True:
            self.calls.append(("POST", payload["JAMO"][0]))
            self._drop(source, url)
        return super().post_json(source, url, payload, limit)


class AustrianCircuitBreaker(AtCase):
    def network_calls(self, client):
        return [c for c in client.calls if c != ("GET", at.ROBOTS)]

    def test_outage_stops_after_limit_and_loses_nothing(self):
        batch = Batch(observed="2026-12-01T06:00:00+00:00")
        client = Unreachable(batch, searches(), ITEMS)
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "blocked")
        self.assertIn("netværksfejl i træk", outcome.reason)
        self.assertEqual(len(self.network_calls(client)), at.NETWORK_FAILURE_LIMIT)
        self.assertEqual([c["status"] for c in batch.checks if c["status"] == "blocked"], ["blocked"])
        # The planned searches stay in the permanent queue, none is marked complete.
        tasks = self.store.db.execute("SELECT state FROM parlament_at_tasks").fetchall()
        self.assertTrue(tasks)
        self.assertNotIn("complete", {t[0] for t in tasks})
        # The next run with a working network finds what the outage postponed.
        self.run_at(historical=False)
        links = {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertTrue({"WK 900/2026 INIT", "ST 12345/2026 INIT"} <= links)

    def test_single_network_failure_between_successes_does_not_stop(self):
        batch = Batch(observed="2026-12-01T06:00:00+00:00")
        client = Unreachable(batch, searches(), ITEMS, down={"/gegenstand/XXVIII/EU/200"})
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "partial")
        state = dict(self.store.db.execute("SELECT item,state FROM parlament_at_pending").fetchall())
        self.assertEqual(state[at.ITEM.format(gp="XXVIII", inr=200)], "failed")  # retried next run

    def test_http_errors_do_not_trip_the_network_breaker(self):
        batch = Batch(observed="2026-12-01T06:00:00+00:00")
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=50)
        transport = at.Transport(batch, settings, Scripted(batch, {}, {}))

        def http_500():
            batch.check(at.SOURCE, at.ROOT, "failed", http=500, error="HTTP Error 500")
            raise SourceError("HTTP Error 500")

        for _ in range(at.NETWORK_FAILURE_LIMIT + 1):
            with self.assertRaises(SourceError) as raised:
                transport._call(at.ROOT, http_500)
            self.assertNotIsInstance(raised.exception, at.Stop)
        self.assertIsNone(transport.stopped)


    def test_gateway_outage_trips_same_breaker_as_network_failure(self):
        batch = Batch()
        settings = at.AtSettings(mode="live", interval=3.0)
        transport = at.Transport(batch, settings, Scripted(batch, {}, {}))

        def unavailable():
            batch.check(at.SOURCE, at.ROOT, "failed", http=503, error="Service unavailable")
            raise SourceError("Service unavailable")

        for _ in range(at.NETWORK_FAILURE_LIMIT - 1):
            with self.assertRaises(SourceError) as raised:
                transport._call(at.ROOT, unavailable)
            self.assertNotIsInstance(raised.exception, at.Stop)
        with self.assertRaises(at.Stop) as raised:
            transport._call(at.ROOT, unavailable)
        self.assertEqual(raised.exception.status, "blocked")


class TimeBudget(AtCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(deadline.clear)

    def test_budget_mechanics(self):
        deadline.clear()
        self.assertFalse(deadline.expired())
        self.assertIsNone(deadline.remaining())
        deadline.start(60)
        self.assertFalse(deadline.expired())
        deadline.start(-1)
        self.assertTrue(deadline.expired())

    def test_austrian_database_starts_nothing_after_the_budget(self):
        deadline.start(-1)
        batch = Batch(observed="2026-12-01T06:00:00+00:00")
        client = Scripted(batch, searches(), ITEMS)
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "budget")
        self.assertEqual([c for c in client.calls if c[0] == "POST"], [])
        self.assertTrue(self.store.db.execute("SELECT count(*) FROM parlament_at_tasks").fetchone()[0])
        deadline.clear()
        self.run_at(historical=False)
        links = {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertIn("WK 900/2026 INIT", links)

    def test_pdf_batch_stops_and_keeps_the_file_queued(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        b = Batch(observed="2026-11-02T10:00:00+00:00")
        b.document(REF, PROOF, access="public", listed_pdf=True)
        b.language(REF, "en", PROOF, "public", url=PDF)
        b.relate("case_document", RSS_CASE, REF.key, PROOF)
        store.apply(b)
        deadline.start(-1)
        client = Download(b, small_pdf(["Header"]))
        self.assertEqual(pdf.auto_index(store, client, [RSS_CASE]), 0)
        self.assertEqual(client.urls, [])
        self.assertEqual(b.checks[-1]["status"], "budget")
        deadline.clear()
        self.assertEqual(pdf.auto_index(store, client, [RSS_CASE]), 1)
        self.assertEqual(client.urls, [PDF])

    def test_wk_lists_not_started_stay_pending(self):
        class Client:
            def json(self, source, url, accept):
                return {"results": {"bindings": [
                    {"alias": {"value": "http://publications.europa.eu/resource/consil/ST_12001_2023_INIT"},
                     "title": {"value": "List of working papers (WK) distributed in the Working Party"},
                     "date": {"value": "2023-01-20"}}]}}

        reads = []
        original = wk_lists.read_list
        wk_lists.read_list = lambda client, ref: reads.append(ref.key)
        self.addCleanup(setattr, wk_lists, "read_list", original)
        deadline.start(-1)
        batch = Batch(observed="2026-12-07T09:15:56+00:00")
        out = wk_lists.collect(batch, self.store, {CASE: Study(None, [], [])}, {CASE: ""}, Client(),
                               wk_lists.WkSettings())
        self.store.apply(batch, hook=lambda db: wk_lists.save(db, out))
        self.assertEqual(reads, [])
        self.assertEqual((out.status, out.backlog.get("time_budget")), ("partial", 1))
        self.assertEqual([tuple(r) for r in self.store.db.execute("SELECT state,attempts FROM wk_lists")],
                         [("pending", 0)])



class Report(unittest.TestCase):
    def test_late_rss_polls_are_one_warning_line_and_expired_budget_is_visible(self):
        self.addCleanup(deadline.clear)
        with tempfile.TemporaryDirectory() as t:
            s = Store(Path(t) / "state.sqlite")
            self.addCleanup(s.db.close)
            deadline.start(-1)
            with patch.object(measurement.Client, "get", side_effect=ValueError("offline")):
                summary = measurement.collect(s, Path(t) / "out", 0)
            self.assertIn("time_budget", {c["source"] for c in summary["problems"]})
            summary["sources"] = [{"source": "rss", "status": "delayed", "url": "u", "feed": f, "error": "delayed_poll"}
                                  for f in ("en/LD", "en/LD", "da/LD")]
            text = measurement.markdown(summary)
        self.assertEqual(text.count("delayed_poll"), 1)
        self.assertIn("på 2 kanaler", text)


if __name__ == "__main__":
    unittest.main()
