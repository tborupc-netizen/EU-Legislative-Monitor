"""Hosted installation tool against disposable PostgreSQL databases, optionally with the real CLI.

Set SUPABASE_CLI to a Supabase CLI binary to exercise `db push`. The CLI insists on TLS, so the
test server must offer it. Set MONITOR_TEST_HOSTED_DEFAULTS=1 to simulate disabled automatic grants
and automatic RLS.
"""

import contextlib
import io
import json
import os
import unittest
import uuid
from unittest import mock

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from scripts import supabase_install as si
from tests.postgres.fixtures import ROOT, setup_files

ADMIN = os.environ.get("MONITOR_TEST_DATABASE_URL")
CLI = os.environ.get("SUPABASE_CLI")


@unittest.skipUnless(ADMIN, "Set MONITOR_TEST_DATABASE_URL for disposable PostgreSQL tests")
class InstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = psycopg.connect(ADMIN, autocommit=True)
        cls.addClassCleanup(cls.admin.close)

    def database(self, migrate=True, history=False):
        name = "eulm_inst_" + uuid.uuid4().hex[:12]
        self.admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(name)))
        self.addCleanup(
            self.admin.execute, sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        url = make_conninfo(ADMIN, dbname=name, sslmode="require" if self.tls() else "disable")
        conn = psycopg.connect(make_conninfo(ADMIN, dbname=name), autocommit=True)
        self.addCleanup(conn.close)
        files = setup_files()
        for path in files if migrate else [f for f in files if "migrations" not in str(f)]:
            with conn.transaction():
                conn.execute(path.read_text())
        if history:
            conn.execute("""CREATE SCHEMA supabase_migrations;
                CREATE TABLE supabase_migrations.schema_migrations(version text PRIMARY KEY, statements text[], name text)""")
            for version, name_ in si.local_versions().items():
                conn.execute("INSERT INTO supabase_migrations.schema_migrations VALUES (%s,'{}',%s)", (version, name_))
        return url, conn

    def tls(self):
        if not hasattr(self.__class__, "_tls"):
            self.__class__._tls = self.admin.execute("SELECT current_setting('ssl')").fetchone()[0] == "on"
        return self.__class__._tls

    def run_tool(self, url, *args):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"SUPABASE_ADMIN_DB_URL": url}), contextlib.redirect_stdout(out):
            code = si.main([*args, "--local-test", "--cli", CLI or "supabase-cli-not-configured"])
        text = out.getvalue()
        start = text.rfind("\n{\n") + 1 if "\n{\n" in text else text.find("{")
        return code, json.loads(text[start:]), text

    def require_tls(self):
        if not self.tls():
            self.skipTest("The test server does not offer TLS")

    def test_manifest_of_the_migrations_matches_the_committed_expectation(self):
        _, conn = self.database()
        actual = si.manifest(conn)
        expected = json.loads((ROOT / "supabase/expected-schema.json").read_text())
        if os.environ.get("MONITOR_TEST_HOSTED_DEFAULTS") == "1":
            problems, extra = si.compare(expected, actual)
            self.assertEqual(problems, [])
            self.assertIn("monitor.collection_config", extra)
        else:
            self.assertEqual(json.loads(json.dumps(actual)), expected)

    def test_preflight_refuses_unmanaged_divergent_and_out_of_order_states(self):
        url, _ = self.database(migrate=True)
        code, report, _ = self.run_tool(url, "preflight")
        self.assertEqual(code, 3)
        self.assertIn("without migration history", report["refused"])
        url, conn = self.database(migrate=True, history=True)
        conn.execute("INSERT INTO supabase_migrations.schema_migrations VALUES ('20990101000000','{}','future')")
        code, report, _ = self.run_tool(url, "preflight")
        self.assertIn("not in this repository", report["refused"])
        url, conn = self.database(migrate=False)
        conn.execute("""CREATE SCHEMA supabase_migrations;
            CREATE TABLE supabase_migrations.schema_migrations(version text PRIMARY KEY, statements text[], name text);
            INSERT INTO supabase_migrations.schema_migrations VALUES ('20261201000100','{}','production')""")
        code, report, _ = self.run_tool(url, "preflight")
        self.assertIn("older than the newest applied", report["refused"])

    def test_verify_detects_missing_history_policies_and_extra_privileges(self):
        url, conn = self.database(migrate=True, history=True)
        code, report, _ = self.run_tool(url, "verify")
        self.assertEqual((code, report["problems"]), (0, []))
        conn.execute("GRANT SELECT ON public.monitor_versions TO anon")
        conn.execute("DROP POLICY own_watches ON public.monitor_watches")
        conn.execute("ALTER TABLE public.monitor_notification_settings DISABLE ROW LEVEL SECURITY")
        conn.execute("DELETE FROM supabase_migrations.schema_migrations WHERE version='20261201000100'")
        code, report, _ = self.run_tool(url, "verify")
        self.assertEqual(code, 2)
        text = "\n".join(report["problems"])
        for needle in ("20261201000100", '"anon"', "own_watches", "RLS is not enabled on public.monitor_notification_settings"):
            self.assertIn(needle, text)

    @unittest.skipUnless(CLI, "Set SUPABASE_CLI to run supabase db push")
    def test_cli_dry_run_confirmed_install_and_rerun(self):
        self.require_tls()
        url, conn = self.database(migrate=False)
        code, report, output = self.run_tool(url, "push")
        self.assertEqual(code, 0, output)
        self.assertEqual(report["pending"], sorted(si.local_versions()))
        self.assertIn("Would push these migrations", output)
        self.assertIsNone(conn.execute("SELECT to_regnamespace('monitor')").fetchone()[0])
        code, report, _ = self.run_tool(url, "push", "--mode", "apply", "--confirm", "wrong")
        self.assertEqual(code, 3)
        self.assertIsNone(conn.execute("SELECT to_regnamespace('monitor')").fetchone()[0])
        code, report, output = self.run_tool(url, "push", "--mode", "apply", "--confirm", "local-test")
        self.assertEqual(code, 0, output)
        self.assertTrue(report["verification"]["ok"], report["verification"]["problems"])
        recorded = dict(conn.execute("SELECT version,name FROM supabase_migrations.schema_migrations"))
        self.assertEqual(recorded, si.local_versions())
        code, report, output = self.run_tool(url, "push")
        self.assertEqual((code, report["pending"]), (0, []))
        self.assertIn("Remote database is up to date", output)
        password = conninfo_to_dict(url).get("password")
        if password:
            # '::add-mask::' lines instruct GitHub to hide the value and are never shown in the log.
            shown = "\n".join(line for line in output.splitlines() if not line.startswith("::add-mask::"))
            self.assertNotIn(password, shown)
        code, report, output = self.run_tool(url, "push", "--mode", "apply", "--confirm", "local-test")
        self.assertEqual(code, 0, output)
        self.assertNotIn("Applying migration", output)


if __name__ == "__main__":
    unittest.main()
