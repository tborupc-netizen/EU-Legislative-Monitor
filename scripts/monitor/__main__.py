import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import pdf, report
from .http import Client
from .model import Batch, procedure, reference
from .sources import attempt, cellar, eurlex, meetings, register, rss, tracker
from .sources.council_html import CouncilHTML
from .store import Store, dump
from .studies import PRIMARY, STUDIES


def output(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def collect(store, args, case):
    celex, terms, bodies = STUDIES.get(case, (None, [], []))
    celex, terms, bodies = args.celex or celex, args.term or terms, args.body or bodies
    if celex and not re.fullmatch(r"[0-9A-Z()]+", celex):
        raise ValueError("Invalid CELEX identifier")
    today = datetime.now(ZoneInfo("Europe/Copenhagen")).date()
    batch = Batch()
    client = Client(batch)
    council = CouncilHTML(client, args.captures)
    existing = store.view()
    aliases = {}
    for key, meeting in existing["meeting"].items():
        for name in ("url", "guid"):
            if meeting.get(name):
                aliases[meeting[name]] = key
    attempt(
        batch,
        "tracker",
        "https://law-tracker.europa.eu/notice/timeline",
        tracker.timeline,
        batch,
        client,
        case,
    )
    cellar.collect(batch, client, case)
    if args.xml:
        attempt(
            batch,
            "tracker_xml",
            "https://law-tracker.europa.eu/notice/export",
            tracker.xml_identifiers,
            batch,
            client,
            case,
        )
    verified = {d["celex"] for k, _, e, d in batch.facts if k == "case" and d.get("celex")}
    if celex and verified and celex not in verified:
        batch.check(
            "identity",
            cellar.ENDPOINT,
            "failed",
            error=f"Requested {celex}; CELLAR returned {sorted(verified)}",
        )
    elif celex:
        attempt(
            batch,
            "eurlex",
            f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}",
            eurlex.check,
            batch,
            client,
            case,
            celex,
        )

    def known():
        prior = [
            r
            for r in report.relations(existing, "case_document", case)
            if r["confidence"] == "confirmed"
        ]
        current = [
            d
            for k, _, _, d in batch.facts
            if k == "relation"
            and d["left"] == case
            and d["relation"] == "case_document"
            and d["confidence"] == "confirmed"
        ]
        return {r["right"] for r in prior + current}

    if args.council_html or args.captures:
        queries = [
            ("InterinstitutionalFiles", case),
            *(("WordsInSubject", t) for t in terms),
            *(("DocumentNumber", number) for number in args.number),
        ]
        for field, value in queries:
            attempt(
                batch,
                "register",
                register.SEARCH,
                register.search,
                batch,
                council,
                case,
                field,
                value,
                known(),
                terms,
                args.max_pages,
            )
    if not args.skip_feeds:
        for name, path in rss.FEEDS.items():
            attempt(
                batch,
                "rss",
                rss.ROOT + path,
                rss.feed,
                batch,
                client,
                name,
                case,
                terms,
                bodies,
                known(),
                aliases,
                today,
            )
    if args.council_html or args.captures:
        attempt(
            batch,
            "calendar",
            meetings.CALENDAR,
            meetings.calendar,
            batch,
            council,
            case,
            bodies,
            aliases,
        )
    for url in dict.fromkeys([*council.meetings.get(case, []), *args.meeting]):
        attempt(
            batch,
            "meeting",
            url,
            meetings.page,
            batch,
            council,
            case,
            url,
            terms,
            bodies,
            known(),
            aliases,
        )
    meetings.from_events(batch, case)
    meetings.connect_events(batch, case)
    run, changes = store.apply(batch)
    pdf.index(store, client, [reference(s).key for s in args.pdf], args.refresh_pdf)
    with store.db:
        store.db.execute("UPDATE runs SET checks=? WHERE id=?", (dump(batch.checks), run))
    problems = [
        c
        for c in batch.checks
        if c["status"]
        in ("failed", "blocked", "partial", "extract_error", "download_error", "no_text", "partial_text")
    ]
    output(
        {
            "run": run,
            "events": len(changes),
            "coverage": report.coverage(store.view(), case, today),
            "problems": [
                {"source": c["source"], "reason": c.get("error", c.get("query", c["status"]))}
                for c in problems
            ],
        }
    )
    return 2 if problems else 0


