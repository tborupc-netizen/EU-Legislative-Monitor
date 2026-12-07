"""Offline checks of the hosted installation guard rails. No database and no network."""

import re
import unittest
from pathlib import Path
from unittest import mock

try:
    import psycopg  # noqa: F401
except ImportError:  # The phase 1B regression job installs only requirements.txt.
    raise unittest.SkipTest("Requires requirements-postgres.txt") from None

from scripts import supabase_install as si

ROOT = Path(__file__).resolve().parents[1]
REF = "vikqbxptsmgxwbpgbrzp"
PW = "s3cr3t-Pa55word"
POOLER = f"postgresql://postgres.{REF}:{PW}@aws-1-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require"
WORKFLOW = ROOT / ".github/workflows/supabase-setup.yml"


class Target(unittest.TestCase):
    def test_session_pooler_and_direct_connection(self):
        self.assertEqual(si.describe_target(POOLER, REF)["kind"], "session_pooler")
        direct = f"postgresql://postgres:{PW}@db.{REF}.supabase.co:5432/postgres?sslmode=verify-full"
        self.assertEqual(si.describe_target(direct, REF)["kind"], "direct")

    def test_refusals_never_reveal_the_secret(self):
        cases = {
            "": "not set",
            POOLER.replace("?sslmode=require", ""): "TLS",
            POOLER.replace("sslmode=require", "sslmode=prefer"): "TLS",
            POOLER.replace(":5432/", ":6543/"): "transaction pooler",
            POOLER.replace(f"postgres.{REF}", "postgres.abcdefghijklmnopqrst"): "expected project",
            POOLER.replace("aws-1-eu-central-1.pooler.supabase.com", "evil.example.com"): "expected Supabase",
            POOLER.replace("/postgres?", "/other?"): "database name",
            f"postgresql://postgres:{PW}@db.{REF}.supabase.co:6543/postgres?sslmode=require": "direct",
            f"postgresql://postgres:{PW}@127.0.0.1:5432/postgres?sslmode=require": "expected Supabase",
        }
        for url, reason in cases.items():
            with self.subTest(reason=reason), self.assertRaisesRegex(si.Refused, reason) as ctx:
                si.describe_target(url, REF)
            self.assertNotIn(PW, str(ctx.exception))
        with self.assertRaisesRegex(si.Refused, "malformed"):
            si.describe_target(POOLER, "Not-A-Ref")
        with self.assertRaisesRegex(si.Refused, "loopback"):
            si.describe_target(POOLER, REF, local_test=True)
        local = si.describe_target("postgresql://postgres@127.0.0.1:5432/x?sslmode=disable", None, local_test=True)
        self.assertEqual(local["kind"], "local_test")

    def test_redaction(self):
        redact = si.Redactor(POOLER)
        text = f"failed for {POOLER} using password {PW} and postgres://a:b@c/d"
        cleaned = redact(text)
        self.assertNotIn(PW, cleaned)
        self.assertNotIn("pooler.supabase.com:5432", cleaned)
        self.assertNotIn("a:b@c", cleaned)


class Cli(unittest.TestCase):
    def test_only_db_push_with_dry_run_or_yes(self):
        calls = []

        def fake(args, **kw):
            calls.append(args)
            return mock.Mock(returncode=0, stdout=f"Connecting {POOLER}", stderr="")

        with mock.patch.object(si.subprocess, "run", fake), mock.patch("builtins.print") as out:
            si.run_cli("supabase", POOLER, si.Redactor(POOLER), dry_run=True)
            si.run_cli("supabase", POOLER, si.Redactor(POOLER), dry_run=False)
        self.assertEqual(calls[0], ["supabase", "db", "push", "--db-url", POOLER, "--dry-run"])
        self.assertEqual(calls[1], ["supabase", "db", "push", "--db-url", POOLER, "--yes"])
        printed = " ".join(str(c) for c in out.call_args_list)
        self.assertNotIn(PW, printed)

    def test_apply_requires_confirmation_before_any_cli_call(self):
        with mock.patch.dict("os.environ", {"SUPABASE_ADMIN_DB_URL": POOLER}), \
             mock.patch.object(si, "connect") as connect, \
             mock.patch.object(si, "preflight", return_value={"pending": ["x"]}), \
             mock.patch.object(si, "run_cli") as cli, mock.patch("builtins.print"):
            connect.return_value.__enter__.return_value = object()
            code = si.main(["push", "--mode", "apply", "--project-ref", REF, "--confirm", "wrong"])
        self.assertEqual(code, 3)
        cli.assert_not_called()


