"""Establish the production baseline from the latest trusted phase 1B checkpoint.

Uses only MONITOR_DATABASE_URL, the restricted collector login. Dry-run (default) checks TLS, the
collector's privileges, the migrated objects and the database's state, and summarises the
checkpoint. It writes nothing. Apply requires the project reference as confirmation and calls the
existing checkpoints.bootstrap(). Historic changes become baseline; no mail is generated.

Exit codes: 0 passed, 2 the database cannot take a baseline (e.g. a lineage exists),
3 refused by a safety rule, 4 database error, 5 unexpected error. A JSON report is always written.
"""

import argparse
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg.conninfo import conninfo_to_dict

from scripts.supabase_install import LOOPBACK, POOLER, REF, TLS, Redactor, Refused, mask_for_actions

from . import checkpoints
from .importer import snapshot
from .production import RUN_LOCK
from .verify import verify_checkpoint

COLLECTOR = "eulm_collector"
# Objects from the migrations that the collector reads or writes during a bootstrap.
REQUIRED = {
    "monitor.collector_lineage": ("SELECT", "INSERT"),
    "monitor.collector_checkpoint": ("SELECT", "INSERT", "UPDATE"),
    "monitor.import_receipt": ("SELECT", "INSERT"),
    "monitor.collection_config": ("SELECT", "INSERT"),
    "monitor.collection_run": ("SELECT", "INSERT", "UPDATE"),
    "monitor.version": ("SELECT", "INSERT", "UPDATE"),
    "monitor.text_page": ("SELECT", "INSERT", "DELETE"),
    "monitor.release_file": ("SELECT", "INSERT", "UPDATE"),
    "monitor.change_event": ("SELECT", "INSERT"),
    "monitor.case_activation": ("SELECT", "INSERT"),
    "monitor.notification": ("SELECT",),
}


class NotReady(RuntimeError):
    """The database state does not allow a baseline. Reported with exit code 2."""


def describe_target(url, project_ref, local_test=False):
    """The collector connection: TLS, the expected project and never the administrator."""
    if not url:
        raise Refused("MONITOR_DATABASE_URL is not set")
    try:
        p = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        raise Refused("MONITOR_DATABASE_URL is not a valid PostgreSQL connection string") from None
    host, user = p.get("host") or "", p.get("user") or ""
    port, dbname, sslmode = str(p.get("port") or "5432"), p.get("dbname") or "", p.get("sslmode") or ""
    if "," in host or "," in port:
        raise Refused("Exactly one host is allowed")
    if local_test:
        if host not in LOOPBACK:
            raise Refused("Local test mode is only allowed for a loopback database")
        return {"kind": "local_test", "tls": sslmode or "none"}
    if not project_ref or not REF.fullmatch(project_ref):
        raise Refused("The expected project reference is missing or malformed")
    if sslmode not in TLS:
        raise Refused("TLS is required: the connection string must contain sslmode=require")
    if dbname != "postgres":
        raise Refused("The database name must be postgres")
    if POOLER.fullmatch(host):
        if port != "5432":
            raise Refused("Use the session pooler on port 5432")
        if user != f"{COLLECTOR}.{project_ref}":
            raise Refused(f"The pooler user must be {COLLECTOR}.<project reference>")
        return {"kind": "session_pooler", "project_ref": project_ref, "tls": sslmode}
    if host == f"db.{project_ref}.supabase.co":
        if port != "5432" or user != COLLECTOR:
            raise Refused(f"A direct connection must use user {COLLECTOR} on port 5432")
        return {"kind": "direct", "project_ref": project_ref, "tls": sslmode}
    raise Refused("The host is not the expected Supabase project")


def connect(url):
    try:
        conn = psycopg.connect(url, autocommit=True, connect_timeout=20, application_name="eulm-baseline")
    except psycopg.Error as error:
        raise Refused(f"Could not connect to the database ({type(error).__name__})") from None
    if not conn.pgconn.ssl_in_use and conn.info.host not in LOOPBACK:
        conn.close()
        raise Refused("The connection is not encrypted")
    return conn


