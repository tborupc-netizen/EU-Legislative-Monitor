"""Phase 6E: one meeting block per case and calendar date. Synthetic registrations from several sources.

Runs against a real, disposable PostgreSQL database with every migration. The fourteen scenarios of the
phase 6E acceptance test are numbered in the test names.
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
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.store import Store
from tests.postgres.fixtures import setup_files

CASE, OTHER = "2026/0901(COD)", "2025/0777(COD)"
T1, T2, T3 = "2026-11-01T06:00:00+00:00", "2026-11-02T06:00:00+00:00", "2026-11-03T06:00:00+00:00"


def ev(source, locator="x", basis="Synthetic source registration"):
    return Evidence(source, f"https://example.europa.eu/{source}/{locator}", locator, basis)


def doc(key):
    return reference(key, document_feed=True)


def meeting(b, key, source, date, body, case=CASE, level="confirmed", docs=(), status=None, **extra):
    b.add("meeting", key, ev(source, key), date=date, body=body, title=body, status=status, **extra)
    b.relate("case_meeting", case, key, ev(source, key), level)
    for d in docs:
        ref = doc(d)
        b.document(ref, ev(source, d), title="Synthetic paper " + d, date="2026-10-01")
        b.relate("case_document", case, ref.key, ev(source, d))
        b.relate("meeting_document", key, ref.key, ev(source, key + d))


@unittest.skipUnless(os.environ.get("MONITOR_TEST_DATABASE_URL"), "Set MONITOR_TEST_DATABASE_URL")
class MeetingBlocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(admin, autocommit=True)
        cls.name = "eulm_blocks_" + uuid.uuid4().hex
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

    def publish(self, build, observed=T1):
        b = Batch(observed=observed)
        for case in (CASE, OTHER):
            b.add("case", case, ev("tracker", case), title="Synthetic procedure " + case)
        b.check("tracker", "https://example.europa.eu/tracker", "parsed", case=CASE)
        build(b)
        _, changes = self.store.apply(b)
        import_checkpoint(self.conn, self.path)
        return changes

    def rows(self, query, args=()):
        self.conn.execute("SET LOCAL ROLE authenticated")
        try:
            cur = self.conn.execute(query, args)
            names = [c.name for c in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]
        finally:
            self.conn.execute("RESET ROLE")

    def blocks(self, case=CASE):
        return self.rows("SELECT * FROM public.monitor_meeting_blocks WHERE case_id=%s ORDER BY meeting_date NULLS LAST,block_id",
                         (case,))

    def documents(self, block):
        return self.rows("SELECT * FROM public.monitor_meeting_block_documents WHERE block_id=%s ORDER BY version_id", (block,))

    def test_01_three_sources_same_case_and_date_are_one_block(self):
        self.publish(lambda b: (
            meeting(b, "event:2026_901.2026-11-17_DELIB_WP_byCONSIL", "tracker", "2026-11-17", "Working party"),
            meeting(b, "mpo:1001", "rss", "2026-11-17", "WP on Competitiveness and Growth (Public Procurement)", level="possible"),
            meeting(b, "at:WWVERG:2026-11-17", "parlament_at", "2026-11-17",
                    "Working Party on Competitiveness and Growth (Public Procurement)", level="probable"),
        ))
        blocks = self.blocks()
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["registration_count"], 3)
        self.assertEqual(blocks[0]["body_count"], 1)
        self.assertEqual(blocks[0]["confidence"], "confirmed")
        self.assertEqual(blocks[0]["block_id"], CASE + "@2026-11-17")

    def test_02_different_meeting_ids_for_one_treatment_keep_both_sources(self):
        self.publish(lambda b: (
            meeting(b, "event:2026_901.2026-11-20_DELIB_byCONSIL", "tracker", "2026-11-20", "Council"),
            meeting(b, "council:147833", "rss", "2026-11-20", "Competitiveness Council (Internal market and industry)",
                    level="probable"),
        ))
        [block] = self.blocks()
        [body] = block["bodies"]
        self.assertEqual(body["name"], "Competitiveness Council (Internal market and industry)")
        self.assertEqual({r["meeting_id"] for r in body["registrations"]},
                         {"event:2026_901.2026-11-20_DELIB_byCONSIL", "council:147833"})
        self.assertEqual({s for r in body["registrations"] for s in r["sources"]}, {"tracker", "rss"})

    def test_03_and_04_documents_from_two_sources_are_united_without_duplicates(self):
        five = [f"WK {n} 2026 INIT" for n in range(100, 105)]
        three = [f"WK {n} 2026 INIT" for n in range(200, 203)]
        self.publish(lambda b: (
            meeting(b, "mpo:2001", "meeting", "2026-11-18", "Working Party on Synthetic Markets", docs=five),
            meeting(b, "at:WPSYN:2026-11-18", "parlament_at", "2026-11-18", "Working Party on Synthetic Markets",
                    docs=three + five[:2]),
        ))
        [block] = self.blocks()
        docs = self.documents(block["block_id"])
        self.assertEqual(len(docs), 8)
        self.assertEqual(len({d["version_id"] for d in docs}), 8)
        shared = next(d for d in docs if d["version_id"] == "WK 100/2026 INIT")
        self.assertEqual(shared["meeting_ids"], ["at:WPSYN:2026-11-18", "mpo:2001"])

    def test_05_two_revisions_are_one_base_with_both_versions(self):
        self.publish(lambda b: meeting(b, "mpo:3001", "meeting", "2026-11-19", "Working Party on Synthetic Markets",
                                       docs=["WK 300 2026 INIT", "WK 300 2026 REV 1"]))
        [block] = self.blocks()
        docs = self.documents(block["block_id"])
        self.assertEqual({d["base_id"] for d in docs}, {"WK 300/2026"})
        self.assertEqual([d["version_label"] for d in docs], ["INIT", "REV 1"])

    def test_06_confirmed_and_possible_on_one_date_keep_their_own_levels(self):
        self.publish(lambda b: (
            meeting(b, "event:2026_901.2026-11-21_DELIB_WP_byCONSIL", "tracker", "2026-11-21", "Working party",
                    docs=["WK 400 2026 INIT"]),
            meeting(b, "mpo:4001", "rss", "2026-11-21", "Coreper 1 - Permanent Representatives Committee",
                    level="possible"),
        ))
        [block] = self.blocks()
        self.assertEqual(block["confidence"], "confirmed")
        levels = {body["key"]: body["confidence"] for body in block["bodies"]}
        self.assertEqual(levels, {"wp": "confirmed", "coreper:1": "possible"})
        registration = next(r for body in block["bodies"] for r in body["registrations"] if r["meeting_id"] == "mpo:4001")
        self.assertEqual(registration["confidence"], "possible")

    def test_07_working_party_and_coreper_same_day_are_one_block_with_two_bodies(self):
        self.publish(lambda b: (
            meeting(b, "mpo:5001", "meeting", "2026-11-25", "Working Party on Synthetic Markets", docs=["WK 500 2026 INIT"]),
            meeting(b, "mpo:5002", "meeting", "2026-11-25", "Coreper 1 - Permanent Representatives Committee",
                    docs=["ST 5000 2026 INIT"]),
        ))
        [block] = self.blocks()
        self.assertEqual(block["body_count"], 2)
        self.assertEqual({b["key"] for b in block["bodies"]}, {"wp:syntheticmarkets", "coreper:1"})
        docs = {d["version_id"]: d["meeting_ids"] for d in self.documents(block["block_id"])}
        # Each body keeps its own document relations; they are not claimed to be one physical meeting.
        self.assertEqual(docs, {"WK 500/2026 INIT": ["mpo:5001"], "ST 5000/2026 INIT": ["mpo:5002"]})

    def test_08_same_body_on_two_dates_are_two_blocks(self):
        self.publish(lambda b: (
            meeting(b, "mpo:6001", "meeting", "2026-11-26", "Working Party on Synthetic Markets"),
            meeting(b, "mpo:6002", "meeting", "2026-11-27", "Working Party on Synthetic Markets"),
        ))
        self.assertEqual([b["meeting_date"].isoformat() for b in self.blocks()], ["2026-11-26", "2026-11-27"])

    def test_09_one_meeting_for_two_cases_appears_under_both(self):
        def build(b):
            meeting(b, "mpo:7001", "meeting", "2026-11-28", "Coreper 1 - Permanent Representatives Committee",
                    docs=["CM 7000 2026 INIT"])
            b.relate("case_meeting", OTHER, "mpo:7001", ev("meeting", "mpo:7001"), "confirmed")
        self.publish(build)
        self.assertEqual(len(self.blocks(CASE)), 1)
        self.assertEqual([b["block_id"] for b in self.blocks(OTHER)], [OTHER + "@2026-11-28"])

    def test_10_moved_and_cancelled_meetings(self):
        self.publish(lambda b: meeting(b, "mpo:8001", "meeting", "2026-12-08", "Working Party on Synthetic Markets"))
        changes = self.publish(lambda b: meeting(b, "mpo:8001", "meeting", "2026-12-10", "Working Party on Synthetic Markets"),
                               observed=T2)
        self.assertIn("meeting_moved", {c[0] for c in changes})
        [block] = self.blocks()
        self.assertEqual(block["meeting_date"].isoformat(), "2026-12-10")
        registration = block["bodies"][0]["registrations"][0]
        self.assertEqual(registration["moved_from"], ["2026-12-08"])
        self.publish(lambda b: meeting(b, "mpo:8001", "meeting", "2026-12-10", "Working Party on Synthetic Markets",
                                       status="cancelled"), observed=T3)
        [block] = self.blocks()
        self.assertEqual(block["timing"], "cancelled")

    def test_10b_a_cancelled_registration_does_not_cancel_a_held_meeting(self):
        self.publish(lambda b: (
            meeting(b, "mpo:8101", "meeting", "2026-11-12", "Working Party on Synthetic Markets", status="cancelled"),
            meeting(b, "mpo:8102", "meeting", "2026-11-12", "Coreper 1 - Permanent Representatives Committee"),
        ))
        [block] = self.blocks()
        self.assertEqual(block["timing"], "past")
        self.assertTrue(block["has_cancelled"])

    def test_11_a_procedure_event_does_not_invent_a_meeting(self):
        self.publish(lambda b: meeting(b, "event:2026_901.2026-11-29_DELIB_byCONSIL", "tracker", "2026-11-29", "Council"))
        [block] = self.blocks()
        self.assertFalse(block["meeting_evidence"])
        self.assertEqual(block["bodies"][0]["registrations"][0]["kind"], "procedure_event")
        self.assertIsNone(block["bodies"][0]["registrations"][0]["meeting_number"])

    def test_12_undated_registrations_are_never_merged(self):
        self.publish(lambda b: (
            meeting(b, "mpo:9001", "meeting", None, "Working Party on Synthetic Markets"),
            meeting(b, "mpo:9002", "meeting", None, "Working Party on Synthetic Markets"),
        ))
        blocks = self.blocks()
        self.assertEqual(len(blocks), 2)
        self.assertEqual({b["timing"] for b in blocks}, {"undated"})

    def test_13_repeated_collection_adds_no_block_and_no_change(self):
        def build(b):
            meeting(b, "mpo:1101", "meeting", "2026-11-30", "Working Party on Synthetic Markets", docs=["WK 1100 2026 INIT"])
        self.publish(build)
        before = self.blocks()
        changes = self.publish(build, observed=T2)
        self.assertEqual([c for c in changes if c[0].startswith("new_meeting") or c[0] == "meeting_moved"], [])
        self.assertEqual(self.blocks(), before)

    def test_14_a_new_source_adds_a_document_to_the_known_block(self):
        self.publish(lambda b: meeting(b, "mpo:1201", "meeting", "2026-12-01", "Working Party on Synthetic Markets",
                                       docs=["WK 1200 2026 INIT"]))
        self.publish(lambda b: meeting(b, "at:WPSYN:2026-12-01", "parlament_at", "2026-12-01",
                                       "Working Party on Synthetic Markets", level="probable", docs=["WK 1201 2026 INIT"]),
                     observed=T2)
        [block] = self.blocks()
        self.assertEqual({d["version_id"] for d in self.documents(block["block_id"])},
                         {"WK 1200/2026 INIT", "WK 1201/2026 INIT"})
        self.assertEqual(block["registration_count"], 2)

    def test_limite_is_a_marking_and_not_an_access_status(self):
        def build(b):
            ref = doc("WK 1400 2026 INIT")
            b.document(ref, ev("parlament_at", "wk1400"), title="Synthetic note", markings=["LIMITE"], access="unknown")
            b.relate("case_document", CASE, ref.key, ev("parlament_at", "wk1400"))
        self.publish(build)
        [row] = self.rows("SELECT access::text,markings FROM public.monitor_versions WHERE version_id='WK 1400/2026 INIT'")
        self.assertEqual((row["access"], row["markings"]), ("unknown", ["LIMITE"]))

    def test_no_relation_is_lost_by_consolidation(self):
        five = [f"WK {n} 2026 INIT" for n in range(1300, 1305)]
        self.publish(lambda b: (
            meeting(b, "mpo:1301", "meeting", "2026-11-05", "Working Party on Synthetic Markets", docs=five[:3]),
            meeting(b, "mpo:1302", "rss", "2026-11-05", "Coreper 1 - Permanent Representatives Committee", docs=five[2:]),
            meeting(b, "mpo:1303", "meeting", None, "Working Party on Synthetic Markets", docs=five[:1]),
        ))
        source = self.rows("""SELECT count(*) AS n FROM public.monitor_meeting_documents WHERE case_id=%s""", (CASE,))[0]["n"]
        united = self.rows("""SELECT coalesce(sum(cardinality(meeting_ids)),0) AS n FROM public.monitor_meeting_block_documents
                              WHERE case_id=%s""", (CASE,))[0]["n"]
        self.assertEqual(source, united)
        registrations = self.rows("SELECT count(*) AS n FROM public.monitor_meeting_registrations WHERE case_id=%s", (CASE,))[0]["n"]
        self.assertEqual(registrations, sum(b["registration_count"] for b in self.blocks()))


if __name__ == "__main__":
    unittest.main()