def main():
    parser = argparse.ArgumentParser(description="EU Legislative Monitor — lokal fase 1")
    parser.add_argument("--db", default="monitor.sqlite")
    cmd = parser.add_subparsers(dest="cmd", required=True)
    c = cmd.add_parser("collect")
    c.add_argument("--celex")
    c.add_argument("--xml", action="store_true", help="Inspect the larger Law Tracker XML notice")
    c.add_argument("--refresh-pdf", action="store_true")
    c.add_argument("--skip-feeds", action="store_true")
    c.add_argument(
        "--council-html",
        action="store_true",
        help="Read targeted register/calendar pages when robots.txt permits",
    )
    c.add_argument("--captures", help="JSON manifest for dated, saved public HTML lookups")
    c.add_argument("--max-pages", type=int, choices=range(1, 11), default=5, metavar="1..10")
    for name in ("term", "body", "number", "meeting", "pdf"):
        c.add_argument("--" + name, action="append", default=[])
    s = cmd.add_parser("search")
    s.add_argument("query")
    sample = cmd.add_parser("sample")
    sample.add_argument("--document", action="append", default=[])
    summary = cmd.add_parser("coverage")
    for sub in (c, s, sample, summary):
        sub.add_argument("--case", default=PRIMARY, type=procedure)
    cmd.add_parser("pdf-demo").add_argument("example", type=Path)
    m = cmd.add_parser("measure")
    m.add_argument("--output", type=Path, required=True)
    m.add_argument("--pdf-limit", type=int, choices=range(49), default=8, metavar="0..48")
    m.add_argument(
        "--history", action="store_true", help="Include the complete Customs Law Tracker XML export"
    )
    review = cmd.add_parser("review")
    review.add_argument("relation_key")
    review.add_argument("decision", choices=("approved", "rejected", "reset"))
    review.add_argument("--reviewer", required=True)
    review.add_argument("--reason", required=True)
    cmd.add_parser("changes")
    cmd.add_parser("checks")
    args = parser.parse_args()
    store = Store(args.db)
    try:
        if args.cmd == "measure":
            from .measurement import collect as measure

            data = measure(store, args.output, args.pdf_limit, args.history)
            output(
                {
                    k: data[k]
                    for k in ("run", "observed", "complete", "gaps", "resources", "complete_weekdays")
                }
            )
            return 0
        if args.cmd == "review":
            from .model import utcnow

            store.review(args.relation_key, args.decision, args.reviewer, args.reason, utcnow())
            return 0
        if args.cmd == "collect":
            return collect(store, args, args.case)
        if args.cmd == "pdf-demo":
            checks = pdf.demo(store, json.loads(args.example.read_text()))
            output([c for c in checks if c["status"] not in ("received", "skipped")])
            return (
                2
                if any(
                    c["status"]
                    in (
                        "failed",
                        "download_error",
                        "extract_error",
                        "no_text",
                        "partial_text",
                        "unavailable",
                    )
                    for c in checks
                )
                else 0
            )
        if args.cmd == "coverage":
            output(report.coverage(store.view(), args.case))
        elif args.cmd == "sample":
            output(report.sample(store, args.case, [reference(d).key for d in args.document]))
        elif args.cmd == "search":
            output(report.search(store, args.case, args.query))
        elif args.cmd == "changes":
            output([dict(row) for row in store.db.execute("SELECT * FROM changes ORDER BY run,rowid")])
        else:
            row = store.db.execute("SELECT checks FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            output(json.loads(row[0]) if row else [])
    except (sqlite3.Error, ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        store.db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
