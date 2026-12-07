"""Runs against a real, disposable PostgreSQL database. Host credentials are never fixtures."""

import json
import os
import sqlite3
import unittest
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.backend.importer import import_checkpoint
from tests.postgres.fixtures import setup_files
from scripts.backend.target import PostgresTarget
from scripts.backend.verify import verify_checkpoint
from scripts.monitor.access import files
from scripts.monitor.measurement import collect
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.pdf import Extraction
from scripts.monitor.sources import cellar
from scripts.monitor.store import Store

ROOT = Path(__file__).resolve().parents[2]
CASE, OTHER = "2023/0156(COD)", "2021/0106(COD)"
REF = reference("ST 50 2023 REV 1")
EXTRA = reference("ST 50 2023 ADD 1")
SECRET = reference("ST 999 2023 COR 1")
SOURCE = Evidence(
    "register", "https://www.consilium.europa.eu/en/documents/", "entry", "Explicit case and version"
)
STAMP = "2025-11-28T10:00:00+00:00"
NEXT = "2025-11-29T10:00:00+00:00"
U1, U2 = uuid.UUID(int=1), uuid.UUID(int=2)


def link(ref, lang):
    return f"https://data.consilium.europa.eu/doc/document/ST-{ref.number}-{ref.year}-{ref.version.replace(' ', '-')}/{lang}/pdf"


def seed(state):
    b = Batch(observed=STAMP)
    for c in (CASE, OTHER):
        b.add("case", c, SOURCE, title="Procedure " + c)
    for ref, status in ((REF, "public"), (EXTRA, "public"), (SECRET, "not_public")):
        b.document(
            ref,
            SOURCE,
            access=status,
            date="2023-06-01",
            title=("Restricted minutes" if ref == SECRET else "Agenda"),
        )
        b.relate("case_document", CASE, ref.key, SOURCE)
    b.relate("case_document", OTHER, REF.key, SOURCE)
    for language in ("da", "en"):
        b.language(REF, language, SOURCE, "public", url=link(REF, language))
    for i, conf in enumerate(("confirmed", "probable", "possible")):
        m = "M" + str(i)
        b.add("meeting", m, SOURCE, date="2024-06-01", body="Coreper II", title="Council")
        b.relate("case_meeting", CASE, m, SOURCE, conf)
        if i < 2:
            b.relate("meeting_document", m, REF.key, SOURCE)
    b.feed_windows.append(
        ("documents", STAMP, [("guid", "ST 1/2023", "ST 1/2023 INIT", "public", "2023-02-01")])
    )
    b.check("tracker", SOURCE.url, "parsed", case=CASE)
    state.apply(b)
    for lang, pages in (
        ("en", ["custom authority", "Customs authorities with RED cargo", "blue freight"]),
        ("da", ["danske toldmyndigheder", "en dansk toldmyndighed"]),
    ):
        state.save_text(
            REF.key + "@" + lang,
            link(REF, lang),
            Extraction("indexed", 10, "a" * 64, pages),
            observed=STAMP,
        )
    return b


