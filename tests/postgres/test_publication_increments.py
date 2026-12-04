"""Publishing only what PostgreSQL does not have yet (scripts/backend/importer.py): the new runs with
their checks, changes and feed samples, the new feed windows and the days of the access log that
differ. Against real, disposable PostgreSQL databases. Every publication goes through a restricted
login role that is a member of monitor_collector, as in production. All data is synthetic."""

import os
import unittest
import uuid
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from scripts.backend import importer
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.store import Store
from tests.postgres.fixtures import setup_files

A, B, C = "2023/0101(COD)", "2023/0202(COD)", "2023/0303(COD)"
REGISTER = Evidence("register", "https://www.consilium.europa.eu/en/documents/", "entry", "Synthetic register entry")
TRACKER = Evidence("tracker", "https://oeil.secure.europarl.europa.eu/oeil/", "case", "Synthetic tracker entry")
TABLES = {
    "collection_run": "SELECT run_id,observed,measurement_day,complete,gaps,summary FROM monitor.collection_run",
    "source_check": "SELECT run_id,position,case_id,source,status,url,detail FROM monitor.source_check",
    "change_event": "SELECT * FROM monitor.change_event",
    "feed_window": "SELECT feed,observed,entry_count,valid FROM monitor.feed_window",
    "feed_member": "SELECT * FROM monitor.feed_member",
    "feed_sample": "SELECT * FROM monitor.feed_sample",
    "access_observation": """SELECT version_id,edition_id,source,url,locator,basis,observed,access,file_url,
                                    release_kind,strong FROM monitor.access_observation""",
}


def pdf(number, lang):
    return f"https://data.consilium.europa.eu/doc/document/ST-{number}-2023-INIT/{lang}/pdf"


def run(day, cases=(A, B), documents=(), checks=(), feed=None, old=None):
    """One synthetic collector run on 2026-11-<day>."""
    b = Batch(observed=f"2026-11-{day:02}T05:00:00+00:00")
    for case in cases:
        b.add("case", case, TRACKER, title="Procedure " + case)
    for number, case in documents:
        ref = reference(f"ST {number} 2023 INIT")
        b.document(ref, REGISTER, access="public", title=f"Document {number}")
        b.relate("case_document", case, ref.key, REGISTER)
        for lang in ("da", "en"):
            b.language(ref, lang, REGISTER, "public", url=pdf(number, lang))
    if old:
        # A fact observed on an earlier day, as the RSS projection records a poll's time.
        number, when = old
        b.document(reference(f"ST {number} 2023 INIT"), REGISTER, access="public", title=f"Document {number}")
        b.fact_times[len(b.facts) - 1] = when
    for source, case in checks:
        b.check(source, f"https://example.invalid/{source}", "parsed", **({"case": case} if case else {}))
    if feed:
        b.feed_windows.append(("documents", b.observed, [
            (f"guid-{day}-{i}", f"ST {n}/23", f"ST {n}/23 INIT", "public", "2026-11-01") for i, n in enumerate(feed)]))
    return b


