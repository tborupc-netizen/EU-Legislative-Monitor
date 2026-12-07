"""Phase 4 integration tests on a disposable PostgreSQL cluster with synthetic sources.

Every test gets its own database cloned from a migrated template, because the production pipeline
commits, takes session locks and is exercised from a second least-privilege role.
"""

import gzip
import json
import os
import sqlite3
import unittest
import uuid
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from scripts.backend import case_requests, checkpoints, production, rss_inbox
from scripts.backend.identifiers import normalize
from scripts.backend.importer import import_checkpoint
from scripts.backend.mail import MailSettings, MemoryTransport, deliver
from scripts.backend.resolver import Identity, TechnicalFailure, Unidentified
from scripts.monitor import measurement
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.pdf import Extraction
from scripts.monitor.sources import parlament_at as at, wk_lists
from scripts.monitor.store import Store
from tests.postgres.fixtures import setup_files

ROOT = Path(__file__).resolve().parents[2]
CASE, NEW = "2023/0156(COD)", "2020/0361(COD)"
EV = Evidence("tracker", "https://law-tracker.europa.eu/notice/timeline", "header", "Synthetic source")
CELLAR = "https://publications.europa.eu/webapi/rdf/sparql"
U1, U2 = uuid.UUID(int=11), uuid.UUID(int=12)
START = datetime(2026, 12, 1, 5, 30, tzinfo=UTC)  # 06.30 in Copenhagen
ST = reference("ST 100 2026 INIT")
REV = reference("ST 100 2026 REV 1")
ADD = reference("ST 100 2026 REV 1 ADD 1")
NEWDOC = reference("ST 900 2020 INIT")
SHARED = reference("ST 555 2026 INIT")
SETTINGS = MailSettings("send", "Monitor <monitor@example.invalid>", "https://monitor.example", "drift@example.invalid", None)
DRY = MailSettings("dry-run", None, "https://monitor.example", "drift@example.invalid", None)
INPUTS = [
    "2023/0156(COD)", " 2023/156 (cod) ", "COD/2023/0156", "2023/0156/COD", "2023_0156", "COM(2023) 258 final",
    "KOM(2023) 258 endelig", "COM/2023/0258/FIN", "COM 40/2031 FINAL", "CELEX:52023PC0258",
    "https://eur-lex.europa.eu/legal-content/DA/ALL/?uri=CELEX%3A52021PC0206",
    "https://eur-lex.europa.eu/legal-content/EN/HIS/?uri=COM:2023:258:FIN",
    "https://eur-lex.europa.eu/procedure/EN/2023_156", "https://law-tracker.europa.eu/procedure/2026_265?lang=en",
    "https://example.org/?uri=CELEX:52023PC0258", "hello", "XYZ/2023/0156", "2023/0156(COD); DROP TABLE x",
]


def link(ref, lang):
    return (f"https://data.consilium.europa.eu/doc/document/ST-{ref.number}-{ref.year}-"
            f"{ref.version.replace(' ', '-')}/{lang}/pdf")


class Sources:
    """A scripted replacement for scripts.monitor.measurement.collect. No network."""

    def __init__(self):
        self.day = 0
        self.extra = {}  # run index -> callable(batch, case)
        self.fail_at = set()
        self.incomplete_at = set()
        self.cases = []

    def baseline(self, path):
        state = Store(path)
        b = Batch(observed=(START - timedelta(days=2)).isoformat())
        self.case_facts(b, CASE)
        b.document(ST, EV, access="public", date="2026-01-10", title="Proposal")
        b.relate("case_document", CASE, ST.key, EV)
        b.language(ST, "en", EV, "public", url=link(ST, "en"))
        b.add("meeting", "event:m1", EV, date="2026-12-10", body="Coreper II", title="Coreper II")
        b.relate("case_meeting", CASE, "event:m1", EV)
        state.apply(b)
        state.db.close()

    def case_facts(self, b, case):
        b.add("case", case, EV, title="Procedure " + case, short_title="Sag " + case[-9:-5],
              celex="5" + case[:4] + "PC0001")
        b.check("tracker", EV.url, "parsed", case=case)
        b.check("cellar", CELLAR, "parsed", case=case, query="identity")

    def __call__(self, store, output, limit, *, target, priority_cases=(), priority_limit=0, register=None,
                 parliament_at=None, wk=None):
        self.register = register
        self.parliament_at = parliament_at
        self.wk = wk
        index = self.day
        self.day += 1
        studies = target.studies()
        self.cases.append((sorted(studies), list(priority_cases)))
        if index in self.fail_at:
            raise OSError("Simulated network outage")
        b = Batch(observed=(START + timedelta(days=index, minutes=1)).isoformat())
        for case in studies:
            self.case_facts(b, case)
            if case == NEW:
                b.document(NEWDOC, EV, access="public", title="Historic document")
                b.relate("case_document", NEW, NEWDOC.key, EV)
            if index in self.extra:
                self.extra[index](b, case)
        if index in self.incomplete_at:
            b.check("rss", "https://www.consilium.europa.eu/en/register/rss/LD.xml", "failed", error="HTTP 503")
        store.apply(b)
        complete = index not in self.incomplete_at
        report = {
            "complete": complete,
            "gaps": [] if complete else ["documents: missing_document_feed"],
            "problems": [] if complete else [{"source": "rss", "status": "failed"}],
            "cases": {c: {} for c in studies},
        }
        report["publication"] = target.publish(store)
        return report


def resolver(item, client, batch):
    known = {
        "COM 825/2020 FINAL": NEW,
        "52020PC0825": NEW,
        "2020/0361(COD)": NEW,
        "2023/0156(COD)": CASE,
    }
    if item.value == "COM 1/2099 FINAL":
        raise Unidentified("Identifikatoren findes ikke i CELLAR")
    if item.value == "COM 2/2099 FINAL":
        raise TechnicalFailure("CELLAR kunne ikke læses")
    return Identity(case=known[item.value], title="Digital Services Act", celex="52020PC0825",
                    com="COM 825/2020 FINAL", bodies=["Coreper I"])


