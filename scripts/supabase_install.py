"""Install the repository's migrations in the permanent Supabase project, safely and verifiably.

The connection string is read only from SUPABASE_ADMIN_DB_URL and never printed. All output,
including the Supabase CLI's, passes through a redaction filter. The only CLI commands used are
``migration list`` and ``db push`` (with ``--dry-run`` unless installation is explicitly approved).
There is no reset, repair, include-all, seed or role import.

Commands:
  preflight  validate the URL and project, inspect the migration history, refuse unsafe states
  push       preflight, then ``supabase db push`` as dry-run or approved installation
  verify     compare migration history and schema objects with supabase/expected-schema.json
  manifest   print the schema manifest of a database (used to maintain the expected file)

Exit codes: 0 passed, 2 verification incomplete or failed, 3 refused by a safety rule,
4 database error, 5 unexpected error. Every exit writes the JSON report given with --report.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "supabase" / "migrations"
EXPECTED = ROOT / "supabase" / "expected-schema.json"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
TLS = {"require", "verify-ca", "verify-full"}
POOLER = re.compile(r"[a-z0-9-]+\.pooler\.supabase\.com")
REF = re.compile(r"[a-z]{20}")
GRANTEES = ("anon", "authenticated", "monitor_collector", "PUBLIC")
URL_PATTERN = re.compile(r"postgres(?:ql)?://\S+", re.IGNORECASE)


class Refused(RuntimeError):
    """A safety rule stopped the command. The message never contains secrets."""


def parts_of(url):
    """The parsed connection string, or {} if it cannot be parsed. psycopg's parse errors can quote
    fragments of the string, so they are never shown; describe_target refuses the string instead."""
    try:
        return conninfo_to_dict(url) if url else {}
    except psycopg.ProgrammingError:
        return {}


class Redactor:
    def __init__(self, url):
        parts = parts_of(url)
        self.secrets = sorted({s for s in (url, parts.get("password")) if s and len(s) >= 4}, key=len, reverse=True)

    def __call__(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "***")
        return URL_PATTERN.sub("postgresql://***", text)


def mask_for_actions(url):
    """Ask GitHub Actions to mask derived values too. The full secret is masked automatically."""
    if os.environ.get("GITHUB_ACTIONS") == "true" and url:
        password = parts_of(url).get("password")
        if password:
            print(f"::add-mask::{password}", flush=True)


def describe_target(url, project_ref, local_test=False):
    """Validate the connection string without revealing it. Returns non-secret facts."""
    if not url:
        raise Refused("SUPABASE_ADMIN_DB_URL is not set")
    try:
        p = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        raise Refused(
            "SUPABASE_ADMIN_DB_URL is not a valid PostgreSQL connection string. Check that it ends with "
            "?sslmode=require and that special characters in the password are percent-encoded"
        ) from None
    host, user = p.get("host") or "", p.get("user") or ""
    port, dbname, sslmode = str(p.get("port") or "5432"), p.get("dbname") or "", p.get("sslmode") or ""
    if "," in host or "," in port:
        raise Refused("Exactly one host is allowed")
    if local_test:
        if host not in LOOPBACK:
            raise Refused("Local test mode is only allowed for a loopback database")
        # Loopback only. The Supabase CLI itself still insists on TLS for db push.
        return {"kind": "local_test", "project_ref": None, "tls": sslmode or "none"}
    if not project_ref or not REF.fullmatch(project_ref):
        raise Refused("The expected project reference is missing or malformed")
    if sslmode not in TLS:
        raise Refused("TLS is required: the connection string must contain sslmode=require")
    if dbname != "postgres":
        raise Refused("The database name must be postgres")
    if POOLER.fullmatch(host):
        if port == "6543":
            raise Refused("Port 6543 is the transaction pooler. Use the session pooler on port 5432")
        if port != "5432":
            raise Refused("The session pooler uses port 5432")
        if user != f"postgres.{project_ref}":
            raise Refused("The pooler user does not belong to the expected project")
        return {"kind": "session_pooler", "project_ref": project_ref, "tls": sslmode, "host": host}
    if host == f"db.{project_ref}.supabase.co":
        if port != "5432" or user != "postgres":
            raise Refused("A direct connection must use user postgres on port 5432")
        return {"kind": "direct", "project_ref": project_ref, "tls": sslmode, "host": host}
    raise Refused("The host is not the expected Supabase project")


def connect(url):
    try:
        conn = psycopg.connect(url, autocommit=True, connect_timeout=20, application_name="eulm-supabase-install")
    except psycopg.Error as error:
        # psycopg messages can contain the host but never the password. Keep only the class.
        raise Refused(f"Could not connect to the database ({type(error).__name__})") from None
    if not conn.pgconn.ssl_in_use and conn.info.host not in LOOPBACK:
        conn.close()
        raise Refused("The connection is not encrypted")
    return conn


def local_versions():
    found = {}
    for path in sorted(MIGRATIONS.glob("*.sql")):
        m = re.fullmatch(r"([0-9]{14})_([a-z0-9_]+)\.sql", path.name)
        if not m:
            raise Refused(f"Unexpected migration file name {path.name}")
        found[m[1]] = m[2]
    return found


def remote_history(conn):
    exists = conn.execute("SELECT to_regclass('supabase_migrations.schema_migrations') IS NOT NULL").fetchone()[0]
    if not exists:
        return None
    return {v: n for v, n in conn.execute("SELECT version,name FROM supabase_migrations.schema_migrations")}


def preflight(conn, target):
    """Inspect without writing. Refuse a divergent, out-of-order or unmanaged remote state."""
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        identity = conn.execute(
            """SELECT current_user,current_database(),current_setting('server_version_num')::int,
                      to_regnamespace('auth') IS NOT NULL,to_regclass('auth.users') IS NOT NULL,
                      to_regnamespace('monitor') IS NOT NULL,
                      (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                       WHERE n.nspname='public' AND c.relname LIKE 'monitor\\_%%')"""
        ).fetchone()
        history = remote_history(conn)
    user, database, version, auth_schema, auth_users, monitor_schema, public_objects = identity
    if target["kind"] != "local_test" and user != "postgres":
        raise Refused("The administrator connection must authenticate as postgres")
    if not (auth_schema and auth_users):
        raise Refused("The database has no Supabase Auth schema")
    if version < 150000:
        raise Refused("PostgreSQL 15 or newer is required")
    local = local_versions()
    applied = history or {}
    unknown = sorted(set(applied) - set(local))
    if unknown:
        raise Refused("The remote history contains migrations that are not in this repository: " + ", ".join(unknown))
    pending = sorted(set(local) - set(applied))
    if applied and pending and min(pending) < max(applied):
        raise Refused("A pending migration is older than the newest applied migration. Install in order manually.")
    if not applied and (monitor_schema or public_objects):
        raise Refused("Monitor objects exist without migration history. Inspect the database before installing.")
    return {
        "target": {k: v for k, v in target.items() if k != "host"},
        "database": database,
        "server_version_num": version,
        "history_table": history is not None,
        "applied": sorted(applied),
        "pending": pending,
    }


def run_cli(cli, url, redact, dry_run):
    args = [cli, "db", "push", "--db-url", url]
    args += ["--dry-run"] if dry_run else ["--yes"]
    # The repository root holds supabase/migrations. No other flags are ever added.
    try:
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=900,
                                env={**os.environ, "SUPABASE_ADMIN_DB_URL": ""})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"The Supabase CLI could not run ({type(error).__name__})") from None
    output = redact((result.stdout or "") + (result.stderr or ""))
    print(output.strip(), flush=True)
    if result.returncode:
        raise Refused(f"supabase db push exited with code {result.returncode}")
    return output


# ---- Schema manifest ---------------------------------------------------------------------------

SCOPE = "(n.nspname='monitor' OR (n.nspname='public' AND c.relname LIKE 'monitor\\_%%'))"


def manifest(conn):
    """Objects and privileges this repository's migrations are responsible for."""
    q = lambda sql: [list(r) for r in conn.execute(sql)]  # noqa: E731
    roles = "ARRAY['anon','authenticated','monitor_collector']"
    acl_grantee = """CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END"""
    data = {
        "tables": q(f"""SELECT n.nspname||'.'||c.relname,c.relrowsecurity FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p') AND {SCOPE} ORDER BY 1"""),
        "views": q(f"""SELECT n.nspname||'.'||c.relname,
              coalesce('security_invoker=true'=ANY(c.reloptions),false) FROM pg_class c
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind='v' AND {SCOPE} ORDER BY 1"""),
        "functions": q("""SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')',
              p.prosecdef FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='monitor' OR (n.nspname='public' AND p.proname LIKE 'monitor\\_%%') ORDER BY 1"""),
        "types": q("""SELECT n.nspname||'.'||t.typname,array_agg(e.enumlabel ORDER BY e.enumsortorder)
            FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace JOIN pg_enum e ON e.enumtypid=t.oid
            WHERE n.nspname='monitor' GROUP BY 1 ORDER BY 1"""),
        "policies": q("""SELECT schemaname||'.'||tablename||':'||policyname,cmd,
              (SELECT array_agg(r ORDER BY r) FROM unnest(roles) r) FROM pg_policies
            WHERE schemaname='monitor' OR (schemaname='public' AND tablename LIKE 'monitor\\_%%') ORDER BY 1"""),
        "triggers": q(f"""SELECT n.nspname||'.'||c.relname||':'||t.tgname FROM pg_trigger t
            JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE NOT t.tgisinternal AND {SCOPE} ORDER BY 1"""),
        "roles": q("""SELECT rolname,rolcanlogin,rolsuper,rolbypassrls FROM pg_roles
            WHERE rolname='monitor_collector'"""),
        "table_grants": q(f"""SELECT n.nspname||'.'||c.relname,{acl_grantee},a.privilege_type
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace, aclexplode(c.relacl) a
            WHERE {SCOPE} AND ({acl_grantee}='PUBLIC' OR {acl_grantee}=ANY({roles})) ORDER BY 1,2,3"""),
        "column_grants": q(f"""SELECT n.nspname||'.'||c.relname||'.'||att.attname,{acl_grantee},a.privilege_type
            FROM pg_attribute att JOIN pg_class c ON c.oid=att.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace,
            aclexplode(att.attacl) a WHERE {SCOPE} AND att.attacl IS NOT NULL
              AND ({acl_grantee}='PUBLIC' OR {acl_grantee}=ANY({roles})) ORDER BY 1,2,3"""),
        "function_grants": q(f"""SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')',
              CASE WHEN p.proacl IS NULL THEN 'default' ELSE {acl_grantee} END,
              CASE WHEN p.proacl IS NULL THEN 'EXECUTE' ELSE a.privilege_type END
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            LEFT JOIN LATERAL aclexplode(p.proacl) a ON true
            WHERE (n.nspname='monitor' OR (n.nspname='public' AND p.proname LIKE 'monitor\\_%%'))
              AND (p.proacl IS NULL OR {acl_grantee}='PUBLIC' OR {acl_grantee}=ANY({roles})) ORDER BY 1,2,3"""),
        "schema_grants": q(f"""SELECT n.nspname,{acl_grantee},a.privilege_type FROM pg_namespace n, aclexplode(n.nspacl) a
            WHERE n.nspname='monitor' AND ({acl_grantee}='PUBLIC' OR {acl_grantee}=ANY({roles})) ORDER BY 1,2,3"""),
    }
    return data


