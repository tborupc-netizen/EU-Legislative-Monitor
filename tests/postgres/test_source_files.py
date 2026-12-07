"""Direct file links from the Austrian Parliament's EU database (public.monitor_source_files).

Synthetic copies recorded with the adapter's own `record`, published with the importer, read as the
`authenticated` role. The collector never requests these files; the view only gives their address.
Run with MONITOR_TEST_DATABASE_URL set to a disposable PostgreSQL server.
"""

import json
import os
import unittest
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.backend.importer import import_checkpoint
from scripts.monitor.model import Batch, Reference
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.store import Store
from tests.postgres.fixtures import setup_files

CASE = "2026/0901(COD)"
STAMP = "2026-12-05T06:00:00+00:00"
LATER = "2026-12-06T06:00:00+00:00"
U1 = uuid.UUID(int=1)


def pdf(inr):
    return f"{at.ROOT}/dokument/XXVIII/EU/{inr}/imfname_{inr}.pdf"


def copy(number, inr, *, language=None, multilingual=False, marking="PUBLIC", shown=True):
    ref = Reference("Council", "ST", number, 2026, "INIT")
    return at.Copy(ref, f"{inr}/EU XXVIII.GP", at.ITEM.format(gp="XXVIII", inr=inr), "Synthetic title", language,
                   marking, "2026-12-03", "2026-12-04", "CIxP Übermittlung", shown, pdf(inr) if shown else None,
                   multilingual)


ENGLISH = copy(100, 1001, language="en")
MULTILINGUAL = copy(200, 2001, multilingual=True)
GERMAN = copy(300, 3001, language="de")
RESTRICTED = copy(400, 4001, multilingual=True, marking="LIMITE", shown=False)
BOTH = (copy(500, 5001, language="en"), copy(500, 5002, multilingual=True))


def batch(observed, copies):
    b = Batch(observed=observed)
    for c in copies:
        at.record(b, c, CASE, "confirmed", "Interinstitutional dossier listed on the item", None)
    return b


@unittest.skipUnless(
    os.environ.get("MONITOR_TEST_DATABASE_URL"),
    "Set MONITOR_TEST_DATABASE_URL for disposable PostgreSQL tests",
)
class SourceFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin = os.environ["MONITOR_TEST_DATABASE_URL"]
        cls.admin = psycopg.connect(admin, autocommit=True)
        cls.name = "eulm_test_" + uuid.uuid4().hex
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
        self.state = Store(self.path)
        self.addCleanup(self.state.db.close)

    def publish(self, b):
        self.state.apply(b)
        import_checkpoint(self.conn, self.path)

    def links(self):
        self.conn.execute("RESET ROLE")
        self.conn.execute("SET LOCAL ROLE authenticated")
        self.conn.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps({"sub": str(U1)}),))
        rows = self.conn.execute(
            "SELECT version_id,language,url,source_page FROM public.monitor_source_files ORDER BY 1,2,3"
        ).fetchall()
        self.conn.execute("RESET ROLE")
        return rows

    def test_english_and_multilingual_copies_only(self):
        self.publish(batch(STAMP, [ENGLISH, MULTILINGUAL, GERMAN, RESTRICTED, *BOTH]))
        self.assertEqual(self.links(), [
            ("ST 100/2026 INIT", "en", pdf(1001), ENGLISH.url),
            ("ST 200/2026 INIT", "mul", pdf(2001), MULTILINGUAL.url),
            # A version with an English and a multilingual copy has both; the site prefers English.
            ("ST 500/2026 INIT", "en", pdf(5001), BOTH[0].url),
            ("ST 500/2026 INIT", "mul", pdf(5002), BOTH[1].url),
        ])
        # The multilingual copy has no edition: no language is invented for it.
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM monitor.edition WHERE version_id IN ('ST 200/2026 INIT','ST 400/2026 INIT')"
        ).fetchone()[0], 0)

    def test_a_file_that_is_no_longer_shown_loses_its_link(self):
        self.publish(batch(STAMP, [ENGLISH, MULTILINGUAL]))
        self.assertEqual(len(self.links()), 2)
        # The collector keeps earlier payload values (access, address) when a later observation omits
        # them; the later at_file_shown false still removes the link.
        withdrawn = [copy(100, 1001, language="en", shown=False), copy(200, 2001, multilingual=True, shown=False)]
        self.publish(batch(LATER, withdrawn))
        payload = self.conn.execute(
            "SELECT payload FROM monitor.source_observation WHERE kind='version' AND entity_key='ST 200/2026 INIT' "
            "ORDER BY observed DESC LIMIT 1"
        ).fetchone()[0]
        self.assertEqual((payload["access"], payload["at_file_link"], payload["at_file_shown"]),
                         ("public", pdf(2001), False))
        self.assertEqual(self.links(), [])

    def test_the_address_is_checked_again_in_the_database(self):
        self.publish(batch(STAMP, [MULTILINGUAL]))
        good = {"access": "public", "at_marking": "PUBLIC", "at_file_shown": True, "at_file_language": "mul",
                "at_file_link": pdf(9001)}
        cases = {
            "foreign host": {**good, "at_file_link": "https://example.org/dokument/XXVIII/EU/9001/a.pdf"},
            "query": {**good, "at_file_link": pdf(9001) + "?download=1"},
            "item page": {**good, "at_file_link": at.ITEM.format(gp="XXVIII", inr=9001)},
            "not marked public": {**good, "at_marking": "LIMITE"},
            "no language mark": {k: v for k, v in good.items() if k != "at_file_language"},
            "German": {**good, "at_file_language": "de"},
        }
        rows = [("version", f"ST {9000 + i}/2026 INIT", "parlament_at", payload)
                for i, payload in enumerate(cases.values(), 1)]
        rows.append(("version", "ST 9100/2026 INIT", "register", good))
        for kind, key, source, payload in rows:
            self.conn.execute(
                """INSERT INTO monitor.source_observation(kind,entity_key,source,url,locator,observed,basis,payload)
                   VALUES (%s,%s,%s,%s,'x',%s,'synthetic',%s)""",
                (kind, key, source, at.ITEM.format(gp="XXVIII", inr=9000), STAMP, json.dumps(payload)),
            )
        self.assertEqual([r[0] for r in self.links()], ["ST 200/2026 INIT"])

    def test_payload_stays_closed_and_anon_reads_nothing(self):
        self.publish(batch(STAMP, [MULTILINGUAL]))
        self.conn.execute("SET LOCAL ROLE authenticated")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.conn.execute("SELECT payload FROM monitor.source_observation")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM monitor.source_observation WHERE file_link IS NOT NULL").fetchone()[0], 1)
        self.conn.execute("RESET ROLE")
        self.conn.execute("SET LOCAL ROLE anon")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege), self.conn.transaction():
            self.conn.execute("SELECT * FROM public.monitor_source_files")
        self.conn.execute("RESET ROLE")


if __name__ == "__main__":
    unittest.main()