@unittest.skipUnless(os.environ.get("MONITOR_TEST_DATABASE_URL"), "Set MONITOR_TEST_DATABASE_URL")
class ProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_dsn = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(cls.admin_dsn, autocommit=True)
        cls.template = "eulm_tpl_" + uuid.uuid4().hex[:12]
        cls.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(cls.template)))
        with psycopg.connect(make_conninfo(cls.admin_dsn, dbname=cls.template), autocommit=True) as c:
            for path in setup_files():
                with c.transaction():
                    c.execute(path.read_text())
        cls.addClassCleanup(cls.drop, cls.template)

    @classmethod
    def drop(cls, name):
        cls.admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def setUp(self):
        self.name = "eulm_p4_" + uuid.uuid4().hex[:12]
        self.admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(self.name), sql.Identifier(self.template))
        )
        self.addCleanup(self.drop, self.name)
        self.dsn = make_conninfo(self.admin_dsn, dbname=self.name)
        self.conn = psycopg.connect(self.dsn, autocommit=True)
        self.addCleanup(self.conn.close)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.sources = Sources()
        self.conn.execute("INSERT INTO auth.users VALUES (%s,'a@example.invalid'),(%s,'b@example.invalid')", (U1, U2))

    # Helpers ---------------------------------------------------------------------------------
    def bootstrap(self):
        path = self.dir / "baseline.sqlite"
        self.sources.baseline(path)
        return checkpoints.bootstrap(self.conn, path, "Syntetisk baseline")

    def as_user(self, uid, query, args=()):
        with self.conn.transaction():
            self.conn.execute("SET LOCAL ROLE authenticated")
            self.conn.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps({"sub": str(uid)}),))
            cur = self.conn.execute(query, args)
            return cur.fetchall() if cur.description else cur.rowcount

    def run_day(self, day, mail=SETTINGS, transport=None, conn=None, **kw):
        self.transport = transport or getattr(self, "transport", None) or MemoryTransport()
        return production.run(
            conn or self.conn, self.dir / f"out{day}", trigger="schedule", mail=mail, transport=self.transport,
            collect_fn=self.sources, resolve=resolver, now=START + timedelta(days=day), **kw,
        )

    def scalar(self, query, args=()):
        return self.conn.execute(query, args).fetchone()[0]

    def digests(self, uid=None):
        return self.conn.execute(
            """SELECT user_id,digest_day,status,subject,body_text FROM monitor.notification
               WHERE kind='digest' AND (%s::uuid IS NULL OR user_id=%s) ORDER BY notification_id""",
            (uid, uid),
        ).fetchall()

    # Tests -----------------------------------------------------------------------------------
    # Closing a case ("Luk sag") -------------------------------------------------------------
    def shared_setup(self):
        """CASE and NEW share one document and one meeting; CASE alone has ST 100 and event:m1."""
        self.bootstrap()
        follow = "SELECT public.monitor_follow_or_request(%s)"
        self.as_user(U1, follow, (CASE,))
        self.as_user(U2, follow, (CASE,))
        self.as_user(U1, follow, ("KOM(2020) 825",))

        def shared(b, case):
            b.document(SHARED, EV, access="public", title="Shared document")
            b.relate("case_document", case, SHARED.key, EV)
            b.add("meeting", "event:m2", EV, date="2026-12-12", body="Coreper I", title="Coreper I")
            b.relate("case_meeting", case, "event:m2", EV)
            b.relate("meeting_document", "event:m2", SHARED.key, EV)

        self.sources.extra[0] = shared
        self.assertEqual(self.run_day(0, mail=DRY)["status"], "succeeded")

    def restored_facts(self):
        path = self.dir / ("restored-" + uuid.uuid4().hex[:6] + ".sqlite")
        checkpoints.restore(self.conn, path)
        db = sqlite3.connect(path)
        try:
            return {(k, key) for k, key in db.execute("SELECT kind,key FROM facts")}
        finally:
            db.close()

    # Header processing (December 2026) ---------------------------------------------------------
    def test_first_run_removes_full_text_and_leaves_earlier_checkpoints_untouched(self):
        path = self.dir / "baseline.sqlite"
        self.sources.baseline(path)
        state = Store(path)
        pages = ["Subject: Proposal for a synthetic regulation", "Later page " * 400, "Third page"]
        state.save_text(ST.key + "@en", link(ST, "en"), Extraction("indexed", 100, "a" * 64, pages),
                        observed=(START - timedelta(days=2)).isoformat())
        state.db.close()
        checkpoints.bootstrap(self.conn, path, "Syntetisk baseline med fuld tekst")
        # Even a checkpoint with whole files publishes only the header.
        self.assertEqual(self.conn.execute("SELECT page_no,length(body) FROM monitor.text_page").fetchall(),
                         [(1, len(pages[0]))])
        earlier = self.conn.execute(
            "SELECT sequence,digest,byte_count,compressed_sha256 FROM monitor.collector_checkpoint ORDER BY sequence"
        ).fetchall()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        first = self.run_day(0, mail=DRY)
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual((first["text_cleanup"]["pages_removed"], first["text_cleanup"]["headers_shortened"]), (2, 0))
        # The stored copies from before the cleanup rotate out over KEEP runs; they are not rewritten.
        self.assertEqual(
            self.conn.execute(
                """SELECT sequence,digest,byte_count,compressed_sha256 FROM monitor.collector_checkpoint
                   WHERE sequence<=%s ORDER BY sequence""", (earlier[-1][0],)
            ).fetchall(),
            earlier,
        )
        restored = self.dir / "after.sqlite"
        checkpoints.restore(self.conn, restored)
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(db.execute("SELECT key,page FROM pages").fetchall(), [(ST.key + "@en", 1)])
            self.assertEqual(db.execute("SELECT status,sha256 FROM indexed").fetchall(), [("indexed", "a" * 64)])
        # Idempotent: the next run has nothing to remove, and no text returns.
        second = self.run_day(1, mail=DRY)
        self.assertEqual(second["text_cleanup"]["pages_removed"], 0)
        self.assertNotIn("compaction", second["text_cleanup"])
        self.assertEqual(self.scalar("SELECT max(page_no) FROM monitor.text_page"), 1)

    def test_the_close_dialog_knows_whether_others_follow_the_case(self):
        self.shared_setup()  # U1 and U2 follow CASE; only U1 follows NEW.
        others = "SELECT public.monitor_case_followed_by_others(%s)"
        self.assertEqual(self.as_user(U1, others, (CASE,)), [(True,)])
        self.assertEqual(self.as_user(U2, others, (CASE,)), [(True,)])
        self.assertEqual(self.as_user(U1, others, (NEW,)), [(False,)])
        # No answer for a case the caller does not follow.
        self.assertEqual(self.as_user(U2, others, (NEW,)), [(None,)])
        # An open request from another user counts, as in monitor_close_case.
        self.assertEqual(self.as_user(U2, "SELECT public.monitor_follow_or_request(%s)", ("COM(2099) 2",)),
                         [("pending",)])
        self.conn.execute("UPDATE public.monitor_case_requests SET case_id=%s,status='collecting' WHERE user_id=%s"
                          " AND identifier='COM 2/2099 FINAL'", (NEW, U2))
        self.assertEqual(self.as_user(U1, others, (NEW,)), [(True,)])
        self.conn.execute("UPDATE public.monitor_case_requests SET status='cancelled' WHERE user_id=%s"
                          " AND identifier='COM 2/2099 FINAL'", (U2,))
        # The answer matches what closing does.
        close = "SELECT public.monitor_close_case(%s,%s)"
        self.assertEqual(self.as_user(U2, close, (CASE, CASE)), [("unfollowed",)])
        self.assertEqual(self.as_user(U1, others, (CASE,)), [(False,)])
        self.assertEqual(self.as_user(U1, others, (NEW,)), [(False,)])
        self.assertEqual(self.as_user(U1, close, (NEW, NEW)), [("closing",)])

    def test_closing_a_case_deletes_only_its_own_data_in_the_next_run(self):
        self.shared_setup()
        close = "SELECT public.monitor_close_case(%s,%s)"
        with self.assertRaisesRegex(psycopg.errors.InvalidParameterValue, "sagsnummeret"):
            self.as_user(U1, close, (CASE, "2023/0156"))
        # Another user still follows the case: only U1's own watch goes.
        self.assertEqual(self.as_user(U1, close, (CASE, CASE))[0][0], "unfollowed")
        self.assertTrue(self.scalar("SELECT active FROM monitor.collection_config WHERE case_id=%s", (CASE,)))
        with self.assertRaisesRegex(psycopg.errors.InvalidParameterValue, "følger ikke"):
            self.as_user(U1, close, (CASE, CASE))
        self.assertEqual(self.as_user(U2, close, (CASE, " " + CASE + " "))[0][0], "closing")
        self.assertFalse(self.scalar("SELECT active FROM monitor.collection_config WHERE case_id=%s", (CASE,)))
        self.assertEqual(self.as_user(U1, "SELECT status FROM public.monitor_case_closures"), [("pending",)])
        before = self.scalar("SELECT count(*) FROM monitor.source_observation")

        result = self.run_day(1, conn=self.collector_login(), mail=DRY)
        self.assertEqual(result["status"], "succeeded", result)
        self.assertEqual(result["closed_cases"], {"planned": [CASE], "purged": [CASE]})
        self.assertEqual(self.sources.cases[1][0], [NEW])
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.legislative_case WHERE case_id=%s", (CASE,)), 0)
        versions = {r[0] for r in self.conn.execute("SELECT version_id FROM monitor.version")}
        self.assertNotIn(ST.key, versions)
        self.assertTrue({SHARED.key, NEWDOC.key} <= versions)
        meetings = {r[0] for r in self.conn.execute("SELECT meeting_id FROM monitor.meeting")}
        self.assertEqual(meetings, {"event:m2"})
        shared = self.conn.execute(
            "SELECT case_id FROM monitor.relation WHERE kind='case_document' AND version_id=%s", (SHARED.key,)
        ).fetchall()
        self.assertEqual(shared, [(NEW,)])
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.source_check WHERE case_id=%s", (CASE,)), 0)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.case_request_job WHERE case_id=%s", (CASE,)), 0)
        self.assertLess(self.scalar("SELECT count(*) FROM monitor.source_observation"), before)
        self.assertEqual(self.scalar("SELECT status FROM monitor.case_closure WHERE case_id=%s", (CASE,)), "purged")
        facts = self.restored_facts()
        self.assertNotIn(("case", CASE), facts)
        self.assertNotIn(("version", ST.key), facts)
        self.assertNotIn(("meeting", "event:m1"), facts)
        self.assertIn(("version", SHARED.key), facts)
        self.assertIn(("meeting", "event:m2"), facts)

        # Later runs do not bring the case back, and nothing waits for it.
        self.assertEqual(self.run_day(2, mail=DRY)["status"], "succeeded")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version WHERE version_id=%s", (ST.key,)), 0)
        self.assertEqual(self.run_day(3, mail=DRY)["closed_cases"], {"planned": [], "purged": []})
        # The case can be requested again from scratch.
        self.assertEqual(self.as_user(U2, "SELECT public.monitor_follow_or_request(%s)", (CASE,))[0][0], "pending")
        self.assertEqual(self.run_day(4, mail=DRY)["status"], "succeeded")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_watches WHERE case_id=%s", (CASE,)), 1)

    def test_following_a_closed_case_again_cancels_the_deletion(self):
        self.shared_setup()
        self.as_user(U1, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        self.as_user(U2, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        result = self.run_day(1, mail=DRY)
        self.assertEqual(result["closed_cases"], {"planned": [], "purged": []})
        self.assertEqual(self.scalar("SELECT status FROM monitor.case_closure WHERE case_id=%s", (CASE,)), "cancelled")
        self.assertTrue(self.scalar("SELECT active FROM monitor.collection_config WHERE case_id=%s", (CASE,)))
        self.assertEqual(sorted(self.sources.cases[1][0]), sorted([CASE, NEW]))
        self.assertIn(("version", ST.key), self.restored_facts())

    def test_a_failed_run_deletes_nothing_and_the_next_run_does(self):
        self.shared_setup()
        self.as_user(U1, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        self.as_user(U2, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        self.sources.fail_at = {1}
        self.assertEqual(self.run_day(1, mail=DRY)["status"], "failed")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version WHERE version_id=%s", (ST.key,)), 1)
        self.assertEqual(self.scalar("SELECT status FROM monitor.case_closure WHERE case_id=%s", (CASE,)), "pending")
        self.assertIn(("version", ST.key), self.restored_facts())
        self.assertEqual(self.run_day(2, mail=DRY)["closed_cases"]["purged"], [CASE])
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version WHERE version_id=%s", (ST.key,)), 0)

    def test_following_again_during_the_run_keeps_the_case(self):
        self.shared_setup()
        self.as_user(U1, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        self.as_user(U2, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))
        follow = "SELECT public.monitor_follow_or_request(%s)"
        # The follow arrives after the run planned the deletion and before it publishes.
        self.sources.extra[1] = lambda b, case: self.as_user(U1, follow, (CASE,))
        result = self.run_day(1, mail=DRY)
        self.assertEqual(result["status"], "succeeded", result)
        self.assertEqual(result["closed_cases"], {"planned": [CASE], "purged": []})
        self.assertEqual(self.scalar("SELECT status FROM monitor.case_closure WHERE case_id=%s", (CASE,)), "cancelled")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version WHERE version_id=%s", (ST.key,)), 1)
        self.assertTrue(self.scalar("SELECT active FROM monitor.collection_config WHERE case_id=%s", (CASE,)))
        # Collection resumes and brings the case's facts back into the checkpoint.
        self.assertEqual(self.run_day(2, mail=DRY)["status"], "succeeded")
        self.assertIn(("case", CASE), self.restored_facts())

    def test_closing_the_last_case_is_published_without_any_collection(self):
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.assertEqual(self.as_user(U1, "SELECT public.monitor_close_case(%s,%s)", (CASE, CASE))[0][0], "closing")

        def nothing(store, output, limit, *, target, **kw):
            self.assertEqual(target.studies(), {})
            return {"status": "no_active_cases", "cases": {}}

        result = production.run(self.conn, self.dir / "out", trigger="schedule", mail=DRY, collect_fn=nothing,
                                resolve=resolver, now=START)
        self.assertEqual(result["closed_cases"], {"planned": [CASE], "purged": [CASE]}, result)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.legislative_case"), 0)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.version"), 0)
        self.assertNotIn(("case", CASE), self.restored_facts())

    def test_storage_usage_is_readable_by_users(self):
        self.bootstrap()
        rows = self.as_user(U1, "SELECT schema_name,table_name,bytes FROM public.monitor_storage_usage()")
        names = {(s, t) for s, t, _ in rows}
        self.assertIn((None, "database"), names)
        self.assertIn(("monitor", "text_page"), names)
        self.assertIn(("checkpoint", "raw"), names)
        self.assertTrue(all(b is not None and b >= 0 for _, _, b in rows))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.as_user(U1, "SELECT compressed FROM monitor.collector_checkpoint")

    def test_identifier_parsers_agree(self):
        from scripts.backend.identifiers import InvalidIdentifier

        for raw in INPUTS:
            with self.subTest(raw=raw):
                try:
                    py = normalize(raw)
                    expected = (py.scheme, py.value)
                except InvalidIdentifier:
                    expected = None
                try:
                    got = self.conn.execute("SELECT * FROM monitor.normalize_identifier(%s)", (raw,)).fetchone()
                except psycopg.errors.InvalidParameterValue:
                    got = None
                self.assertEqual(got, expected)

    def test_new_case_requests_deduplicate_and_establish_a_baseline(self):
        self.bootstrap()
        follow = "SELECT public.monitor_follow_or_request(%s)"
        self.assertEqual(self.as_user(U1, follow, ("KOM(2020) 825 endelig",))[0][0], "pending")
        self.assertEqual(self.as_user(U1, follow, ("COM/2020/0825/FIN",))[0][0], "pending")
        self.assertEqual(self.as_user(U2, follow, ("CELEX:52020PC0825",))[0][0], "pending")
        self.assertEqual(self.as_user(U2, follow, ("COM(2099) 1",))[0][0], "pending")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.case_request_job"), 2 + 0 + 1)
        result = self.run_day(0)
        self.assertEqual(result["status"], "succeeded", result)
        # The register integration is passed to collection, disabled unless configured.
        self.assertEqual((self.sources.register.mode, result["register"]["mode"]), ("off", "off"))
        # So is the Austrian EU database (phase 6D).
        self.assertEqual((self.sources.parliament_at.mode, result["parliament_at"]["mode"]), ("off", "off"))
        self.assertEqual(self.sources.cases[0], (sorted([CASE, NEW]), [NEW]))
        jobs = dict(self.conn.execute("SELECT identifier,status FROM monitor.case_request_job"))
        self.assertEqual(jobs, {"COM 825/2020 FINAL": "ready", "52020PC0825": "ready", "COM 1/2099 FINAL": "unidentified"})
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.collection_config WHERE case_id=%s", (NEW,)), 1)
        self.assertEqual(self.as_user(U1, "SELECT status FROM public.monitor_my_requests"), [("ready",)])
        self.assertEqual(
            sorted(self.as_user(U2, "SELECT status FROM public.monitor_my_requests")), [("ready",), ("unidentified",)]
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_watches WHERE case_id=%s", (NEW,)), 2)
        # The historical import of the new case created change events, but no mail.
        self.assertGreater(self.scalar("SELECT count(*) FROM monitor.case_change WHERE case_id=%s", (NEW,)), 0)
        self.assertEqual(self.digests(), [])
        # A third user following the same case through yet another identifier reuses the job's case.
        self.assertEqual(self.as_user(U1, follow, ("2020/0361(COD)",))[0][0], "followed")

    def test_daily_digest_rerun_and_delivery_idempotency(self):
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U2, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U2, "UPDATE public.monitor_watches SET event_types='{meetings}'")

        def revision(b, case):
            b.document(REV, EV, access="public", date="2026-11-30", title="Presidency <compromise>")
            b.relate("case_document", case, REV.key, EV)
            b.language(REV, "da", EV, "public", url=link(REV, "da"))
            b.document(ST, EV, access="not_public")

        self.sources.extra[0] = revision
        transport = MemoryTransport(fail=["timeout_after_send"])
        first = self.run_day(0, transport=transport)
        self.assertEqual(first["notifications"]["digests"], 1)
        mails = self.digests(U1)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0][2], "ambiguous")  # Unknown outcome: never treated as failed or sent.
        text = mails[0][4]
        for needle in ("Ny revision: ST 100/2026 REV 1", "Presidency <compromise>", "Offentlig → Ikke offentlig",
                       "Offentliggjorte PDF-udgaver: DA", "https://data.consilium.europa.eu/doc/document/ST-100-2026-REV-1/da/pdf"):
            self.assertIn(needle, text)
        self.assertEqual(self.digests(U2), [])  # U2 only wants meeting updates.
        # Re-running the same day: no new digest; the ambiguous message is retried with the same key.
        again = self.run_day(0, transport=transport, force=True)
        self.assertEqual(again["notifications"]["digests"], 0)
        self.assertEqual(len(transport.sent), 1)
        self.assertEqual(self.digests(U1)[0][2], "sent")
        self.assertEqual(self.scalar("SELECT attempts FROM monitor.notification WHERE user_id=%s", (U1,)), 2)
        # A further delivery pass sends nothing.
        self.assertEqual(deliver(self.conn, transport, SETTINGS)["sent"], 0)
        # Next day without source changes: no mail.
        self.assertEqual(self.run_day(1, transport=transport)["notifications"]["digests"], 0)
        self.assertEqual(len(self.digests()), 1)
        # Each change is assigned once per user and case.
        dupes = self.scalar(
            """SELECT count(*) FROM (SELECT user_id,case_id,change_row FROM monitor.notification_item
               GROUP BY 1,2,3 HAVING count(*)>1) d"""
        )
        self.assertEqual(dupes, 0)

    def test_meeting_updates_and_user_filters(self):
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U1, "UPDATE public.monitor_watches SET event_types='{meetings}'")
        self.as_user(U2, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U2, "UPDATE public.monitor_watches SET active=false")

        def moved(b, case):
            b.add("meeting", "event:m1", EV, date="2026-12-17", body="Coreper II", status="cancelled")
            b.add("meeting", "mpo:9", EV, date="2026-12-20", title="Possible WP")
            b.relate("case_meeting", case, "mpo:9", EV, "possible")

        self.sources.extra[0] = moved
        self.run_day(0, mail=DRY)
        (user, day, status, subject, text), = self.digests()
        self.assertEqual((user, status, day), (U1, "dry_run", date(2026, 12, 1)))
        self.assertIn("Mødet er flyttet", text)
        self.assertIn("10. december 2026 → 17. december 2026", text)
        self.assertIn("Mødet er aflyst", text)
        self.assertNotIn("Possible WP", text)  # A possible meeting is not a confirmed meeting.
        # Re-enabling the inactive watch sets a new baseline: old changes are not mailed.
        self.as_user(U2, "UPDATE public.monitor_watches SET active=true")
        self.run_day(1, mail=DRY)
        self.assertEqual(self.digests(U2), [])

    def test_a_second_source_for_a_known_meeting_date_is_not_a_new_meeting(self):
        """Phase 6E: one notification per case and meeting date, however many sources register it."""
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U1, "UPDATE public.monitor_watches SET event_types='{meetings}'")

        def sources(b, case):
            # The baseline already has event:m1 on 10 December (Coreper II).
            b.add("meeting", "mpo:77", EV, date="2026-12-10", body="Coreper 2 - Permanent Representatives Committee")
            b.relate("case_meeting", case, "mpo:77", EV)
            for key in ("mpo:78", "event:m78"):
                b.add("meeting", key, EV, date="2026-12-14", body="Coreper II")
                b.relate("case_meeting", case, key, EV)

        self.sources.extra[0] = sources
        self.run_day(0, mail=DRY)
        (_, _, _, _, text), = self.digests(U1)
        self.assertEqual(text.count("Nyt bekræftet møde"), 1)
        self.assertIn("14. december 2026", text)
        self.assertNotIn("10. december 2026", text)

    def test_failed_and_partial_collection(self):
        self.bootstrap()
        before = checkpoints.status(self.conn)["checkpoints"][0]["digest"]
        self.sources.fail_at = {0, 1}
        failed = self.run_day(0, mail=DRY)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("Simulated network outage", failed["error"])
        self.assertEqual(checkpoints.status(self.conn)["checkpoints"][0]["digest"], before)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.collection_run"), 1)
        alerts = "SELECT count(*) FROM monitor.notification WHERE kind='alert'"
        self.assertEqual(self.scalar(alerts), 1)
        # The scheduled retry the same day runs again, because no run succeeded.
        self.assertEqual(self.run_day(0, mail=DRY)["status"], "failed")
        self.assertEqual(self.scalar(alerts), 1)  # The same problem is not reported twice.
        self.sources.incomplete_at = {2}
        partial = self.run_day(0, mail=DRY)
        self.assertEqual((partial["status"], partial["complete"]), ("partial", False))
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.collection_run"), 2)
        self.assertEqual(self.run_day(0, mail=DRY)["reason"], "already_completed")
        self.assertEqual(self.scalar(alerts), 2)
        # Recovery resolves the signatures; a later recurrence is reported again.
        self.assertEqual(self.run_day(1, mail=DRY)["status"], "succeeded")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM monitor.operational_alert WHERE resolved_at IS NULL"), 0
        )

    def test_checkpoint_restore_lineage_and_reset_protection(self):
        with self.assertRaisesRegex(checkpoints.CheckpointError, "Empty database"):
            checkpoints.restore(self.conn, self.dir / "x.sqlite")
        base = self.dir / "baseline.sqlite"
        self.sources.baseline(base)
        # A legacy import without lineage must be bootstrapped from the same history.
        import_checkpoint(self.conn, base)
        with self.assertRaisesRegex(checkpoints.CheckpointError, "no lineage"):
            checkpoints.restore(self.conn, self.dir / "x.sqlite", allow_initialize=True)
        boot = checkpoints.bootstrap(self.conn, base, "Fase 1B-kopi")
        self.assertEqual(boot["configured"], [CASE])
        with self.assertRaisesRegex(checkpoints.CheckpointError, "already has"):
            checkpoints.bootstrap(self.conn, base, "igen")
        # The unstamped measurement lineage can no longer be imported into this database.
        with self.assertRaisesRegex(ValueError, "different collection lineage"):
            import_checkpoint(self.conn, base)
        self.run_day(0, mail=DRY)
        restored = checkpoints.restore(self.conn, self.dir / "restored.sqlite")
        db = sqlite3.connect(self.dir / "restored.sqlite")
        self.assertEqual(db.execute("SELECT max(id) FROM runs").fetchone()[0], restored["last_run"])
        db.close()
        older = self.dir / "older.sqlite"
        older.write_bytes(gzip.decompress(bytes(self.conn.execute(
            "SELECT compressed FROM monitor.collector_checkpoint ORDER BY sequence LIMIT 1").fetchone()[0])))
        with self.assertRaisesRegex(ValueError, "older or belongs"):
            import_checkpoint(self.conn, older)
        # A tampered blob is refused instead of silently starting from damaged history.
        self.conn.execute(
            """UPDATE monitor.collector_checkpoint SET compressed=%s
               WHERE sequence=(SELECT max(sequence) FROM monitor.collector_checkpoint)""",
            (gzip.compress(b"not sqlite"),),
        )
        with self.assertRaisesRegex(checkpoints.CheckpointError, "digest mismatch"):
            checkpoints.restore(self.conn, self.dir / "bad.sqlite")
        self.assertEqual(self.run_day(1, mail=DRY)["status"], "failed")
        self.assertEqual(self.scalar("SELECT count(*) FROM monitor.collection_run"), 2)

    def test_export_and_disaster_recovery_continue_the_same_lineage(self):
        first = self.bootstrap()
        self.run_day(0, mail=DRY)
        exported = checkpoints.export(self.conn, self.dir / "export.sqlite")
        with self.assertRaisesRegex(checkpoints.CheckpointError, "empty database"):
            checkpoints.recover(self.conn, self.dir / "export.sqlite")
        with self.assertRaisesRegex(checkpoints.CheckpointError, "already belongs"):
            checkpoints.bootstrap(self._fresh(), self.dir / "export.sqlite", "forkert vej")
        fresh = self._fresh()
        recovered = checkpoints.recover(fresh, self.dir / "export.sqlite")
        self.assertEqual(recovered["lineage"], first["lineage"])
        self.assertEqual(recovered["digest"], exported["digest"])
        self.assertEqual(
            fresh.execute("SELECT max(run_id) FROM monitor.collection_run").fetchone()[0], exported["last_run"]
        )
        result = production.run(fresh, self.dir / "after", trigger="manual", mail=DRY, collect_fn=self.sources,
                                resolve=resolver, now=START + timedelta(days=1))
        self.assertEqual(result["status"], "succeeded", result)

    def _fresh(self):
        name = "eulm_p4r_" + uuid.uuid4().hex[:10]
        self.admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(self.template))
        )
        self.addCleanup(self.drop, name)
        conn = psycopg.connect(make_conninfo(self.admin_dsn, dbname=name), autocommit=True)
        self.addCleanup(conn.close)
        return conn

    def test_newer_access_is_not_overwritten_by_a_retry(self):
        self.bootstrap()
        self.sources.extra[0] = lambda b, case: b.document(ST, EV, access="not_public")
        self.run_day(0, mail=DRY)
        self.assertEqual(self.scalar("SELECT access FROM monitor.version WHERE version_id=%s", (ST.key,)), "not_public")
        # Publishing the restored checkpoint again is a no-op, and older evidence cannot win.
        checkpoints.restore(self.conn, self.dir / "again.sqlite")
        self.assertTrue(import_checkpoint(self.conn, self.dir / "again.sqlite")["already_imported"])
        self.assertEqual(self.scalar("SELECT access FROM monitor.version WHERE version_id=%s", (ST.key,)), "not_public")

    def test_populaertitel_is_personal_checked_and_survives_the_request_queue(self):
        self.bootstrap()
        follow = "SELECT public.monitor_follow_or_request(%s,%s)"
        mine = "SELECT case_id,label FROM public.monitor_my_cases ORDER BY case_id"
        # A known case: the name is trimmed and its whitespace collapsed.
        self.assertEqual(self.as_user(U1, follow, (CASE, "  Told \n reform ")), [("followed",)])
        self.assertEqual(self.as_user(U1, mine), [(CASE, "Told reform")])
        # Following again without a name keeps it; a new name replaces it.
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.assertEqual(self.as_user(U1, mine), [(CASE, "Told reform")])
        self.as_user(U1, follow, (CASE, "Toldreformen"))
        self.assertEqual(self.as_user(U1, mine), [(CASE, "Toldreformen")])
        # Too long is refused, never cut, and nothing is followed.
        with self.assertRaisesRegex(psycopg.errors.InvalidParameterValue, "Populærtitlen"):
            self.as_user(U2, follow, (CASE, "x" * 23))
        self.assertEqual(self.as_user(U2, mine), [])
        self.as_user(U2, follow, (CASE, "x" * 22))
        self.assertEqual(self.as_user(U2, mine), [(CASE, "x" * 22)])
        # Names are personal; renaming in Indstillinger is a plain update, checked by the table.
        self.as_user(U2, "UPDATE public.monitor_watches SET label=NULL WHERE case_id=%s", (CASE,))
        self.assertEqual(self.as_user(U1, mine), [(CASE, "Toldreformen")])
        self.assertEqual(self.as_user(U2, mine), [(CASE, None)])
        for bad in ("y" * 23, " padded", ""):
            with self.assertRaises(psycopg.errors.CheckViolation):
                self.as_user(U2, "UPDATE public.monitor_watches SET label=%s WHERE case_id=%s", (bad, CASE))
        # A new case: the name waits on the request and comes along when it becomes a watch.
        self.assertEqual(self.as_user(U1, follow, ("KOM(2020) 825", "DSA")), [("pending",)])
        self.assertEqual(self.as_user(U2, follow, ("CELEX:52020PC0825", None)), [("pending",)])
        self.assertEqual(self.as_user(U1, "SELECT label FROM public.monitor_my_requests WHERE status='pending'"),
                         [("DSA",)])
        self.assertEqual(self.run_day(0, mail=DRY)["status"], "succeeded")
        self.assertEqual(self.as_user(U1, mine), [(NEW, "DSA"), (CASE, "Toldreformen")])
        self.assertEqual(self.as_user(U2, mine), [(NEW, None), (CASE, None)])

    def test_request_cancel_retry_and_user_separation(self):
        self.bootstrap()
        follow = "SELECT public.monitor_follow_or_request(%s)"
        self.as_user(U1, follow, ("COM(2099) 2",))
        self.as_user(U2, follow, ("COM(2099) 2",))
        self.as_user(U2, follow, ("COM(2099) 1",))
        with self.assertRaises(psycopg.errors.InvalidParameterValue):
            self.as_user(U1, "SELECT public.monitor_cancel_request(%s)", ("COM 1/2099 FINAL",))
        self.as_user(U2, "SELECT public.monitor_cancel_request(%s)", ("COM 1/2099 FINAL",))
        self.assertEqual(self.scalar("SELECT status FROM monitor.case_request_job WHERE identifier='COM 1/2099 FINAL'"), "cancelled")
        self.run_day(0, mail=DRY)
        self.assertEqual(self.as_user(U1, "SELECT status FROM public.monitor_my_requests"), [("failed",)])
        with self.assertRaisesRegex(psycopg.errors.InvalidParameterValue, "time"):
            self.as_user(U1, "SELECT public.monitor_retry_request(%s)", ("COM 2/2099 FINAL",))
        self.conn.execute("UPDATE monitor.case_request_job SET updated_at=now()-interval '2 hours'")
        self.assertEqual(self.as_user(U1, "SELECT public.monitor_retry_request(%s)", ("COM 2/2099 FINAL",))[0][0], "pending")
        self.assertEqual(sorted(self.as_user(U2, "SELECT status FROM public.monitor_my_requests")),
                         [("cancelled",), ("pending",)])
        # Settings and notification history are private.
        self.as_user(U1, "INSERT INTO public.monitor_notification_settings(email_enabled) VALUES (false)")
        self.assertEqual(self.as_user(U2, "SELECT count(*) FROM public.monitor_notification_settings")[0][0], 0)
        self.conn.execute(
            """INSERT INTO monitor.notification(user_id,kind,digest_day,idempotency_key,recipient,subject,html,body_text,status)
               VALUES (%s,'digest','2026-12-01','k1','a@example.invalid','A','','','sent')""", (U1,))
        self.assertEqual(self.as_user(U2, "SELECT count(*) FROM public.monitor_my_notifications")[0][0], 0)
        self.assertEqual(self.as_user(U1, "SELECT count(*) FROM public.monitor_my_notifications")[0][0], 1)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.as_user(U1, "SELECT recipient FROM monitor.notification")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.as_user(U1, "SELECT monitor.recipient_email(%s)", (U2,))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.as_user(U1, "UPDATE monitor.case_request_job SET status='ready'")
        # A forged baseline in an insert is replaced by the server-side baseline.
        self.as_user(U1, "INSERT INTO public.monitor_watches(case_id,notify_after) VALUES (%s,-5)", (CASE,))
        self.assertGreaterEqual(self.scalar("SELECT notify_after FROM public.monitor_watches WHERE user_id=%s", (U1,)), 0)

    def test_disabled_mail_and_global_pause(self):
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        self.as_user(U1, "INSERT INTO public.monitor_notification_settings(email_enabled) VALUES (false)")
        self.sources.extra[0] = lambda b, case: (b.document(REV, EV, access="public"), b.relate("case_document", case, REV.key, EV))
        off = MailSettings("off", None, "https://monitor.example", None, None)
        self.assertEqual(self.run_day(0, mail=off)["notifications"], {"mode": "off", "digests": 0})
        self.run_day(1, mail=DRY)
        self.assertEqual(self.digests(), [])

    def collector_login(self):
        role = "eulm_collector_" + uuid.uuid4().hex[:8]
        password = uuid.uuid4().hex  # Servers with password authentication need one, also in tests.
        self.admin.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE monitor_collector").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
        self.addCleanup(self.admin.execute, sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        self.addCleanup(self.drop, self.name)  # Drop the database (and its grants) before the role.
        params = conninfo_to_dict(self.dsn)
        params.update(user=role, password=password)
        collector = psycopg.connect(make_conninfo(**params), autocommit=True)
        self.addCleanup(collector.close)
        self.assertEqual(collector.execute(
            """SELECT session_user, current_user, rolsuper, rolbypassrls,
                      pg_has_role(current_user,'monitor_collector','USAGE'),
                      row_security_active('monitor.collection_queue')
               FROM pg_roles WHERE rolname=current_user"""
        ).fetchone(), (role, role, False, False, True, True))
        return collector

    def test_restricted_collector_removes_full_text_from_both_stores(self):
        collector = self.collector_login()
        path = self.dir / "baseline.sqlite"
        self.sources.baseline(path)
        state = Store(path)
        state.save_text(ST.key + "@en", link(ST, "en"),
                        Extraction("indexed", 100, "b" * 64, ["Subject: Header", "Second", "Third"]),
                        observed=(START - timedelta(days=2)).isoformat())
        state.db.close()
        checkpoints.bootstrap(self.conn, path, "Syntetisk baseline med fuld tekst")
        # A database whose old pages were not yet removed by migration 20261204000500_header_text.sql.
        self.conn.execute(
            """INSERT INTO monitor.text_page(file_id,language,page_no,body)
               SELECT file_id,language,2,'Second page from before' FROM monitor.text_page WHERE page_no=1"""
        )
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        result = self.run_day(0, conn=collector, mail=DRY)
        self.assertEqual(result["status"], "succeeded", result)
        self.assertEqual(result["text_cleanup"]["pages_removed"], 2)
        self.assertEqual(self.conn.execute("SELECT page_no,body FROM monitor.text_page").fetchall(),
                         [(1, "Subject: Header")])

    def test_least_privilege_collector_role(self):
        collector = self.collector_login()
        self.bootstrap()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", ("KOM(2020) 825",))
        result = self.run_day(0, conn=collector, mail=DRY)
        self.assertEqual(result["status"], "succeeded", result)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            collector.execute("CREATE TABLE public.intrusion(x int)")
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_watches WHERE case_id=%s", (NEW,)), 1)

    def test_queue_publication_rollback_and_resume(self):
        self.bootstrap()
        collector = self.collector_login()
        self.as_user(U1, "SELECT public.monitor_follow_or_request(%s)", (CASE,))
        urls = [at.ITEM.format(gp="XXVIII", inr=n) for n in (100, 101, 102)]

        def collect_queue(store, output, limit, *, target, **settings):
            queue = at.load_queue(store.db)
            resumed = bool(queue.pending)
            batch = Batch(observed=(START + timedelta(days=int(resumed))).isoformat())
            self.sources.case_facts(batch, CASE)
            ref, meeting = (ADD, "event:followup") if resumed else (REV, "event:negotiation")
            batch.document(ref, EV, access="public", title="Negotiating text")
            batch.relate("case_document", CASE, ref.key, EV)
            batch.add("meeting", meeting, EV, date="2026-12-11", body="Coreper II")
            batch.relate("case_meeting", CASE, meeting, EV)
            batch.relate("meeting_document", meeting, ref.key, EV)
            key = "term:2025:synthetic"
            task = at.Task(CASE, key, "term", {"JAMO": ["2025"], "SUCH": ["synthetic"]}, "historical",
                           "complete" if resumed else "items_pending", total=2, items=urls[:2],
                           created=START.isoformat(), updated=batch.observed, results_complete=batch.observed)
            queue.tasks[CASE, key] = task
            # The third item was discovered by a link, outside the search.
            for url, state in zip(urls, ("processed", "processed", "processed") if resumed
                                  else ("processed", "pending", "failed")):
                linked = url == urls[2]
                queue.pending[CASE, url] = at.Pending(
                    CASE, url, None if linked else key, "link" if linked else "term",
                    state=state, discovered=START.isoformat(), attempts=int(state != "pending"),
                    last_error="HTTP 503" if state == "failed" else None)
            store.apply(batch, hook=lambda db: at.save_queue(db, queue))
            return {"complete": True, "publication": target.publish(store)}

        def run(day):
            return production.run(collector, self.dir / f"queue-{day}", mail=DRY, collect_fn=collect_queue,
                                  trigger="schedule", now=START + timedelta(days=day))

        def published():
            # Observe committed state through an independent connection, including checkpoint bytes.
            tables = ("collection_queue", "collection_run", "import_receipt", "collector_checkpoint",
                      "document", "version", "meeting", "relation", "source_observation", "source_check",
                      "change_event", "case_change")
            return {t: self.conn.execute(sql.SQL("SELECT to_jsonb(t) FROM monitor.{} AS t ORDER BY 1").format(
                sql.Identifier(t))).fetchall() for t in tables}

        history = """SELECT complete,tasks,complete_tasks,searches_with_open_items,open_items,failed_items
                     FROM public.monitor_history_status WHERE case_id=%s AND source='parlament_at'"""
        first = run(0)
        self.assertEqual(first["status"], "succeeded", first)
        self.assertEqual(self.conn.execute(history, (CASE,)).fetchone(), (False, 2, 0, 2, 2, 1))
        saved = published()
        restored_path = self.dir / "replay.sqlite"
        restored = checkpoints.restore(collector, restored_path)
        self.assertEqual(restored["digest"], first["publication"]["checkpoint"])
        replay = import_checkpoint(collector, restored_path)
        self.assertTrue(replay["already_imported"])
        self.assertEqual(replay["digest"], restored["digest"])
        self.assertEqual(published(), saved)

        # The production-run link is the final write, after the receipt and checkpoint blob.
        self.conn.execute("""ALTER TABLE monitor.production_run ADD CONSTRAINT simulated_failure
                             CHECK (collection_run IS NULL) NOT VALID""")
        failed = run(1)
        self.assertEqual(failed["status"], "failed", failed)
        self.assertIn("simulated_failure", failed["error"])
        self.assertEqual(published(), saved)
        self.assertEqual(self.conn.execute(
            "SELECT collection_run,checkpoint_digest FROM monitor.production_run WHERE status='failed'"
        ).fetchall(), [(None, None)])
        self.conn.execute("ALTER TABLE monitor.production_run DROP CONSTRAINT simulated_failure")
        recovered = run(1)
        self.assertEqual(recovered["status"], "succeeded", recovered)
        self.assertEqual(recovered["restored"], {"initialized": False, "last_run": restored["last_run"]})
        self.assertEqual(self.conn.execute(history, (CASE,)).fetchone(), (True, 1, 1, 0, 0, 0))
        self.assertEqual(self.conn.execute(
            "SELECT meeting_id,version_id FROM monitor.relation WHERE kind='meeting_document' ORDER BY meeting_id"
        ).fetchall(), [("event:followup", ADD.key), ("event:negotiation", REV.key)])
        self.assertEqual(self.scalar("SELECT count(*) FROM public.monitor_watches WHERE user_id=%s", (U1,)), 1)
        final = checkpoints.restore(collector, self.dir / "recovered.sqlite")
        self.assertEqual((final["lineage"], final["last_run"], final["digest"]),
                         (restored["lineage"], restored["last_run"] + 1, recovered["publication"]["checkpoint"]))

    def test_austrian_items_and_rss_wk_list_in_one_production_run(self):
        from tests import test_parlament_at as fixture

        self.bootstrap()
        collector = self.collector_login()
        list_ref = reference("ST 12001/2026 INIT")
        subject = f"List of working papers for {CASE}"
        row = {"guid": "synthetic-list", "version": list_ref.key, "base": list_ref.base, "access": "public",
               "source_time": START.isoformat(), "fields": {"description": [subject]}}
        for day in (0, 1):  # Initial insert and ON CONFLICT update in the compact RSS index.
            rss_inbox.save_window(collector, "en/LD", (START + timedelta(days=day)).isoformat(), [row])
        self.assertEqual(self.conn.execute(
            "SELECT first_seen,last_seen FROM monitor.rss_document_index WHERE version_key=%s", (list_ref.key,)
        ).fetchone(), (START, START + timedelta(days=1)))

        title = "Synthetic negotiating text"
        searches = fixture.searches([fixture.row(100, "WK 900/26", title)], term=CASE[:9])
        items = {"/gegenstand/XXVIII/EU/100": fixture.page(
            100, "WK 900/26", title, procedures=(CASE,), sessions=("17.11.2026",))}
        parsed = wk_lists.LayoutList(subject, None, "top", [
            wk_lists.LayoutRow(reference("WK 101/2026 INIT"), "2026-11-14", CASE, CASE, 1, "cell")])
        batch = Batch(observed=START.isoformat())
        # Exercise measurement.collect, including its normal checkpoint hooks. Replace external
        # I/O with Austrian JSON, an empty CELLAR result and a synthetic parsed public list.
        with (
            patch.dict(os.environ, MONITOR_AT_MODE="live", MONITOR_RSS_ENABLED="true", MONITOR_WK_LISTS="on"),
            patch.object(measurement, "Batch", return_value=batch),
            patch.object(at, "Client", side_effect=lambda batch, **kw: fixture.Scripted(batch, searches, items)),
            patch.object(measurement, "Client") as client,
            patch.object(measurement.tracker, "timeline"),
            patch.object(measurement.cellar, "collect"),
            patch.dict(measurement.rss.FEEDS, clear=True),
            patch.object(wk_lists, "read_list", return_value=("0" * 64, parsed)) as read,
        ):
            client.return_value.batch = batch
            client.return_value.json.return_value = {"results": {"bindings": []}}
            result = production.run(collector, self.dir / "combined", mail=DRY, pdf_limit=0, now=START)
        # The omitted daily feed windows make this a partial collection with a committed publication.
        self.assertEqual(result["status"], "partial", result)
        self.assertEqual(result["parliament_at"]["mode"], "live")
        self.assertEqual(result["wk_lists"]["discovered"][list_ref.key], ["rss"])
        self.assertEqual(result["wk_lists"]["read"], [list_ref.key])
        self.assertEqual(read.call_args.args[1].key, list_ref.key)
        rows = self.conn.execute(
            """SELECT entity_key,source FROM monitor.source_observation
               WHERE kind='version' AND source IN ('rss','parlament_at','wk_list')""").fetchall()
        self.assertTrue({(list_ref.key, "rss"), ("WK 900/2026 INIT", "parlament_at"),
                         ("WK 101/2026 INIT", "wk_list")}.issubset(rows), rows)
        self.assertGreater(self.scalar("SELECT count(*) FROM monitor.collection_queue WHERE case_id=%s", (CASE,)), 0)
        self.assertEqual(self.conn.execute(
            """SELECT meeting_id FROM monitor.relation WHERE kind='meeting_document' AND version_id=%s""",
            ("WK 900/2026 INIT",)).fetchall(), [("at:WPSYN:2026-11-17",)])


if __name__ == "__main__":
    unittest.main()