def compare(expected, actual):
    """Exact comparison, with one tolerance: automatic RLS may enable RLS on extra monitor tables.

    Such a table is still accessible to the collector through the collector_all policy that the last
    migration creates on every RLS table. Anything else, also any extra privilege, is a failure.
    """
    problems = []
    extra_rls = set()
    exp_tables, act_tables = dict(map(tuple, expected["tables"])), dict(map(tuple, actual["tables"]))
    for name, rls in exp_tables.items():
        if name not in act_tables:
            problems.append(f"missing table {name}")
        elif rls and not act_tables[name]:
            problems.append(f"RLS is not enabled on {name}")
        elif act_tables[name] and not rls:
            extra_rls.add(name)
    problems += [f"unexpected table {n}" for n in act_tables.keys() - exp_tables.keys()]
    for key in ("views", "functions", "types", "triggers", "roles", "table_grants", "column_grants",
                "function_grants", "schema_grants", "policies"):
        exp = {json.dumps(r) for r in expected[key]}
        act = {json.dumps(r) for r in actual[key]}
        for row in sorted(exp - act):
            problems.append(f"missing {key[:-1]}: {row}")
        for row in sorted(act - exp):
            item = json.loads(row)
            if key == "policies" and item[0].rsplit(":", 1)[0] in extra_rls and item[0].endswith(":collector_all"):
                continue
            problems.append(f"unexpected {key[:-1]}: {row}")
    return problems, sorted(extra_rls)