def inspect(conn, local_test=False):
    """Read-only: identity, privileges, migrated objects and current contents."""
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        user, superuser, bypass, group = conn.execute(
            """SELECT current_user,r.rolsuper,r.rolbypassrls,to_regrole('monitor_collector') IS NOT NULL
               FROM pg_roles r WHERE r.rolname=current_user"""
        ).fetchone()
        member = group and conn.execute(
            "SELECT pg_has_role(current_user,'monitor_collector','MEMBER')"
        ).fetchone()[0]
        if superuser or bypass:
            raise Refused("The connection must use the restricted collector role, not an administrator")
        if not member:
            raise Refused("The login role is not a member of monitor_collector")
        if not local_test and user != COLLECTOR:
            raise Refused(f"The login role must be {COLLECTOR}")
        missing, denied = [], []
        for table, privileges in REQUIRED.items():
            if not conn.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]:
                missing.append(table)
                continue
            denied += [f"{table} {p}" for p in privileges
                       if not conn.execute("SELECT has_table_privilege(%s,%s)", (table, p)).fetchone()[0]]
        if missing:
            raise Refused("Migrated objects are missing: " + ", ".join(missing))
        if denied:
            raise Refused("The collector lacks privileges: " + ", ".join(denied))
        state = dict(zip(
            ("lineage", "runs", "cases", "configured", "versions", "pages", "checkpoints", "notifications", "watches"),
            conn.execute(
                """SELECT (SELECT count(*) FROM monitor.collector_lineage),(SELECT count(*) FROM monitor.collection_run),
                   (SELECT count(*) FROM monitor.legislative_case),(SELECT count(*) FROM monitor.collection_config),
                   (SELECT count(*) FROM monitor.version),(SELECT count(*) FROM monitor.text_page),
                   (SELECT count(*) FROM monitor.collector_checkpoint),(SELECT count(*) FROM monitor.notification),
                   (SELECT count(*) FROM public.monitor_watches)"""
            ).fetchone(),
        ))
    return {"role": {"is_collector": True, "superuser": False, "bypassrls": False},
            "tls": bool(conn.pgconn.ssl_in_use), "state": state}


def summarize(path: Path):
    """Counts of the checkpoint as the importer reads it. The source file is opened read-only."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Refused("SQLite integrity check failed")
        if checkpoints.checkpoint_lineage(db):
            raise Refused("The checkpoint already belongs to a production lineage")
        runs = db.execute("SELECT count(*),max(id),max(observed) FROM runs").fetchone()
        pages = db.execute("SELECT count(*) FROM pages").fetchone()[0]
    with snapshot(path) as (store, _):
        view = store.view()
    versions = view["version"]
    return {
        "cases": len(view["case"]),
        "documents": len({v["base"] for v in versions.values()}),
        "versions": len(versions),
        "text_pages": pages,
        "runs": runs[0],
        "last_run": runs[1],
        "last_observed": runs[2],
        "bytes": Path(path).stat().st_size,
    }


def label(provenance):
    text = (f"Fase 1B {provenance['artifact']} run {provenance['run_id']} attempt {provenance['run_attempt']} "
            f"sha256 {provenance['sha256']}")
    return text[:200]


def check_provenance(provenance, path):
    import hashlib

    for key in ("artifact", "run_id", "run_attempt", "sha256"):
        if not provenance.get(key):
            raise Refused(f"Checkpoint provenance lacks {key}")
    if not re.fullmatch(r"phase-1b-state-[0-9]+-[0-9]+", str(provenance["artifact"])):
        raise Refused("The artifact is not a phase 1B checkpoint")
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != provenance["sha256"]:
            raise Refused("The checkpoint file does not match the recorded SHA-256")


def after_import(conn, path, provenance, summary, result):
    """Verification with the collector's own privileges. Problems are listed, not raised."""
    problems = []
    info = checkpoints.lineage(conn)
    if not info or info["baseline_digest"] != provenance["sha256"]:
        problems.append("lineage does not record the artifact's SHA-256")
    if info and info["baseline_last_run"] != summary["last_run"]:
        problems.append("lineage does not record the checkpoint's last run")
    latest = checkpoints.latest(conn)
    if not latest or latest[2] != result["digest"]:
        problems.append("the stored checkpoint is not the imported one")
    counts = conn.execute(
        """SELECT (SELECT count(*) FROM monitor.version),(SELECT count(*) FROM monitor.notification),
                  (SELECT count(*) FROM monitor.case_activation),(SELECT count(*) FROM monitor.legislative_case),
                  (SELECT count(*) FROM monitor.collection_config WHERE active)"""
    ).fetchone()
    if counts[0] != summary["versions"]:
        problems.append(f"{counts[0]} versions in PostgreSQL, {summary['versions']} in the checkpoint")
    if counts[1]:
        problems.append("notifications were created during the baseline import")
    if counts[2] < counts[3]:
        problems.append("not every case has a baseline activation")
    audit = {}
    with TemporaryDirectory() as td:
        restored = Path(td) / "restored.sqlite"
        checkpoints.restore(conn, restored)
        audit = verify_checkpoint(conn, restored)
    unequal = sorted(k for k, v in audit["checks"].items() if not v["equal"])
    problems += [f"data differs from the checkpoint: {k}" for k in unequal]
    return {
        "ok": not problems,
        "lineage": info and info["lineage"],
        "checkpoint_digest": result["digest"],
        "restorable": bool(latest),
        "integrity_checks": len(audit["checks"]),
        "integrity_equal": len(audit["checks"]) - len(unequal),
        "notifications": counts[1],
        "baseline_cases": counts[2],
        "configured_cases": counts[4],
        "problems": problems,
    }


