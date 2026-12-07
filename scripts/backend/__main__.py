"""Server-side commands. Keep the database connection string outside command arguments."""

import argparse
import json
import os
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from scripts.monitor.measurement import collect
from scripts.monitor.store import Store

from . import case_requests, checkpoints, production
from .identifiers import InvalidIdentifier, normalize
from .importer import import_checkpoint, validate_history
from .mail import MailSettings, deliver
from .notifications import collect_items, coverage, render_digest
from .resolver import TechnicalFailure, Unidentified, identify
from .target import PostgresTarget
from .verify import verify_checkpoint


def parser():
    p = argparse.ArgumentParser(description="EU Legislative Monitor – PostgreSQL")
    commands = p.add_subparsers(dest="cmd", required=True)
    commands.add_parser("import-sqlite").add_argument("checkpoint", type=Path)
    commands.add_parser("verify-sqlite").add_argument("checkpoint", type=Path)
    conf = commands.add_parser("configure")
    conf.add_argument("case")
    conf.add_argument("--celex")
    conf.add_argument("--com")
    conf.add_argument("--keyword", action="append")
    conf.add_argument("--body", action="append")
    status = conf.add_mutually_exclusive_group()
    status.add_argument("--active", dest="active", action="store_true")
    status.add_argument("--inactive", dest="active", action="store_false")
    conf.set_defaults(active=None)
    sync = commands.add_parser("collect")
    sync.add_argument("--state", required=True, type=Path)
    sync.add_argument("--output", required=True, type=Path)
    sync.add_argument("--pdf-limit", type=int, choices=range(49), default=8, metavar="0..48")
    review = commands.add_parser("review")
    review.add_argument("relation")
    review.add_argument("decision", choices=("approved", "rejected", "reset"))
    review.add_argument("--reviewer", required=True)
    review.add_argument("--reason", required=True)

    run = commands.add_parser("production-run", help="Daily collection, publication and notification")
    run.add_argument("--output", required=True, type=Path)
    run.add_argument("--trigger", choices=("schedule", "manual"), default="manual")
    run.add_argument("--force", action="store_true", help="Ignore the 06.00 window and once-per-day rule")
    run.add_argument("--initialize", action="store_true", help="Allow a new, empty lineage on an empty database")
    run.add_argument("--pdf-limit", type=int, choices=range(49), default=8, metavar="0..48")
    run.add_argument("--priority-pdf-limit", type=int, choices=range(17), default=8, metavar="0..16")
    run.add_argument("--requests", type=int, choices=range(1, 21), default=5, metavar="1..20")
    run.add_argument("--mail-mode", choices=("off", "dry-run", "send"))
    run.add_argument("--checkpoint-copy", type=Path, help="Secondary copy of the published SQLite file")
    run.add_argument("--time-budget", type=int, choices=range(5, 56), default=None, metavar="5..55",
                     help="Minutes after which supplementary sources start no new requests")

    cp = commands.add_parser("checkpoint")
    cps = cp.add_subparsers(dest="action", required=True)
    boot = cps.add_parser("bootstrap", help="Fork a trusted SQLite checkpoint into a new production lineage")
    boot.add_argument("sqlite", type=Path)
    boot.add_argument("--label", required=True)
    cps.add_parser("status")
    cps.add_parser("export").add_argument("destination", type=Path)
    cps.add_parser("recover", help="Load an exported checkpoint into a new, empty database").add_argument(
        "sqlite", type=Path
    )

    req = commands.add_parser("requests")
    reqs = req.add_subparsers(dest="action", required=True)
    reqs.add_parser("process").add_argument("--limit", type=int, choices=range(1, 21), default=5)
    reqs.add_parser("list")

    ident = commands.add_parser("identify", help="Live identity check without database writes")
    ident.add_argument("identifier")

    notify = commands.add_parser("notify")
    ns = notify.add_subparsers(dest="action", required=True)
    preview = ns.add_parser("preview", help="Render pending digests to files. No database writes, no mail")
    preview.add_argument("--output", required=True, type=Path)
    ns.add_parser("deliver", help="Send stored messages when production mail is explicitly enabled")
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.cmd == "identify":
        try:
            item = normalize(args.identifier)
            result = {"input": {"scheme": item.scheme, "value": item.value}, **identify(item).as_detail()}
        except (InvalidIdentifier, Unidentified, TechnicalFailure) as error:
            result = {"error": type(error).__name__, "message": str(error)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if "error" in result else 0
    dsn = os.environ.get("MONITOR_DATABASE_URL")
    if not dsn:
        p.error("Set MONITOR_DATABASE_URL in the server environment")
    code = 0
    with psycopg.connect(dsn, autocommit=True) as conn:
        target = PostgresTarget(conn)
        if args.cmd == "import-sqlite":
            result = import_checkpoint(conn, args.checkpoint)
        elif args.cmd == "verify-sqlite":
            result = verify_checkpoint(conn, args.checkpoint)
        elif args.cmd == "configure":
            target.configure(args.case, args.celex, args.com, args.keyword, args.body, args.active)
            result = {"case": args.case}
        elif args.cmd == "collect":
            if conn.execute("SELECT 1 FROM monitor.collector_lineage").fetchone():
                p.error("This database has a production lineage. Use production-run.")
            state = Store(args.state)
            with closing(state.db):
                validate_history(conn, state.db)
                report = collect(state, args.output, args.pdf_limit, target=target)
                result = {
                    k: report[k]
                    for k in ("status", "observed", "complete", "publication")
                    if k in report
                }
        elif args.cmd == "review":
            conn.execute(
                """INSERT INTO monitor.relation_review(relation_id,observed,decision,reviewer,reason)
                           VALUES (%s,clock_timestamp(),%s,%s,%s)""",
                (args.relation, args.decision, args.reviewer, args.reason),
            )
            result = {"decision": args.decision}
        elif args.cmd == "production-run":
            result = production.run(
                conn,
                args.output,
                trigger=args.trigger,
                force=args.force,
                allow_initialize=args.initialize,
                pdf_limit=args.pdf_limit,
                priority_limit=args.priority_pdf_limit,
                request_limit=args.requests,
                mail=MailSettings.from_env(args.mail_mode),
                checkpoint_copy=args.checkpoint_copy,
                time_budget=args.time_budget * 60 if args.time_budget else None,
            )
            code = {"failed": 1, "partial": 0}.get(result["status"], 0)
        elif args.cmd == "checkpoint":
            if args.action == "bootstrap":
                result = checkpoints.bootstrap(conn, args.sqlite, args.label)
            elif args.action == "export":
                result = checkpoints.export(conn, args.destination)
            elif args.action == "recover":
                result = checkpoints.recover(conn, args.sqlite)
            else:
                result = checkpoints.status(conn)
        elif args.cmd == "requests":
            if args.action == "process":
                result = case_requests.process(conn, args.limit)
                result.pop("checks", None)
            else:
                result = [
                    dict(zip(("identifier", "scheme", "status", "case_id", "attempts", "last_error"), r))
                    for r in conn.execute(
                        """SELECT identifier,scheme,status,case_id,attempts,last_error
                           FROM monitor.case_request_job ORDER BY created_at"""
                    )
                ]
        elif args.cmd == "notify":
            settings = MailSettings.from_env("dry-run" if args.action == "preview" else None)
            if args.action == "preview":
                result = preview(conn, settings, args.output)
            else:
                from .production import transport_for

                result = deliver(conn, transport_for(settings), settings)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        if isinstance(result, dict) and result.get("equal") is False:
            code = 2
    return code


def preview(conn, settings, folder):
    """Write what today's digests would contain. Runs in a read-only transaction and stores nothing."""
    folder.mkdir(parents=True, exist_ok=True)
    day = datetime.now(UTC).astimezone(production.COPENHAGEN).date()
    written = []
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        users, _, lookup = collect_items(conn)
        notes = coverage(conn)
        for n, user in enumerate(sorted(users, key=str), 1):
            subject, page, text = render_digest(users[user], lookup, settings, day, notes)
            (folder / f"digest-{n}.html").write_text(page)
            (folder / f"digest-{n}.txt").write_text(text)
            written.append({"file": f"digest-{n}", "subject": subject, "cases": len(users[user])})
    return {"mode": "preview", "day": day.isoformat(), "digests": written}


if __name__ == "__main__":
    sys.exit(main())