def verify(conn, require_complete=True):
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        history = remote_history(conn) or {}
        actual = manifest(conn)
        # A database before installation has no monitor schema. Privilege functions raise an error
        # for a missing schema or role, so check existence first and report what is missing.
        schema_present, roles = conn.execute(
            """SELECT to_regnamespace('monitor') IS NOT NULL,
                      array(SELECT rolname::text FROM pg_roles WHERE rolname IN ('anon','authenticated'))"""
        ).fetchone()
        public_usage = "authenticated" in roles and conn.execute(
            "SELECT has_schema_privilege('authenticated','public','USAGE')"
        ).fetchone()[0]
        anon_monitor = schema_present and "anon" in roles and conn.execute(
            "SELECT has_schema_privilege('anon','monitor','USAGE')"
        ).fetchone()[0]
    local = local_versions()
    problems = []
    missing = sorted(set(local) - set(history))
    if missing and require_complete:
        problems.append("migrations not applied: " + ", ".join(missing))
    names = {v: n for v, n in history.items() if v in local and local[v] != n}
    problems += [f"migration {v} is recorded as {n}" for v, n in names.items()]
    if not schema_present:
        problems.append("schema monitor does not exist")
    problems += [f"role {r} does not exist" for r in ("anon", "authenticated") if r not in roles]
    if "authenticated" in roles and not public_usage:
        problems.append("authenticated lacks USAGE on schema public (Data API cannot reach the views)")
    if anon_monitor:
        problems.append("anon has USAGE on schema monitor")
    schema_problems, extra_rls = compare(json.loads(EXPECTED.read_text()), actual)
    problems += schema_problems
    counts = {k: len(v) for k, v in actual.items()}
    return {
        "ok": not problems,
        "installed": bool(history),
        "schema_present": schema_present,
        "applied": sorted(history),
        "missing_migrations": missing,
        "objects": counts,
        "rls_enabled_beyond_expected": extra_rls,
        "problem_count": len(problems),
        "problems": problems,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("preflight", "push", "verify", "manifest"))
    parser.add_argument("--project-ref", default=os.environ.get("EXPECTED_PROJECT_REF"))
    parser.add_argument("--mode", choices=("dry-run", "apply"), default="dry-run")
    parser.add_argument("--confirm", default="", help="Must equal the project reference to apply")
    parser.add_argument("--cli", default="supabase")
    parser.add_argument("--report", type=Path, help="Write a JSON report without secrets")
    parser.add_argument("--local-test", action="store_true", help="Loopback test database with TLS")
    args = parser.parse_args(argv)
    url = os.environ.get("SUPABASE_ADMIN_DB_URL", "")
    redact = Redactor(url)
    mask_for_actions(url)
    report = {"command": args.command, "mode": args.mode}
    code = 0
    try:
        target = describe_target(url, args.project_ref, args.local_test)
        with connect(url) as conn:
            if args.command == "manifest":
                report = manifest(conn)
            elif args.command == "verify":
                report.update(verify(conn))
                code = 0 if report["ok"] else 2
            else:
                report.update(preflight(conn, target))
                if args.command == "push":
                    if args.mode == "apply":
                        expected = "local-test" if args.local_test else args.project_ref
                        if args.confirm != expected:
                            raise Refused("Installation requires the confirmation to equal the project reference")
                    run_cli(args.cli, url, redact, dry_run=args.mode != "apply")
                    if args.mode == "apply":
                        result = verify(conn)
                        report["verification"] = result
                        code = 0 if result["ok"] else 2
    except Refused as error:
        report.update(refused=redact(str(error)))
        code = 3
    except psycopg.Error as error:
        # A real database error is reported and fails the step. Only the first line is kept, redacted.
        first = (str(error).strip().splitlines() or [""])[0]
        report.update(error=redact(f"{type(error).__name__}: {first}"[:500]))
        code = 4
    except Exception as error:  # noqa: BLE001 - report every unexpected failure instead of a traceback
        report.update(error=redact(f"Uventet fejl: {type(error).__name__}: {error}"[:500]))
        code = 5
    if args.command != "manifest" or code:
        report["exit_code"] = code
    text = redact(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(text)
    if args.report:
        args.report.write_text(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
