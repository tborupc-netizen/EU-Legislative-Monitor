"""Incremental projection of the retained RSS archive (scripts/backend/rss_inbox.py), against a real,
disposable PostgreSQL database. All RSS reads and writes go through a restricted login role that is a
member of monitor_collector, as in production. The feed items are synthetic."""

import os
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from scripts.backend import rss_inbox
from scripts.monitor import report
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.sources import document_feeds as feeds
from scripts.monitor.store import Store
from scripts.monitor.targets import Study
from tests.postgres.fixtures import setup_files

A, B = "2023/0101(COD)", "2023/0202(COD)"
REGISTER = Evidence("register", "https://www.consilium.europa.eu/en/documents/", "entry", "Synthetic register entry")


def item(guid, number, subject, access="unknown", link="", version="INIT", category=()):
    ref = reference(f"ST {number} {version}")
    return {"guid": guid, "base": ref.base, "version": ref.key, "access": access, "source_time": "2026-01-01",
            "fields": {"title": [f"ST {number} {version}"], "description": [subject], "link": [link],
                       "category": list(category)}}


def legacy_projection(conn, batch, studies, known, prior):
    """The projection before December 2026, frozen for comparison: the whole archive on every run,
    and a document became tracked from its first matching row in archive order."""
    matchers = rss_inbox.build_matchers(batch, studies, known, prior)
    tracked = set(prior["version"])
    with conn.transaction(), conn.cursor(name="legacy_full") as cur:
        cur.execute("""SELECT a.channel,a.first_seen,p.item FROM monitor.rss_appearance a
                       JOIN monitor.rss_payload p USING(digest) ORDER BY a.first_seen,a.channel,a.guid""")
        for channel, observed, row in cur:
            matches = {m.case: evidence for m in matchers if (evidence := m.match(row))}
            if matches or row["version"] in tracked:
                feeds.project(batch, channel, observed.isoformat(), row, matches)
                tracked.add(row["version"])
    with conn.transaction(), conn.cursor(name="legacy_compact") as cur:
        cur.execute(rss_inbox.COMPACT_ITEMS + " ORDER BY i.first_seen,i.channel,i.guid")
        for channel, guid, observed, *values in cur:
            row = rss_inbox.compact_row(guid, *values)
            matches = {m.case: evidence for m in matchers if (evidence := m.match(row))}
            if matches and channel in feeds.CHANNELS:
                feeds.project(batch, channel, observed.isoformat(), row, matches)


def pdf(number, lang="en"):
    return f"https://data.consilium.europa.eu/doc/document/ST-{number.replace(' ', '-')}-INIT/{lang}/pdf"


