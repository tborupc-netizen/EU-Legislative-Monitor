"""Live rehearsal of the production pipeline on a disposable local Supabase stack.

Real: Supabase Auth and PostgREST, the latest phase 1B checkpoint, official sources, the
monitor_collector role. Not real: mail delivery (dry-run only) and the hosted database.
"""

import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def call(url, payload=None, token=None, key=None, method="POST"):
    headers = {"apikey": key, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(url, data=None if payload is None else json.dumps(payload).encode(), headers=headers, method=method)
    with urlopen(req, timeout=20) as res:
        return json.load(res)


def backend(dsn, *args, output=None):
    env = {**os.environ, "MONITOR_DATABASE_URL": dsn, "MONITOR_MAIL_MODE": "dry-run",
           "MONITOR_ALERT_EMAIL": "drift@example.invalid", "APP_BASE_URL": "http://127.0.0.1:3000"}
    env.pop("MONITOR_PRODUCTION_EMAILS", None)
    env.pop("RESEND_API_KEY", None)
    result = subprocess.run([sys.executable, "-m", "scripts.backend", *args], env=env, capture_output=True, text=True)
    if result.returncode not in (0,):
        print(result.stdout[-4000:], result.stderr[-4000:])
        raise SystemExit(f"Command failed: {args[0]}")
    return json.loads(result.stdout)


def main(args):
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    public = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    admin_key = os.environ["MONITOR_TEST_ADMIN_KEY"]
    admin_dsn = os.environ["MONITOR_DATABASE_URL"]
    if urlparse(api).hostname not in LOOPBACK or conninfo_to_dict(admin_dsn).get("host") not in LOOPBACK:
        raise ValueError("The rehearsal writes test identities and runs only on a local disposable stack")
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        # A login role with only the collector's grants. The password exists only in this process.
        role, password = "ci_collector_" + uuid4().hex[:8], secrets.token_urlsafe(24)
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE monitor_collector").format(
            sql.Identifier(role), sql.Literal(password)))
        params = conninfo_to_dict(admin_dsn)
        params.update(user=role, password=password)
        collector = make_conninfo(**params)
        try:
            boot = backend(admin_dsn, "checkpoint", "bootstrap", str(args.checkpoint), "--label", args.label)
            with open(args.checkpoint, "rb") as f:
                assert boot["baseline_digest"] == hashlib.file_digest(f, "sha256").hexdigest()
            summary["bootstrap"] = {k: boot[k] for k in ("versions", "pages", "checkpoint_bytes", "checkpoint_compressed", "configured")}
            email, pw = f"rehearsal-{uuid4().hex[:10]}@example.org", secrets.token_urlsafe(30)
            user = call(api + "/auth/v1/admin/users", {"email": email, "password": pw, "email_confirm": True},
                        token=admin_key, key=admin_key)["id"]
            try:
                token = call(api + "/auth/v1/token?grant_type=password", {"email": email, "password": pw}, key=public)["access_token"]
                rpc = api + "/rest/v1/rpc/monitor_follow_or_request"
                answers = {i: call(rpc, {"p_identifier": i}, token, public)
                           for i in ("COD/2023/0156", "KOM(2020) 825 endelig", "COM(2099) 1")}
                assert answers == {"COD/2023/0156": "followed", "KOM(2020) 825 endelig": "pending",
                                   "COM(2099) 1": "pending"}, answers
                first = backend(collector, "production-run", "--output", str(out / "run1"), "--trigger", "manual",
                                "--pdf-limit", "2", "--priority-pdf-limit", "2",
                                "--checkpoint-copy", str(out / "checkpoint-copy.sqlite"))
                summary["run1"] = {k: first.get(k) for k in ("status", "complete", "cases", "problems", "gaps", "requests", "notifications", "publication")}
                assert first["status"] in ("succeeded", "partial"), first
                mine = call(api + "/rest/v1/monitor_my_requests?select=identifier,status,case_id", None, token, public, "GET")
                statuses = {r["identifier"]: (r["status"], r["case_id"]) for r in mine}
                summary["requests"] = statuses
                assert statuses["COM 825/2020 FINAL"][0] in ("ready", "partial"), statuses
                assert statuses["COM 825/2020 FINAL"][1] == "2020/0361(COD)"
                assert statuses["COM 1/2099 FINAL"][0] == "unidentified", statuses
                cases = call(api + "/rest/v1/monitor_my_cases?select=case_id", None, token, public, "GET")
                assert {"2023/0156(COD)", "2020/0361(COD)"} <= {c["case_id"] for c in cases}, cases
                baseline = admin.execute(
                    "SELECT count(*) FROM monitor.case_change WHERE case_id='2020/0361(COD)' AND baseline"
                ).fetchone()[0]
                mails = admin.execute(
                    "SELECT count(*) FROM monitor.notification WHERE kind='digest' AND user_id=%s", (user,)
                ).fetchone()[0]
                summary["initial_import"] = {"baseline_changes": baseline, "digests": mails}
                assert mails == 0, "The initial historical import must not create a digest"
                second = backend(collector, "production-run", "--output", str(out / "run2"), "--trigger", "manual",
                                 "--pdf-limit", "1")
                summary["run2"] = {k: second.get(k) for k in ("status", "notifications", "publication")}
                dupes = admin.execute(
                    """SELECT count(*) FROM (SELECT user_id,case_id,change_row FROM monitor.notification_item
                       GROUP BY 1,2,3 HAVING count(*)>1) d"""
                ).fetchone()[0]
                assert dupes == 0
                again = backend(collector, "production-run", "--output", str(out / "run3"), "--trigger", "schedule")
                summary["scheduled_rerun"] = again
                summary["preview"] = backend(admin_dsn, "notify", "preview", "--output", str(out / "preview"))
                export = out / "export.sqlite"
                exported = backend(admin_dsn, "checkpoint", "export", str(export))
                digest = hashlib.sha256(export.read_bytes()).hexdigest()
                assert digest == exported["digest"]
                with sqlite3.connect(export) as db:
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                export.unlink()
                summary["checkpoint"] = backend(admin_dsn, "checkpoint", "status")
                summary["checkpoint"]["lineage"].pop("created_at", None)
                summary["collector_role_is_superuser"] = admin.execute(
                    "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=%s", (role,)).fetchone()[0]
            finally:
                admin.execute("DELETE FROM auth.users WHERE id=%s", (user,))
        finally:
            (out / "checkpoint-copy.sqlite").unlink(missing_ok=True)
            # Supabase's postgres role is not a superuser. The test role owns no objects.
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
    (out / "rehearsal.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