def run(args, url):
    target = describe_target(url, args.project_ref, args.local_test)
    provenance = json.loads(args.provenance.read_text())
    check_provenance(provenance, args.checkpoint)
    summary = summarize(args.checkpoint)
    report = {"target": target, "provenance": provenance, "checkpoint": summary}
    with connect(url) as conn:
        report["database"] = inspect(conn, args.local_test)
        state = report["database"]["state"]
        if state["lineage"]:
            raise NotReady("A production lineage already exists. The baseline is established.")
        if state["runs"] or state["versions"]:
            raise NotReady("The database already contains collected data without a lineage")
        if args.mode == "dry-run":
            report["ready_for_apply"] = True
            return report, 0
        expected = "local-test" if args.local_test else args.project_ref
        if args.confirm != expected:
            raise Refused("Import requires the confirmation to equal the project reference")
        # The production collection holds this session lock while it runs. Never overlap with it.
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (RUN_LOCK,)).fetchone()[0]:
            raise NotReady("A production run holds the collection lock")
        try:
            result = checkpoints.bootstrap(conn, args.checkpoint, label(provenance))
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (RUN_LOCK,))
        report["import"] = {k: result.get(k) for k in (
            "lineage", "baseline_digest", "digest", "versions", "pages", "skipped_unpublished_pages",
            "checkpoint_bytes", "checkpoint_compressed", "configured")}
        report["verification"] = after_import(conn, args.checkpoint, provenance, summary, result)
        return report, 0 if report["verification"]["ok"] else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--mode", choices=("dry-run", "apply"), default="dry-run")
    parser.add_argument("--confirm", default="")
    parser.add_argument("--project-ref", default=os.environ.get("EXPECTED_PROJECT_REF"))
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--local-test", action="store_true", help="Loopback test database")
    args = parser.parse_args(argv)
    url = os.environ.get("MONITOR_DATABASE_URL", "")
    redact = Redactor(url)
    mask_for_actions(url)
    report = {"mode": args.mode}
    try:
        body, code = run(args, url)
        report.update(body)
    except NotReady as error:
        report["not_ready"] = redact(str(error))
        code = 2
    except Refused as error:
        report["refused"] = redact(str(error))
        code = 3
    except checkpoints.CheckpointError as error:
        report["refused"] = redact(f"Checkpoint: {error}")
        code = 3
    except psycopg.Error as error:
        first = (str(error).strip().splitlines() or [""])[0]
        report["error"] = redact(f"{type(error).__name__}: {first}"[:500])
        code = 4
    except Exception as error:  # noqa: BLE001 - every failure becomes a report and a failed step
        report["error"] = redact(f"Uventet fejl: {type(error).__name__}: {error}"[:500])
        code = 5
    report["exit_code"] = code
    text = redact(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(text)
    if args.report:
        args.report.write_text(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