@unittest.skipUnless(
    os.environ.get("MONITOR_TEST_DATABASE_URL"),
    "Set MONITOR_TEST_DATABASE_URL for disposable PostgreSQL tests",
)
class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(admin, autocommit=True)
        cls.name = "eulm_test_" + uuid.uuid4().hex
        cls.admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(cls.name))
        )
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

    def test_rss_writer_skips_overlapping_writer(self):
        from scripts.backend.rss_inbox import RSS_LOCK, poll

        self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (RSS_LOCK,))
        dsn = make_conninfo(os.environ["MONITOR_TEST_DATABASE_URL"], dbname=self.name)
        with psycopg.connect(dsn, autocommit=True) as concurrent:
            self.assertEqual(poll(concurrent), {"status": "skipped", "reason": "another_rss_poll"})

    def test_document_feed_archive_and_late_case_match(self):
        from scripts.backend.rss_inbox import project_history, save_window
        from scripts.monitor.targets import Study
        from tests.test_document_feeds import item

        case = "2023/0156(COD)"
        channel = "en/THMCOM"
        row = item(case, access="Not public")
        changed = item(case, link="https://data.consilium.europa.eu/doc/document/ST-42-2023-INIT/en/pdf")
        def observe(hour, rows):
            return save_window(self.conn, channel, f"2026-12-01T{hour:02}:00:00+00:00", rows)

        self.conn.execute("SET LOCAL ROLE monitor_collector")
        self.assertIsNone(observe(1, [row]))
        self.assertIsNone(observe(2, [row]))
        self.assertEqual(observe(2, [row]), "already_observed")
        self.assertIn("empty_window", observe(3, []))
        with self.assertRaises(ValueError):
            observe(4, [row, changed])
        self.assertIsNone(observe(4, [changed]))
        self.assertIsNone(observe(5, [row]))
        self.assertIn("no_overlap", observe(6, [{**row, "guid": "other"}]))
        counts = self.conn.execute("""SELECT (SELECT count(*) FROM monitor.rss_payload),
            (SELECT count(*) FROM monitor.rss_appearance),(SELECT count(*) FROM monitor.rss_poll)""").fetchone()
        self.assertEqual(counts, (3, 4, 6))
        self.assertEqual(self.conn.execute("""SELECT overlap,changed FROM monitor.rss_poll
            WHERE channel=%s ORDER BY observed LIMIT 1 OFFSET 3""", (channel,)).fetchone(), (1, 1))
        batch = Batch()
        state = Store(":memory:")
        self.addCleanup(state.db.close)
        project_history(self.conn, batch, {case: Study(None, [], [])}, {case: set()}, state.view())
        state.apply(batch)
        self.assertEqual(state.view()["version"]["ST 42/2023 INIT"]["access"], "not_public")
        self.assertEqual(len(state.view()["relation"]), 1)

    def test_expired_feed_items_stay_matchable_through_the_compact_index(self):
        from scripts.backend.rss_inbox import project_history, prune, save_window
        from scripts.monitor.targets import Study
        from tests.test_document_feeds import item

        case = "2023/0156(COD)"
        channel = "en/THMCOM"
        self.conn.execute("SET LOCAL ROLE monitor_collector")
        self.assertIsNone(save_window(self.conn, channel, "2024-01-01T01:00:00+00:00", [item(case)]))
        self.assertIn("no_overlap", save_window(self.conn, channel, "2024-01-01T05:00:00+00:00",
                                                [{**item(case), "guid": "other", "version": ""}]))
        # The full item left the feed more than 365 days ago and is pruned from the archive.
        prune(self.conn)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM monitor.rss_appearance WHERE guid<>'other'").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM monitor.rss_document_index").fetchone()[0], 1)
        batch = Batch()
        state = Store(":memory:")
        self.addCleanup(state.db.close)
        project_history(self.conn, batch, {case: Study(None, [], [])}, {case: set()}, state.view())
        state.apply(batch)
        self.assertEqual(len(state.view()["relation"]), 1)

    def setUp(self):
        self.conn.execute("BEGIN")
        self.addCleanup(self.conn.execute, "ROLLBACK")
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.sqlite"
        self.state = Store(self.path)
        self.addCleanup(self.state.db.close)
        seed(self.state)
        self.load()

    def load(self):
        return import_checkpoint(self.conn, self.path)

    def scalar(self, query, args=()):
        return self.conn.execute(query, args).fetchone()[0]

    def user(self, uid):
        self.conn.execute("RESET ROLE")
        self.conn.execute("SET LOCAL ROLE authenticated")
        self.conn.execute(
            "SELECT set_config('request.jwt.claims',%s,true)", (json.dumps({"sub": str(uid)}),)
        )

    def headers(self, word=""):
        """Document headers the current role can read (public.monitor_first_pages)."""
        return self.conn.execute(
            """SELECT version_id,language,component,body FROM public.monitor_first_pages
               WHERE body ILIKE %s ORDER BY 1,2,3""",
            ("%" + word + "%",),
        ).fetchall()

    def test_import_rerun_and_pages(self):
        self.assertTrue(self.load()["already_imported"])
        b = Batch(observed=NEXT)
        b.check("cellar", SOURCE.url, "failed", case=CASE)
        self.state.apply(b)
        self.load()
        # Only the first page of each file (its header) is published.
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.text_page"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.feed_member"), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.collection_run"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version"), 3)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM monitor.source_observation"),
            self.state.db.execute("SELECT count(*) FROM facts").fetchone()[0],
        )

    def test_foreign_history_and_integrity(self):
        alt = Store(Path(self.tmp.name) / "other.sqlite")
        self.addCleanup(alt.db.close)
        alt.apply(Batch(observed=NEXT))
        with self.assertRaisesRegex(ValueError, "different collection history"):
            import_checkpoint(self.conn, alt.db)
        with self.assertRaises(psycopg.errors.CheckViolation), self.conn.transaction():
            self.conn.execute("UPDATE monitor.relation SET meeting_id='M1' WHERE kind='case_document'")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.text_page"), 2)

    def test_only_first_page_headers_are_published(self):
        self.user(U1)
        self.assertEqual(
            [(v, lang, body) for v, lang, _, body in self.headers()],
            [(REF.key, "da", "danske toldmyndigheder"), (REF.key, "en", "custom authority")],
        )
        # Later pages of the files never reach PostgreSQL, also from a checkpoint that still has them.
        self.assertEqual(self.headers("cargo"), [])
        self.assertEqual(self.headers("dansk toldmyndighed"), [])
        shared = self.conn.execute(
            "SELECT DISTINCT case_id FROM public.monitor_case_first_pages WHERE version_id=%s", (REF.key,)
        ).fetchall()
        self.assertEqual({c for (c,) in shared}, {CASE, OTHER})
        self.conn.execute("RESET ROLE")
        self.assertEqual(self.scalar("SELECT max(page_no) FROM monitor.text_page"), 1)
        # A long first page keeps its first 4,000 characters; unchanged headers are not sent again.
        self.state.save_text(
            REF.key + "@en", link(REF, "en"), Extraction("indexed", 10, "d" * 64, ["x" * 5000]), observed=NEXT
        )
        self.state.apply(Batch(observed=NEXT))
        self.load()
        self.assertEqual(self.scalar("SELECT max(length(body)) FROM monitor.text_page"), 4000)
        # The global full-text search and its objects are gone.
        self.assertIsNone(self.scalar("SELECT to_regclass('monitor.search_metadata')"))
        self.assertIsNone(self.scalar("SELECT to_regproc('public.monitor_search')"))
        self.assertFalse(
            self.scalar(
                """SELECT EXISTS(SELECT FROM information_schema.columns WHERE table_schema='monitor'
                   AND (table_name, column_name) IN (('text_page','search_vector'),('version','metadata')))"""
            )
        )

    def test_each_file_component_has_its_own_header(self):
        root = cellar.RESOURCE + "cellar/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.0001.02"
        batch = Batch(observed=NEXT)
        cellar.read_items(
            batch,
            [
                {
                    "alias": cellar.RESOURCE + "comnat/COM_2023_0258_FIN",
                    "lang": cellar.RESOURCE + "authority/language/ENG",
                    "manifest": root,
                    "item": root + part,
                }
                for part in ("/DOC_1", "/DOC_2")
            ],
            CASE,
        )
        self.state.apply(batch)
        for key, row in files(self.state.view()).items():
            if row.get("url", "").startswith(root.replace("http:", "https:")):
                self.state.save_text(
                    key,
                    row["url"],
                    Extraction("indexed", 20, "a" * 64, ["Component marker"]),
                    observed=NEXT,
                )
        self.load()
        self.user(U1)
        self.assertEqual(
            [(v, c) for v, _, c, _ in self.headers("Component marker")],
            [("COM 258/2023 FINAL", "DOC_1"), ("COM 258/2023 FINAL", "DOC_2")],
        )

    def test_views_relations_and_review_history(self):
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM public.monitor_meeting_documents WHERE case_id=%s", (CASE,)
            ),
            2,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM public.monitor_unlinked_versions WHERE case_id=%s", (CASE,)
            ),
            2,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM public.monitor_documents WHERE case_id=%s", (CASE,)), 2
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM public.monitor_meetings WHERE confidence='possible' AND timing='past'"
            ),
            1,
        )
        key = json.dumps(["case_meeting", CASE, "M2"], separators=(",", ":"))
        self.state.review(key, "rejected", "editor", "Wrong meeting", NEXT)
        self.load()
        self.assertEqual(
            self.scalar("SELECT decision FROM public.monitor_relations WHERE relation_id=%s", (key,)),
            "rejected",
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM public.monitor_meetings WHERE meeting_id='M2'"), 0
        )
        self.assertEqual(self.scalar("SELECT reason FROM monitor.relation_review"), "Wrong meeting")
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM public.monitor_source_coverage WHERE last_success IS NOT NULL"
            ),
            1,
        )

    def test_withdrawal_removes_headers_and_cannot_reuse_old_snapshot(self):
        with (
            sqlite3.connect(self.path) as src,
            sqlite3.connect(Path(self.tmp.name) / "old.sqlite") as dest,
        ):
            src.backup(dest)
        self.state.apply(self.restrict("not_public"))
        self.load()
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.text_page"), 0)
        with self.assertRaises(ValueError):
            import_checkpoint(self.conn, Path(self.tmp.name) / "old.sqlite")
        self.user(U1)
        self.assertEqual(self.headers(), [])
        # The version stays listed with its metadata.
        self.assertEqual(
            self.scalar(
                "SELECT access FROM public.monitor_versions WHERE version_id=%s AND case_id=%s", (REF.key, CASE)
            ),
            "not_public",
        )

    def restrict(self, status):
        b = Batch(observed=NEXT)
        b.document(REF, SOURCE, access=status)
        return b

    def test_partial_release_at_same_address_and_failed_pdf(self):
        b = self.restrict("partial")
        b.language(REF, "en", SOURCE, "partial", url=link(REF, "en"), published_partial=True)
        self.state.apply(b)
        self.state.save_text(
            REF.key + "@en",
            link(REF, "en"),
            Extraction("indexed", 9, "b" * 64, ["Published slice"]),
            release="partial",
            observed=NEXT,
        )
        self.state.save_text(
            REF.key + "@en",
            link(REF, "en"),
            Extraction("download_error", detail="HTTP 406"),
            release="partial",
            observed=NEXT,
        )
        self.load()
        self.user(U1)
        self.assertEqual([lang for _, lang, _, _ in self.headers("Published slice")], ["en"])
        self.assertEqual(self.headers("custom authority"), [])
        self.assertEqual(
            self.scalar(
                "SELECT index_status FROM public.monitor_editions WHERE edition_id=%s",
                (REF.key + "@en",),
            ),
            "download_error",
        )

    def test_database_native_withdrawal_and_foreign_key(self):
        self.conn.execute(
            "UPDATE monitor.version SET access='not_public' WHERE version_id=%s", (REF.key,)
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.text_page"), 0)
        with self.assertRaises(psycopg.errors.CheckViolation), self.conn.transaction():
            self.conn.execute(
                "INSERT INTO monitor.text_page(file_id,language,page_no,body) VALUES (%s,'en',2,'hidden')",
                (REF.key + "@en",),
            )
        self.assertFalse(self.headers())
        with self.assertRaises(psycopg.errors.ForeignKeyViolation), self.conn.transaction():
            self.conn.execute(
                "INSERT INTO monitor.edition VALUES ('absent','no such doc','da',null,'unknown',null)"
            )

    def test_header_uses_disclosure_of_the_matching_language(self):
        b = Batch(observed=NEXT)
        other = reference("ST 150 2025 INIT")
        b.document(other, SOURCE, access="unknown", title="Memorandum")
        b.relate("case_document", CASE, other.key, SOURCE)
        b.language(other, "da", SOURCE, "partial", url=link(other, "da"), published_partial=True)
        self.state.apply(b)
        self.state.save_text(
            other.key + "@da",
            link(other, "da"),
            Extraction("indexed", 15, "f" * 64, ["Frigivet uddrag"]),
            release="partial",
            observed=NEXT,
        )
        self.load()
        self.user(U1)
        self.assertEqual([(v, lang) for v, lang, _, _ in self.headers("Frigivet uddrag")], [(other.key, "da")])
        self.assertEqual(
            self.conn.execute(
                "SELECT access,version_access FROM public.monitor_editions WHERE edition_id=%s", (other.key + "@da",)
            ).fetchone(),
            ("partial", "unknown"),
        )

    def test_independent_audit_detects_changed_page(self):
        self.assertTrue(verify_checkpoint(self.conn, self.path)["equal"])
        self.conn.execute("UPDATE monitor.text_page SET body='different' WHERE page_no=1")
        audit = verify_checkpoint(self.conn, self.path)
        self.assertFalse(audit["equal"])
        self.assertFalse(audit["checks"]["pages"]["equal"])

    def test_native_withdrawal_survives_new_run_until_verified_republication(self):
        self.conn.execute(
            "UPDATE monitor.edition SET access='not_public' WHERE edition_id=%s", (REF.key + "@en",)
        )
        self.state.apply(Batch(observed=NEXT))
        stats = self.load()
        self.assertEqual(stats["skipped_unpublished_pages"], 1)
        self.assertFalse(self.headers("custom authority"))
        self.assertTrue(self.headers("toldmyndighed"))
        # Use the database clock so this remains valid with fixtures from any year.
        future = self.scalar("SELECT (clock_timestamp()+interval '1 day')::text")
        b = Batch(observed=future)
        b.language(REF, "en", SOURCE, "public", url=link(REF, "en"))
        self.state.apply(b)
        self.load()
        self.assertFalse(self.headers("custom authority"))
        self.state.save_text(
            REF.key + "@en",
            link(REF, "en"),
            Extraction("indexed", 10, "c" * 64, ["Fresh republication"]),
            observed=future,
        )
        self.load()
        self.assertTrue(self.headers("republication"))
        self.assertFalse(self.headers("custom authority"))

    def test_separate_users_and_invoker_permissions(self):
        self.conn.execute("INSERT INTO auth.users VALUES (%s),(%s)", (U1, U2))
        self.user(U1)
        self.conn.execute("INSERT INTO public.monitor_watches(case_id) VALUES (%s)", (CASE,))
        self.user(U2)
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_my_cases"), 0)
        self.assertEqual(
            self.conn.execute("DELETE FROM public.monitor_watches WHERE user_id=%s", (U1,)).rowcount, 0
        )
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.conn.execute(
                "INSERT INTO public.monitor_watches(user_id,case_id) VALUES (%s,%s)", (U1, OTHER)
            )
        self.conn.execute("INSERT INTO public.monitor_watches(case_id) VALUES (%s)", (OTHER,))
        self.assertEqual(self.scalar("SELECT case_id FROM public.monitor_my_cases"), OTHER)
        self.user(U1)
        self.assertEqual(self.scalar("SELECT case_id FROM public.monitor_my_cases"), CASE)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.conn.execute("SELECT payload FROM monitor.source_observation")
        self.conn.execute("RESET ROLE")
        self.conn.execute("SET LOCAL ROLE anon")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.headers()

    def test_private_case_requests_and_operator_review(self):
        self.conn.execute("INSERT INTO auth.users VALUES (%s),(%s)", (U1, U2))
        self.conn.execute("INSERT INTO monitor.web_reviewers VALUES (%s)", (U1,))
        rel = self.scalar("SELECT relation_id FROM monitor.relation WHERE kind='case_document' LIMIT 1")
        self.user(U2)
        follow = "SELECT public.monitor_follow_or_request(%s)"
        self.assertEqual(self.scalar(follow, (CASE,)), "followed")
        self.assertEqual(self.scalar(follow, ("2023_156",)), "followed")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_my_cases"), 1)
        for identifier in ("COM(2031) 40 final", "COM 40/2031 FINAL"):
            self.assertEqual(self.scalar(follow, (identifier,)), "pending")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM public.monitor_case_requests WHERE status='pending'"), 1
        )
        with self.assertRaises(psycopg.errors.InvalidParameterValue), self.conn.transaction():
            self.scalar(follow, ("https://example.org/untrusted",))
        review = "SELECT public.monitor_review_relation(%s,%s,%s)"
        self.assertFalse(self.scalar("SELECT public.monitor_can_review()"))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.scalar(review, (rel, "rejected", "editorial evidence"))
        self.user(U1)
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_case_requests"), 0)
        self.assertTrue(self.scalar("SELECT public.monitor_can_review()"))
        self.scalar(review, (rel, "approved", "editorial evidence"))
        self.assertEqual(
            self.scalar("SELECT decision FROM public.monitor_relations WHERE relation_id=%s", (rel,)),
            "approved",
        )
        self.conn.execute("RESET ROLE")
        self.assertEqual(
            self.scalar("SELECT reviewer FROM monitor.relation_review WHERE relation_id=%s", (rel,)),
            str(U1),
        )
        self.conn.execute("SET LOCAL ROLE anon")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.scalar(follow, (CASE,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.scalar(review, (rel, "approved", "test"))

    def test_dynamic_configuration_can_disable_collection(self):
        target = PostgresTarget(self.conn)
        target.configure(
            "2020/0361(COD)", "52020PC0825", "COM(2020) 825 final", ["services"], ["Coreper I"], True
        )
        definitions = target.studies()
        self.assertEqual(list(definitions), ["2020/0361(COD)"])
        self.assertIn("COM(2020) 825", definitions["2020/0361(COD)"].terms)
        self.assertEqual(definitions["2020/0361(COD)"].bodies, ["Coreper I"])
        target.configure("2020/0361(COD)", active=False)
        out = collect(self.state, Path(self.tmp.name) / "report", 0, target=target)
        self.assertEqual(out["status"], "no_active_cases")