@unittest.skipUnless(os.environ.get("MONITOR_TEST_DATABASE_URL"), "Set MONITOR_TEST_DATABASE_URL")
class PublicationIncrementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_dsn = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(cls.admin_dsn, autocommit=True)
        cls.addClassCleanup(cls.admin.close)
        cls.template = "eulm_pub_" + uuid.uuid4().hex[:12]
        cls.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(cls.template)))
        cls.addClassCleanup(cls.drop, cls.template)
        with psycopg.connect(make_conninfo(cls.admin_dsn, dbname=cls.template), autocommit=True) as c:
            for path in setup_files():
                with c.transaction():
                    c.execute(path.read_text())

    @classmethod
    def drop(cls, name):
        cls.admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "state.sqlite")
        self.addCleanup(self.store.db.close)
        role, password = "eulm_pub_" + uuid.uuid4().hex[:8], uuid.uuid4().hex
        self.admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE monitor_collector").format(
            sql.Identifier(role), sql.Literal(password)))
        self.addCleanup(self.admin.execute, sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        self.role = (role, password)
        self.incremental = self.database("inc")

    def database(self, label):
        """A fresh database from the template, with a superuser and a collector connection."""
        name = f"eulm_{label}_" + uuid.uuid4().hex[:12]
        self.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
            sql.Identifier(name), sql.Identifier(self.template)))
        self.addCleanup(self.drop, name)
        dsn = make_conninfo(self.admin_dsn, dbname=name)
        params = conninfo_to_dict(dsn)
        params.update(user=self.role[0], password=self.role[1])
        collector = psycopg.connect(make_conninfo(**params), autocommit=True)
        self.addCleanup(collector.close)
        owner = psycopg.connect(dsn, autocommit=True)
        self.addCleanup(owner.close)
        self.assertEqual(collector.execute(
            """SELECT rolsuper, rolbypassrls, row_security_active('monitor.source_check'),
                      row_security_active('monitor.access_observation')
               FROM pg_roles WHERE rolname=current_user""").fetchone(), (False, False, True, True))
        return collector, owner

    def publish(self, conn=None):
        """Publish the checkpoint as the collector; returns the rows staged per table."""
        staged, merge = Counter(), importer.merge

        def counted(conn, table, columns, primary, rows, **kw):
            rows = list(rows)
            staged[table] += len(rows)
            return merge(conn, table, columns, primary, rows, **kw)

        with patch.object(importer, "merge", counted):
            result = importer.import_checkpoint(conn or self.incremental[0], self.store.db)
        self.assertFalse(result["already_imported"])
        return staged

    @staticmethod
    def rows(owner, table):
        return sorted(owner.execute(TABLES[table]).fetchall(), key=repr)

    def assert_same_as_one_publication(self, *, ignore=()):
        """The incremental database holds exactly what one publication of the checkpoint gives."""
        reference_db = self.database("ref")
        importer.import_checkpoint(reference_db[0], self.store.db)
        for table in TABLES:
            got = [r for r in self.rows(self.incremental[1], table) if r not in ignore]
            self.assertEqual(got, self.rows(reference_db[1], table), table)

    def test_only_new_runs_windows_and_access_days_are_sent(self):
        self.store.apply(run(1, documents=[(1, A), (2, B)], checks=[("tracker", A), ("tracker", B), ("cellar", C),
                                                                     ("feed", None)], feed=(1, 2)))
        first = self.publish()
        self.assertEqual((first["collection_run"], first["source_check"], first["feed_member"]), (1, 4, 2))
        # C is not collected yet: its check has no case reference.
        self.assertEqual(self.incremental[1].execute(
            "SELECT case_id FROM monitor.source_check WHERE run_id=1 ORDER BY position").fetchall(),
            [(A,), (B,), (None,), (None,)])

        self.store.apply(run(2, documents=[(1, A), (3, A)], checks=[("tracker", A), ("tracker", B)], feed=(3,)))
        second = self.publish()
        # Only run 2: its run, checks, change rows, feed sample and window; access rows of day 2 only.
        self.assertEqual((second["collection_run"], second["source_check"], second["feed_window"],
                          second["feed_member"], second["feed_sample"]), (1, 2, 1, 1, 1))
        day2 = self.store.db.execute(
            "SELECT count(*) FROM access_log WHERE observed LIKE '2026-11-02%'").fetchone()[0]
        self.assertEqual(second["access_observation"], day2)
        self.assertEqual(second["change_event"], self.store.db.execute(
            "SELECT count(*) FROM changes WHERE run=2").fetchone()[0])

        # C is collected from run 3 on: its check from run 1 gets its case reference, as before.
        self.store.apply(run(3, cases=(A, B, C), checks=[("tracker", C)], old=(4, "2026-11-01T18:00:00+00:00")))
        third = self.publish()
        self.assertEqual((third["collection_run"], third["source_check"], third["feed_member"]), (1, 1, 0))
        # The fact observed on day 1 adds an access row to day 1: that day is sent again, day 2 is not.
        day1 = self.store.db.execute(
            "SELECT count(*) FROM access_log WHERE observed LIKE '2026-11-01%'").fetchone()[0]
        day3 = self.store.db.execute(
            "SELECT count(*) FROM access_log WHERE observed LIKE '2026-11-03%'").fetchone()[0]
        self.assertEqual(third["access_observation"], day1 + day3)
        self.assertEqual(self.incremental[1].execute(
            "SELECT case_id FROM monitor.source_check WHERE run_id=1 AND position=2").fetchone(), (C,))
        self.assert_same_as_one_publication()

    def test_case_references_and_access_days_follow_the_checkpoint(self):
        self.store.apply(run(1, documents=[(1, A), (2, B)], checks=[("tracker", A), ("tracker", B)], feed=(1,)))
        self.publish()
        self.store.apply(run(2, documents=[(1, A)], checks=[("tracker", A)]))
        self.publish()
        owner = self.incremental[1]
        # A closed case loses its references in PostgreSQL (scripts/backend/closing.py); while the
        # checkpoint still collects it, the next publication gives them back.
        owner.execute("UPDATE monitor.source_check SET case_id=NULL WHERE case_id=%s", (B,))
        # A reference to a case that the checkpoint does not collect is removed.
        owner.execute("INSERT INTO monitor.legislative_case(case_id) VALUES (%s)", (C,))
        owner.execute("""UPDATE monitor.source_check SET case_id=%s,detail=jsonb_set(detail,'{case}',to_jsonb(%s::text))
                         WHERE run_id=2""", (C, C))
        self.store.db.execute("UPDATE runs SET checks=json_set(checks,'$[0].case',?) WHERE id=2", (C,))
        self.store.db.commit()
        # A row the checkpoint does not have on a day it has: the day must not be taken as published
        # even when the counts agree (here: a closed case's row that its purge removes later).
        version = owner.execute("SELECT version_id FROM monitor.version ORDER BY 1 LIMIT 1").fetchone()[0]
        foreign = (version, None, "register", "https://example.invalid/closed", "entry", "Synthetic", None,
                   "public", "", "", False)
        owner.execute(
            """INSERT INTO monitor.access_observation(version_id,edition_id,source,url,locator,basis,observed,access,
                 file_url,release_kind,strong) VALUES (%s,%s,%s,%s,%s,%s,'2026-11-02T04:00:00+00:00',%s,%s,%s,%s)""",
            foreign[:6] + foreign[7:])
        self.store.apply(run(3, checks=[("tracker", A)], old=(5, "2026-11-02T03:00:00+00:00")))
        staged = self.publish()
        day2 = self.store.db.execute(
            "SELECT count(*) FROM access_log WHERE observed LIKE '2026-11-02%'").fetchone()[0]
        self.assertGreaterEqual(staged["access_observation"], day2)
        self.assertEqual(owner.execute(
            "SELECT run_id,position,case_id FROM monitor.source_check WHERE run_id<3 ORDER BY 1,2").fetchall(),
            [(1, 0, A), (1, 1, B), (2, 0, None)])
        owner.execute("DELETE FROM monitor.access_observation WHERE url=%s", (foreign[3],))
        self.assert_same_as_one_publication()


if __name__ == "__main__":
    unittest.main()
