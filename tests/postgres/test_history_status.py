"""Phase 6E: the published history status is never "complete" while a search or document page is open.

Runs against a real, disposable PostgreSQL database with every migration. The Austrian collection queue
is written to a synthetic checkpoint and published through the ordinary import.
"""

import os
import unittest
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.backend.importer import import_checkpoint
from scripts.monitor.model import Batch, Evidence
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.store import Store
from tests.postgres.fixtures import setup_files

CASE = "2026/0901(COD)"
T1 = "2026-11-01T06:00:00+00:00"
ITEM = "https://www.parlament.gv.at/gegenstand/XXVIII/EU/{}"


@unittest.skipUnless(os.environ.get("MONITOR_TEST_DATABASE_URL"), "Set MONITOR_TEST_DATABASE_URL")
class HistoryStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(admin, autocommit=True)
        cls.name = "eulm_history_" + uuid.uuid4().hex
        cls.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(cls.name)))
        cls.addClassCleanup(cls.cleanup_cluster)
        cls.conn = psycopg.connect(make_conninfo(admin, dbname=cls.name), autocommit=True)
        cls.addClassCleanup(cls.conn.close)
        for path in setup_files():
            with cls.conn.transaction():
                cls.conn.execute(path.read_text())

    @classmethod
    def cleanup_cluster(cls):
        cls.admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(cls.name)))
        cls.admin.close()

    def setUp(self):
        self.conn.execute("BEGIN")
        self.addCleanup(self.conn.execute, "ROLLBACK")
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.sqlite"
        self.store = Store(self.path)
        self.addCleanup(self.store.db.close)

    def publish(self, tasks, pending):
        b = Batch(observed=T1)
        b.add("case", CASE, Evidence("tracker", "https://example.europa.eu/tracker", CASE, "Synthetic"),
              title="Synthetic procedure")
        b.check("tracker", "https://example.europa.eu/tracker", "parsed", case=CASE)
        queue = at.Queue(tasks={(CASE, t.key): t for t in tasks}, pending={(CASE, p.item): p for p in pending})
        self.store.apply(b, hook=lambda db: at.save_queue(db, queue))
        import_checkpoint(self.conn, self.path)
        return self.conn.execute(
            """SELECT complete, tasks, complete_tasks, open_items, searches_with_open_items
               FROM public.monitor_history_status WHERE case_id=%s AND source='parlament_at'""", (CASE,)).fetchone()

    def task(self, key, state, reason="historical", items=(), results_complete=None):
        return at.Task(CASE, key, "term", {"JAMO": ["2025"]}, reason, state, items=list(items), created=T1, updated=T1,
                       results_complete=results_complete)

    def row(self, n, state, task="term:2025:x"):
        return at.Pending(CASE, ITEM.format(n), task, "term", state=state, discovered=T1,
                          result="confirmed" if state == "processed" else None)

    def test_an_open_document_page_keeps_the_history_open(self):
        status = self.publish([self.task("term:2025:x", "items_pending", items=[ITEM.format(1), ITEM.format(2)])],
                              [self.row(1, "processed"), self.row(2, "pending")])
        self.assertEqual(status, (False, 1, 0, 1, 1))

    def test_a_failed_page_keeps_the_history_open(self):
        status = self.publish([self.task("term:2025:x", "items_pending", items=[ITEM.format(1)])],
                              [self.row(1, "failed")])
        self.assertFalse(status[0])
        self.assertEqual(status[3], 1)

    def test_an_open_link_outside_any_search_keeps_the_history_open(self):
        status = self.publish([self.task("term:2025:x", "complete", items=[ITEM.format(1)])],
                              [self.row(1, "processed"), self.row(9, "pending", task=None)])
        self.assertFalse(status[0])
        self.assertEqual(status[3], 1)

    def test_complete_only_when_every_search_and_page_is_done(self):
        status = self.publish(
            [self.task("term:2025:x", "complete", items=[ITEM.format(1)]),
             self.task("term:2026:x", "items_done", reason="current", items=[ITEM.format(2)], results_complete=T1)],
            [self.row(1, "processed"), self.row(2, "processed", task="term:2026:x")])
        self.assertTrue(status[0])
        # A current search counts as done after one complete pass; a historical one only when complete.
        status = self.publish([self.task("term:2025:x", "results_incomplete", items=[ITEM.format(1)])],
                              [self.row(1, "processed")])
        self.assertFalse(status[0])


if __name__ == "__main__":
    unittest.main()