class Errors(unittest.TestCase):
    def run_main(self, failure):
        with mock.patch.dict("os.environ", {"SUPABASE_ADMIN_DB_URL": POOLER, "GITHUB_ACTIONS": ""}), \
             mock.patch.object(si, "connect") as connect, \
             mock.patch.object(si, "verify", side_effect=failure), \
             mock.patch("builtins.print") as out:
            connect.return_value.__enter__.return_value = object()
            code = si.main(["verify", "--project-ref", REF])
        printed = " ".join(str(c) for c in out.call_args_list)
        return code, printed

    def test_database_and_unexpected_errors_fail_with_a_redacted_report(self):
        error = psycopg.errors.InsufficientPrivilege(f"permission denied, see {POOLER}\nDETAIL: {PW}")
        code, printed = self.run_main(error)
        self.assertEqual(code, 4)
        self.assertIn("InsufficientPrivilege", printed)
        self.assertIn('"exit_code": 4', printed)
        code, printed2 = self.run_main(RuntimeError(f"broken {PW}"))
        self.assertEqual(code, 5)
        for text in (printed, printed2):
            self.assertNotIn(PW, text)
            self.assertNotIn("pooler.supabase.com:5432", text)


    def test_unparsable_connection_string_is_refused_with_a_report(self):
        # A truncated query parameter, as in a pasted secret that ends with "?sslm".
        broken = POOLER.replace("sslmode=require", "sslm")
        for command in ("push", "verify"):
            with self.subTest(command=command), \
                 mock.patch.dict("os.environ", {"SUPABASE_ADMIN_DB_URL": broken, "GITHUB_ACTIONS": "true"}), \
                 mock.patch.object(si, "connect") as connect, mock.patch("builtins.print") as out:
                code = si.main([command, "--project-ref", REF])
            printed = " ".join(str(c) for c in out.call_args_list)
            self.assertEqual(code, 3)
            self.assertIn("not a valid PostgreSQL connection string", printed)
            self.assertIn('"exit_code": 3', printed)
            self.assertNotIn(PW, printed)
            self.assertNotIn("sslm", printed.replace("sslmode=require", ""))
            connect.assert_not_called()

    def test_actions_mask_instruction_is_the_only_place_the_password_is_written(self):
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}), mock.patch("builtins.print") as out:
            si.mask_for_actions(POOLER)
        self.assertEqual(out.call_args.args[0], "::add-mask::" + PW)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_no_destructive_or_broadening_commands(self):
        steps = (ROOT / ".github/scripts/supabase-setup.sh").read_text()
        code = "\n".join(line for line in (self.text + "\n" + steps).splitlines() if not line.strip().startswith("#"))
        for forbidden in ("db reset", "migration repair", "--include-all", "--include-seed", "--include-roles",
                          "supabase link", "db pull", "drop ", "truncate", "set -x"):
            self.assertNotIn(forbidden, code.lower())
        for source in (ROOT / "scripts/supabase_install.py",):
            body = source.read_text().lower()
            self.assertNotIn('"reset"', body)
            self.assertNotIn("--include-all\"", body)

    def test_manual_main_only_dry_run_default_and_minimal_permissions(self):
        self.assertIn("workflow_dispatch:", self.text)
        self.assertNotRegex(self.text, r"\n  (push|pull_request|schedule):")
        self.assertRegex(self.text, r"default: dry-run")
        self.assertIn("environment: supabase-setup", self.text)
        self.assertIn("github.ref == 'refs/heads/main'", self.text)
        self.assertIn("SUPABASE_ADMIN_DB_URL: ${{ secrets.SUPABASE_ADMIN_DB_URL }}", self.text)
        self.assertRegex(self.text, r"permissions:\n  contents: read\n")
        self.assertIn(f"EXPECTED_PROJECT_REF: {REF}", self.text)
        # The pinned CLI is checksum-verified.
        self.assertRegex(self.text, r"gh release download v2\.75\.0 -R supabase/cli")
        self.assertRegex(self.text, r"[0-9a-f]{64}  supabase_linux_amd64\.tar\.gz")

    def test_workflow_runs_the_tested_step_script_and_fails_on_real_errors(self):
        self.assertIn('run: .github/scripts/supabase-setup.sh push "$MODE"', self.text)
        self.assertIn('run: .github/scripts/supabase-setup.sh verify "$MODE"', self.text)
        steps = (ROOT / ".github/scripts/supabase-setup.sh").read_text()
        # Dry-run tolerates only an incomplete installation (exit code 2), never refusals or errors.
        self.assertIn('if [[ "$code" -ne 0 && "$code" -ne 2 ]]; then', steps)
        self.assertIn('read_report "$report" || exit 1', steps)
        self.assertIn("set -euo pipefail", steps)
        self.assertNotIn("set -x", steps)

    def test_expected_manifest_covers_every_migration_object(self):
        import json

        manifest = json.loads((ROOT / "supabase/expected-schema.json").read_text())
        sql = "\n".join(p.read_text() for p in sorted((ROOT / "supabase/migrations").glob("*.sql")))
        # A later migration may drop an object again (20261204000400_remove_search.sql), or drop and create
        # it again (20261207000100_multilingual_source_files.sql): the last statement on it counts.
        events = sorted(
            [(m.start(), m[1], "drop") for m in re.finditer(
                r"drop (?:table|view) (?:if exists )?((?:monitor|public)\.\w+)", sql)]
            + [(m.start(), m[1] or m[2], "create") for m in re.finditer(
                r"create (?:or replace )?view (public\.monitor_\w+)|create table (monitor\.\w+|public\.monitor_\w+)", sql)]
        )
        last = {name: kind for _, name, kind in events}
        dropped = {name for name, kind in last.items() if kind == "drop"}
        for name in set(re.findall(r"create (?:or replace )?view (public\.monitor_\w+)", sql)) - dropped:
            self.assertIn(name, [v[0] for v in manifest["views"]])
        for name in set(re.findall(r"create table (monitor\.\w+|public\.monitor_\w+)", sql)) - dropped:
            self.assertIn(name, [t[0] for t in manifest["tables"]])
        for name in dropped:
            self.assertNotIn(name, [t[0] for t in manifest["tables"]] + [v[0] for v in manifest["views"]])
        self.assertTrue(all(name.startswith(("monitor.", "public.monitor_")) for name, _ in manifest["tables"]))
        self.assertFalse([g for k in ("table_grants", "column_grants", "function_grants", "schema_grants")
                          for g in manifest[k] if g[1] == "anon"])


if __name__ == "__main__":
    unittest.main()
