"""Offline checks of the production baseline workflow and checkpoint provenance. No network."""

import hashlib
import json
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import psycopg  # noqa: F401
except ImportError:  # The phase 1B regression job installs only requirements.txt.
    raise unittest.SkipTest("Requires requirements-postgres.txt") from None

from scripts.backend import baseline as bl
from scripts.supabase_install import Refused

ROOT = Path(__file__).resolve().parents[1]
REF = "vikqbxptsmgxwbpgbrzp"
PW = "c0llector-Secret"
POOLER = f"postgresql://eulm_collector.{REF}:{PW}@aws-1-eu-central-1.pooler.supabase.com:5432/postgres?sslmode=require"
WORKFLOW = ROOT / ".github/workflows/production-baseline.yml"
sys.path.insert(0, str(ROOT / "scripts"))
import checkpoint as cp  # noqa: E402


class Target(unittest.TestCase):
    def test_only_the_collector_over_tls(self):
        self.assertEqual(bl.describe_target(POOLER, REF)["kind"], "session_pooler")
        direct = f"postgresql://eulm_collector:{PW}@db.{REF}.supabase.co:5432/postgres?sslmode=verify-full"
        self.assertEqual(bl.describe_target(direct, REF)["kind"], "direct")
        for url, reason in {
            "": "not set",
            POOLER.replace(f"eulm_collector.{REF}", f"postgres.{REF}"): "eulm_collector",
            POOLER.replace(":5432/", ":6543/"): "5432",
            POOLER.replace("?sslmode=require", ""): "TLS",
            POOLER.replace("aws-1-eu-central-1.pooler.supabase.com", "evil.example.com"): "expected Supabase",
            POOLER.replace(f".{REF}:", ".abcdefghijklmnopqrst:"): "eulm_collector",
        }.items():
            with self.subTest(reason=reason), self.assertRaisesRegex(Refused, reason) as ctx:
                bl.describe_target(url, REF)
            self.assertNotIn(PW, str(ctx.exception))


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()
        self.steps = (ROOT / ".github/scripts/production-baseline.sh").read_text()

    def test_manual_main_production_environment_and_minimal_permissions(self):
        self.assertIn("workflow_dispatch:", self.text)
        self.assertNotRegex(self.text, r"\n  (push|pull_request|schedule):")
        self.assertRegex(self.text, r"default: dry-run")
        self.assertIn("environment: production", self.text)
        self.assertIn("github.ref == 'refs/heads/main'", self.text)
        self.assertRegex(self.text, r"permissions:\n  contents: read\n  actions: read\n\n")
        self.assertIn(f"EXPECTED_PROJECT_REF: {REF}", self.text)

    def test_only_the_collector_secret_and_the_production_concurrency_group(self):
        self.assertEqual(re.findall(r"secrets\.(\w+)", self.text), ["MONITOR_DATABASE_URL"])
        production = (ROOT / ".github/workflows/production.yml").read_text()
        group = re.search(r"concurrency:\n  group: ([\w-]+)\n  cancel-in-progress: false", production)[1]
        self.assertIn(f"concurrency:\n  group: {group}\n  cancel-in-progress: false", self.text)

    def test_no_sqlite_upload_no_mail_and_strict_failures(self):
        upload = self.text[self.text.index("upload-artifact"):]
        self.assertNotIn(".sqlite", upload)
        for forbidden in ("RESEND", "MONITOR_PRODUCTION_EMAILS", "MONITOR_MAIL_MODE", "production-run", "set -x"):
            self.assertNotIn(forbidden, self.text + self.steps)
        self.assertIn('exit "$code"', self.steps)
        self.assertIn("baseline.json mangler", self.steps)
        self.assertIn("run: .github/scripts/production-baseline.sh \"$MODE\"", self.text)
        self.assertIn('--provenance "$RUNNER_TEMP/provenance.json"', self.text)


def fake_checkpoint(path):
    from scripts.monitor.store import Store

    store = Store(path)
    store.db.execute("CREATE TABLE measurements (run INTEGER PRIMARY KEY, observed TEXT, local_day TEXT, complete INTEGER, summary TEXT)")
    store.db.execute("INSERT INTO measurements VALUES (1,'x','2026-11-30',1,?)", (json.dumps({"automation_run": "77"}),))
    store.db.commit()
    store.db.close()


class Provenance(unittest.TestCase):
    def test_restore_returns_artifact_run_attempt_and_sha256(self):
        repo = "owner/repo"
        run = {"id": 77, "workflow_id": 5, "event": "schedule", "head_branch": "main",
               "head_repository": {"full_name": repo}, "head_sha": "abc"}
        responses = {
            f"repos/{repo}/actions/workflows/phase-1b.yml": {"id": 5},
            f"repos/{repo}/actions/runs/77": run,
        }

        def api(path):
            if path in responses:
                return responses[path]
            if "/runs?" in path:
                return {"workflow_runs": [run] if "schedule" in path else []}
            return {"artifacts": [{"id": 9, "name": "phase-1b-state-77-3", "expired": False, "created_at": "t",
                                   "workflow_run": {"id": 77, "head_branch": "main", "repository_id": 1,
                                                    "head_repository_id": 1}}]}

        def download(args, check):
            fake_checkpoint(Path(args[args.index("--dir") + 1]) / "monitor.sqlite")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cp, "api", api), \
                mock.patch.object(cp.subprocess, "run", download):
            found = cp.restore(repo, "main", Path(tmp))
            digest = hashlib.sha256((Path(tmp) / "monitor.sqlite").read_bytes()).hexdigest()
            out = Path(tmp) / "prov.json"
            with mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": repo, "DEFAULT_BRANCH": "main"}):
                (Path(tmp) / "monitor.sqlite").unlink()
                cp.main([tmp, "--provenance", str(out)])
            written = json.loads(out.read_text())
        self.assertEqual((found["artifact"], found["run_id"], found["run_attempt"], found["sha256"]),
                         ("phase-1b-state-77-3", 77, 3, digest))
        self.assertEqual(written["artifact"], "phase-1b-state-77-3")

    def test_phase_1b_invocation_is_unchanged(self):
        with mock.patch.object(cp, "restore", return_value=None) as restore, \
                mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r", "DEFAULT_BRANCH": "main"}):
            cp.main(["state"])
            restore.assert_called_once_with("o/r", "main", Path("state"))
            with self.assertRaises(SystemExit):
                cp.main(["state", "--provenance", "p.json"])
        phase1b = (ROOT / ".github/workflows/phase-1b.yml").read_text()
        self.assertIn("python scripts/checkpoint.py state", phase1b)


if __name__ == "__main__":
    unittest.main()
