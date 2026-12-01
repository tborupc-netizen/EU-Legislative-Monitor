"""The production baseline workflow step against disposable databases, as the restricted collector.

Runs .github/scripts/production-baseline.sh, the same script the workflow runs. Set
MONITOR_TEST_HOSTED_DEFAULTS=1 to simulate disabled automatic grants and automatic RLS.
"""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from scripts.backend.mail import MailSettings
from scripts.backend.notifications import build_digests
from scripts.backend.production import RUN_LOCK
from scripts.monitor.store import Store
from tests.postgres.fixtures import ROOT, setup_files
from tests.postgres.test_backend import CASE, seed

ADMIN = os.environ.get("MONITOR_TEST_DATABASE_URL")


@unittest.skipUnless(ADMIN, "Set MONITOR_TEST_DATABASE_URL for disposable PostgreSQL tests")
class BaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = psycopg.connect(ADMIN, autocommit=True)
        cls.addClassCleanup(cls.admin.close)
        cls.tls = cls.admin.execute("SELECT current_setting('ssl')").fetchone()[0] == "on"

    def setUp(self):
        self.name = "eulm_base_" + uuid.uuid4().hex[:12]
        self.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(self.name)))
        self.addCleanup(self.admin.execute,
                        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.name)))
        self.owner = psycopg.connect(make_conninfo(ADMIN, dbname=self.name), autocommit=True)
        self.addCleanup(self.owner.close)
        for path in setup_files():
            with self.owner.transaction():
                self.owner.execute(path.read_text())
        # The restricted login, as in production: a member of monitor_collector with a password.
        self.role, self.password = "eulm_collector_" + uuid.uuid4().hex[:8], uuid.uuid4().hex
        self.admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE monitor_collector").format(
            sql.Identifier(self.role), sql.Literal(self.password)))
        self.addCleanup(self.admin.execute, sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(self.role)))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.url = make_conninfo(ADMIN, dbname=self.name, user=self.role, password=self.password,
                                 sslmode="require" if self.tls else "disable")
        # A synthetic phase 1B checkpoint with two cases, three versions and five text pages.
        self.checkpoint = self.dir / "phase1b" / "monitor.sqlite"
        self.checkpoint.parent.mkdir()
        state = Store(self.checkpoint)
        seed(state)
        state.db.close()
        with open(self.checkpoint, "rb") as f:
            self.sha = hashlib.file_digest(f, "sha256").hexdigest()
        self.provenance = self.dir / "provenance.json"
        self.provenance.write_text(json.dumps({
            "artifact": "phase-1b-state-4242-2", "run_id": 4242, "run_attempt": 2,
            "workflow": "phase-1b.yml", "sha256": self.sha}))
        self.summary = self.dir / "summary.md"
        self.summary.write_text("")
        self.outputs = []

    def step(self, mode, confirm="", url=None, expected=0):
        env = {**os.environ, "MONITOR_DATABASE_URL": url or self.url, "REPORT_DIR": str(self.dir / "reports"),
               "CHECKPOINT": str(self.checkpoint), "PROVENANCE": str(self.provenance), "CONFIRM": confirm,
               "GITHUB_STEP_SUMMARY": str(self.summary)}
        env.pop("GITHUB_ACTIONS", None)
        result = subprocess.run([str(ROOT / ".github/scripts/production-baseline.sh"), mode, "--local-test"],
                                cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        report_file = self.dir / "reports" / "baseline.json"
        self.outputs += [result.stdout, result.stderr, report_file.read_text() if report_file.exists() else ""]
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(report_file.read_text())

    def lineages(self):
        return self.owner.execute("SELECT count(*) FROM monitor.collector_lineage").fetchone()[0]

    def test_dry_run_apply_verification_and_refusals(self):
        dry = self.step("dry-run")
        self.assertTrue(dry["ready_for_apply"])
        self.assertEqual(dry["checkpoint"], {**dry["checkpoint"], "cases": 2, "documents": 2, "versions": 3,
                                             "text_pages": 5, "runs": 1})
        self.assertEqual(dry["provenance"]["sha256"], self.sha)
        self.assertEqual(dry["database"]["state"]["lineage"], 0)
        self.assertEqual(self.lineages(), 0)
        self.assertEqual(self.owner.execute("SELECT count(*) FROM monitor.collection_run").fetchone()[0], 0)
        self.assertIn("klar til import", self.summary.read_text())
        self.assertIn("phase-1b-state-4242-2, run 4242, attempt 2", self.summary.read_text())

        refused = self.step("apply", "vikqbxptsmgxwbpgbrzp", expected=3)
        self.assertIn("confirmation", refused["refused"])
        self.assertEqual(self.lineages(), 0)

        done = self.step("apply", "local-test")
        verification = done["verification"]
        self.assertTrue(verification["ok"], verification["problems"])
        self.assertEqual(verification["integrity_equal"], verification["integrity_checks"])
        self.assertEqual(verification["notifications"], 0)
        self.assertEqual(done["import"]["baseline_digest"], self.sha)
        self.assertEqual(done["import"]["configured"], ["2021/0106(COD)", CASE])
        lineage = self.owner.execute(
            "SELECT baseline_digest,baseline_source,baseline_last_run FROM monitor.collector_lineage").fetchone()
        self.assertEqual(lineage[0], self.sha)
        self.assertIn("phase-1b-state-4242-2 run 4242 attempt 2", lineage[1])
        self.assertIn("importeret og verificeret", self.summary.read_text())

        # History is baseline: a user who follows a case afterwards gets no mail for it.
        user = uuid.uuid4()
        self.owner.execute("INSERT INTO auth.users VALUES (%s,'a@example.invalid')", (user,))
        self.owner.execute("INSERT INTO public.monitor_watches(user_id,case_id) VALUES (%s,%s)", (user, CASE))
        with psycopg.connect(self.url, autocommit=True) as collector:
            settings = MailSettings("dry-run", None, "https://monitor.example", None, None)
            self.assertEqual(build_digests(collector, settings, __import__("datetime").date(2026, 12, 1))["digests"], 0)

        again = self.step("apply", "local-test", expected=2)
        self.assertIn("already exists", again["not_ready"])
        self.assertIn("already exists", self.step("dry-run", expected=2)["not_ready"])
        self.assertEqual(self.lineages(), 1)
        self.assert_no_secrets()

    def test_refuses_administrator_lock_and_wrong_checkpoint(self):
        admin_url = make_conninfo(ADMIN, dbname=self.name, sslmode="require" if self.tls else "disable")
        self.assertIn("restricted collector", self.step("dry-run", url=admin_url, expected=3)["refused"])
        with psycopg.connect(make_conninfo(ADMIN, dbname=self.name), autocommit=True) as other:
            other.execute("SELECT pg_advisory_lock(%s)", (RUN_LOCK,))
            locked = self.step("apply", "local-test", expected=2)
            self.assertIn("collection lock", locked["not_ready"])
        self.assertEqual(self.lineages(), 0)
        data = json.loads(self.provenance.read_text())
        self.provenance.write_text(json.dumps({**data, "sha256": "0" * 64}))
        self.assertIn("SHA-256", self.step("dry-run", expected=3)["refused"])
        self.provenance.write_text(json.dumps({**data, "artifact": "production-checkpoint-1-1"}))
        self.assertIn("not a phase 1B", self.step("dry-run", expected=3)["refused"])
        self.assert_no_secrets()

    def test_database_with_data_but_no_lineage_is_not_overwritten(self):
        from scripts.backend.importer import import_checkpoint

        import_checkpoint(self.owner, self.checkpoint)
        report = self.step("dry-run", expected=2)
        self.assertIn("without a lineage", report["not_ready"])
        self.assertEqual(self.lineages(), 0)

    def assert_no_secrets(self):
        for text in [*self.outputs, self.summary.read_text()]:
            self.assertNotIn(self.password, text)
            self.assertNotRegex(text, r"postgres(ql)?://[^*]")


if __name__ == "__main__":
    unittest.main()