@unittest.skipUnless(os.environ.get("MONITOR_TEST_DATABASE_URL"), "Set MONITOR_TEST_DATABASE_URL")
class IncrementalArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_dsn = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(cls.admin_dsn, autocommit=True)
        cls.addClassCleanup(cls.admin.close)
        cls.template = "eulm_rss_" + uuid.uuid4().hex[:12]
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
        self.name = "eulm_rssi_" + uuid.uuid4().hex[:12]
        self.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
            sql.Identifier(self.name), sql.Identifier(self.template)))
        self.addCleanup(self.drop, self.name)
        self.dsn = make_conninfo(self.admin_dsn, dbname=self.name)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        role = "eulm_rss_" + uuid.uuid4().hex[:8]
        password = uuid.uuid4().hex
        self.admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE monitor_collector").format(
            sql.Identifier(role), sql.Literal(password)))
        # Cleanups run last-in first-out: the database (and its grants) goes before the role.
        self.addCleanup(self.admin.execute, sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        self.addCleanup(self.drop, self.name)
        params = conninfo_to_dict(self.dsn)
        params.update(user=role, password=password)
        self.collector_dsn = make_conninfo(**params)
        self.collector = self.connect()
        self.assertEqual(self.collector.execute(
            """SELECT rolsuper, rolbypassrls, pg_has_role(current_user,'monitor_collector','USAGE'),
                      row_security_active('monitor.rss_appearance'), row_security_active('monitor.rss_document_index')
               FROM pg_roles WHERE rolname=current_user""").fetchone(), (False, False, True, True, True))
        self.stamp = 0

    def connect(self):
        conn = psycopg.connect(self.collector_dsn, autocommit=True)
        self.addCleanup(conn.close)
        return conn

    # Helpers ------------------------------------------------------------------------------------
    def poll(self, channel, rows, when=None, conn=None):
        if when is None:
            self.stamp += 1
            when = f"2026-11-{1 + self.stamp // 6:02}T{(self.stamp % 6) * 4:02}:00:00+00:00"
        return rss_inbox.save_window(conn or self.collector, channel, when, rows)

    def store(self, name):
        store = Store(self.dir / f"{name}.sqlite")
        self.addCleanup(store.db.close)
        return store

    @staticmethod
    def known(prior, studies):
        return {case: {r["right"] for r in report.relations(prior, "case_document", case)
                       if r["confidence"] == "confirmed"} for case in studies}

    def project(self, store, studies, observed, *, save=True, **options):
        prior = store.view()
        batch = Batch(observed=observed)
        progress = rss_inbox.project_archive(self.collector, batch, studies, self.known(prior, studies), prior,
                                             store.db, **options)
        if save:
            store.apply(batch, hook=progress.save)
        check = next(c for c in batch.checks if c.get("feed") == "retained_document_history")
        return check, batch

    @staticmethod
    def rss_state(store):
        facts = store.db.execute(
            "SELECT kind,key,url,locator,observed,data FROM facts WHERE source='rss' ORDER BY 1,2,3,4").fetchall()
        access = store.db.execute(
            "SELECT * FROM access_log WHERE source='rss' ORDER BY kind,key,url,locator,observed,access").fetchall()
        return [tuple(r) for r in facts], [tuple(r) for r in access]

    def other_source(self, stores, observed, documents=(), relations=()):
        """The same non-RSS facts in every store, as another source of the daily run would add them."""
        for store in stores:
            b = Batch(observed=observed)
            for key in documents:
                b.document(reference(key), REGISTER, access="unknown")
            for case, key in relations:
                b.document(reference(key), REGISTER, access="unknown")
                b.relate("case_document", case, reference(key).key, REGISTER, "confirmed")
            store.apply(b)

    # Tests ----------------------------------------------------------------------------------------
    def test_incremental_projection_equals_the_full_projection(self):
        chemical = Study(None, ["chemical safety"], [])
        studies = {A: chemical}
        # Items that left the feeds more than 365 days ago are pruned; one stays in the compact index.
        self.poll("en/LD", [item("old", "60 2023", "Chemical safety assessment")], "2024-01-01T01:00:00+00:00")
        self.poll("en/LD", [item("filler", "61 2023", "Agriculture")], "2024-01-01T05:00:00+00:00")
        self.poll("en/LD", [item("a1", "100 2026", "Proposal on chemical safety"),
                            item("u1", "101 2026", "Agriculture statistics"),
                            item("w1", "102 2026", "Water reuse regulation"),
                            item("b1", "104 2026", "Unrelated title", version="REV 1"),
                            item("bio", "106 2026", "Biocidal products update"),
                            item("filler", "61 2023", "Agriculture")])
        self.poll("da/LD", [item("a1da", "100 2026", "Forslag om kemikaliesikkerhed")])
        inc, full, legacy = self.store("incremental"), self.store("full"), self.store("legacy")

        def run(day, expect_mode=None, **options):
            observed = f"2026-12-{day:02}T06:00:00+00:00"
            checks = self.project(inc, studies, observed, **options)[0], self.project(
                full, studies, observed, rematch=True)[0]
            prior, batch = legacy.view(), Batch(observed=observed)
            legacy_projection(self.collector, batch, studies, self.known(prior, studies), prior)
            legacy.apply(batch)
            if expect_mode:
                self.assertEqual(checks[0]["mode"], expect_mode, checks[0])
            return checks[0]

        def same():
            self.assertEqual(self.rss_state(inc), self.rss_state(full))

        first = run(1, "full")
        self.assertEqual(first["reason"], "no_snapshot")
        same()
        self.assertIn("ST 100/2026 INIT", full.view()["version"])
        self.assertIn("ST 60/2023 INIT", full.view()["version"])
        # Nothing changed: the incremental run reads nothing from the archive.
        quiet = run(2, "incremental")
        self.assertEqual(quiet["rows_read"], {})
        same()
        # The earlier projection tracked a document from its first matching row on and reached the
        # Danish item of ST 100 one run later; after that run it holds the same facts.
        self.assertEqual(self.rss_state(legacy), self.rss_state(inc))
        # Access changes on one item, a new item names the procedure, and an old item is pruned.
        self.poll("en/LD", [item("a1", "100 2026", "Proposal on chemical safety", access="public", link=pdf("100 2026")),
                            item("x1", "103 2026", f"{A} amendments"),
                            item("filler", "61 2023", "Agriculture")])
        rss_inbox.prune(self.collector)
        self.assertEqual(self.collector.execute(
            "SELECT count(*) FROM monitor.rss_appearance WHERE guid='old'").fetchone()[0], 0)
        changed = run(3, "incremental")
        self.assertLess(sum(changed["rows_read"].values()), 10, changed)
        same()
        self.assertEqual(inc.view()["version"]["ST 100/2026 INIT"]["access"], "public")
        # Another source makes ST 101 known (tracked) and confirms ST 104 INIT for the case: the
        # tracked item and the item of the same base document (ST 104 REV 1) are read by number.
        self.other_source((inc, full, legacy), "2026-12-04T05:00:00+00:00", documents=["ST 101 2026 INIT"],
                          relations=[(A, "ST 104 2026 INIT")])
        targeted = run(4, "incremental")
        self.assertEqual(set(targeted["rows_read"]), {"targeted", "tracked"}, targeted)
        same()
        self.assertTrue(any(r["right"] == "ST 104/2026 REV 1" and r["confidence"] == "probable"
                            for r in report.relations(inc.view(), "case_document", A)))
        # A new case is reviewed against the whole archive over several runs (two rows a run).
        studies[B] = Study(None, ["water reuse"], [])
        reviews = []
        for day in range(5, 25):
            if day == 6:
                # New items are matched for the new case while its review is under way.
                self.poll("en/THMCOM", [item("w2", "105 2026", "Water reuse targets")])
            check = run(day, budget=2)
            reviews.append(check["reviews_open"])
            if not check["reviews_open"]:
                break
            self.assertLessEqual(check["rows_read"].get("review", 0), 7, check)
            if day == 6:
                self.assertTrue(any(r["right"] == "ST 105/2026 INIT"
                                    for r in report.relations(inc.view(), "case_document", B)))
        self.assertEqual(reviews[0], [B])
        self.assertGreater(len(reviews), 2)
        self.assertEqual(reviews[-1], [])
        same()
        # Changed keywords: the case is reviewed again and finds an item it did not match before.
        studies[A] = Study(None, ["chemical safety", "biocidal products"], [])
        for day in range(25, 30):
            if not run(day, budget=1000)["reviews_open"]:
                break
        same()
        self.assertTrue(any(r["right"] == "ST 106/2026 INIT" for r in report.relations(inc.view(), "case_document", A)))
        self.assertEqual(run(30, "incremental")["rows_read"], {})
        same()
        self.assertEqual(self.rss_state(legacy), self.rss_state(inc))

    def test_a_poll_that_commits_after_the_snapshot_is_read_by_the_next_run(self):
        studies = {A: Study(None, ["chemical safety"], [])}
        state = self.store("state")
        self.project(state, studies, "2026-12-01T06:00:00+00:00")
        slow, other = self.connect(), self.connect()
        slow.execute("BEGIN")
        # The poll starts first and gets the earlier timestamp, but commits after the next run's
        # snapshot. Another writer meanwhile commits a row with a later timestamp.
        self.poll("en/LD", [item("late", "200 2026", "Chemical safety, late commit")],
                  "2026-12-01T08:00:00+00:00", conn=slow)
        rss_inbox.index_window(other, "en/THMCOM", datetime.fromisoformat("2026-12-01T09:00:00+00:00"),
                               [item("early", "201 2026", "Chemical safety, early commit")])
        first, _ = self.project(state, studies, "2026-12-01T10:00:00+00:00")
        self.assertEqual(first["rows_read"]["delta"], 1)
        self.assertIn("ST 201/2026 INIT", state.view()["version"])
        self.assertNotIn("ST 200/2026 INIT", state.view()["version"])
        slow.execute("COMMIT")
        second, _ = self.project(state, studies, "2026-12-01T11:00:00+00:00")
        self.assertEqual(second["rows_read"]["delta"], 1)
        self.assertIn("ST 200/2026 INIT", state.view()["version"])
        self.assertEqual(self.project(state, studies, "2026-12-01T12:00:00+00:00")[0]["rows_read"], {})

    def test_a_run_that_is_not_published_is_read_again(self):
        studies = {A: Study(None, ["chemical safety"], [])}
        state = self.store("state")
        self.project(state, studies, "2026-12-01T06:00:00+00:00")
        self.poll("en/LD", [item("n1", "300 2026", "Chemical safety", access="public", link=pdf("300 2026"))])
        # The run fails before publication: its working copy, with the new snapshot, is discarded.
        failed, batch = self.project(state, studies, "2026-12-02T06:00:00+00:00", save=False)
        self.assertEqual(failed["rows_read"]["delta"], 1)
        self.assertTrue(batch.facts)
        again, _ = self.project(state, studies, "2026-12-03T06:00:00+00:00")
        self.assertEqual(again["rows_read"]["delta"], 1)
        once = self.rss_state(state)
        self.assertEqual(self.project(state, studies, "2026-12-04T06:00:00+00:00")[0]["rows_read"], {})
        self.assertEqual(self.rss_state(state), once)
        self.assertEqual(state.db.execute(
            "SELECT count(*) FROM access_log WHERE key='ST 300/2026 INIT@en'").fetchone()[0], 1)

    def test_full_projection_when_needed(self):
        studies = {A: Study(None, ["chemical safety"], [])}
        self.poll("en/LD", [item("a1", "100 2026", "Chemical safety")])
        state = self.store("state")
        self.assertEqual(self.project(state, studies, "2026-12-01T06:00:00+00:00")[0]["reason"], "no_snapshot")
        with patch.dict(os.environ, MONITOR_RSS_REMATCH="full"):
            self.assertEqual(self.project(state, studies, "2026-12-02T06:00:00+00:00")[0]["reason"], "rematch")
        # A restored database whose transaction counter is behind the stored snapshot.
        state.db.execute("UPDATE rss_cursor SET xmax='999999999999'")
        state.db.commit()
        self.assertEqual(self.project(state, studies, "2026-12-03T06:00:00+00:00")[0]["reason"],
                         "snapshot_regression")
        self.assertEqual(self.project(state, studies, "2026-12-04T06:00:00+00:00")[0]["mode"], "incremental")
        # A database without the change marker (before the migration): whole archive, no snapshot kept.
        with psycopg.connect(self.dsn, autocommit=True) as owner:
            owner.execute("ALTER TABLE monitor.rss_document_index DROP COLUMN change_xid")
        check, _ = self.project(state, studies, "2026-12-05T06:00:00+00:00")
        self.assertEqual((check["mode"], check["reason"]), ("full", "not_installed"))
        self.assertEqual(state.db.execute("SELECT count(*) FROM rss_cursor").fetchone()[0], 0)
        self.assertIn("ST 100/2026 INIT", state.view()["version"])

    def test_change_marker_follows_relevant_changes_only(self):
        row = item("m1", "400 2026", "Chemical safety")
        self.poll("en/LD", [row], "2026-11-01T01:00:00+00:00")

        def marker():
            return self.collector.execute(
                """SELECT (SELECT change_xid FROM monitor.rss_document_index WHERE guid='m1'),
                          (SELECT change_xid FROM monitor.rss_appearance WHERE guid='m1'
                           ORDER BY first_seen LIMIT 1)""").fetchone()

        first = marker()
        # The same window again only extends last_seen.
        self.poll("en/LD", [row], "2026-11-01T05:00:00+00:00")
        self.assertEqual(marker(), first)
        # Leaving the feed closes the appearance, which is not a change of what the daily run reads.
        self.poll("en/LD", [item("other", "401 2026", "Agriculture")], "2026-11-01T09:00:00+00:00")
        self.assertEqual(marker(), first)
        # A changed subject in the compact index is.
        self.poll("en/LD", [{**row, "fields": {**row["fields"], "description": ["Chemical safety, corrected"]}}],
                  "2026-11-01T13:00:00+00:00")
        index, appearance = marker()
        self.assertNotEqual(index, first[0])
        self.assertEqual(appearance, first[1])  # The first appearance; the corrected item opened another.


if __name__ == "__main__":
    unittest.main()
