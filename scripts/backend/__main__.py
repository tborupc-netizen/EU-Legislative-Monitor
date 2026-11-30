"""Server-side commands. Keep the database connection string outside command arguments."""

import argparse
import json
import os
from contextlib import closing
from pathlib import Path

import psycopg

from scripts.monitor.measurement import collect
from scripts.monitor.store import Store

from .importer import import_checkpoint, validate_history
from .target import PostgresTarget
from .verify import verify_checkpoint


def main():
    parser = argparse.ArgumentParser(description="EU Legislative Monitor – PostgreSQL")
    commands = parser.add_subparsers(dest="cmd", required=True)
    load = commands.add_parser("import-sqlite")
    load.add_argument("checkpoint", type=Path)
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
    args = parser.parse_args()
    dsn = os.environ.get("MONITOR_DATABASE_URL")
    if not dsn:
        parser.error("Set MONITOR_DATABASE_URL in the server environment")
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
            state = Store(args.state)
            with closing(state.db):
                validate_history(conn, state.db)
                report = collect(state, args.output, args.pdf_limit, target=target)
                result = {
                    k: report[k]
                    for k in ("status", "observed", "complete", "publication")
                    if k in report
                }
        else:
            conn.execute(
                """INSERT INTO monitor.relation_review(relation_id,observed,decision,reviewer,reason)
                           VALUES (%s,clock_timestamp(),%s,%s,%s)""",
                (args.relation, args.decision, args.reviewer, args.reason),
            )
            result = {"decision": args.decision}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("equal") is False:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
