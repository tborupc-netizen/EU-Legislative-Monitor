"""Publish a consistent SQLite checkpoint in a single PostgreSQL transaction."""

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from psycopg import sql
from psycopg.types.json import Jsonb

from scripts.monitor.access import files, instant
from scripts.monitor.pdf import HEADER_CHARS
from scripts.monitor.sources.meetings import body_name
from scripts.monitor.store import Store

RELATIONS = {
    "case_document": ("case_id", "version_id"),
    "case_meeting": ("case_id", "meeting_id"),
    "meeting_document": ("meeting_id", "version_id"),
    "event_document": ("event_id", "version_id"),
    "published_extract_of": ("version_id", "related_version"),
    "proposes_to_amend": ("version_id", "target_uri"),
}
ENDPOINTS = ("case_id", "meeting_id", "event_id", "version_id", "related_version", "target_uri")


def identifiers(names):
    return sql.SQL(",").join(map(sql.Identifier, names))


def merge(conn, table, columns, primary, rows, *, immutable=False):
    """Bulk load typed staging rows. Unchanged rows keep their indexes and row versions."""
    cols = columns.split()
    keys = primary.split()
    target = sql.Identifier("monitor", table)
    stage = sql.Identifier("stage_" + table)
    fields = identifiers(cols)
    conn.execute(
        sql.SQL("CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA").format(
            stage, fields, target
        )
    )
    with conn.cursor() as cur, cur.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(stage, fields)) as cp:
        for row in rows:
            cp.write_row(row)
    mutable = [c for c in cols if c not in keys]
    action = sql.SQL("DO NOTHING")
    if mutable and not immutable:
        names = identifiers(mutable)
        incoming = sql.SQL(",").join(sql.Identifier("excluded", c) for c in mutable)
        existing = sql.SQL(",").join(sql.Identifier("dest", c) for c in mutable)
        action = sql.SQL("DO UPDATE SET ({})=ROW({}) WHERE ROW({}) IS DISTINCT FROM ROW({})").format(
            names, incoming, existing, incoming
        )
    conn.execute(
        sql.SQL("INSERT INTO {} AS dest ({}) SELECT {} FROM {} ON CONFLICT ({}) {}").format(
            target, fields, fields, stage, identifiers(keys), action
        )
    )
    if table not in ("release_file", "text_page"):
        conn.execute(sql.SQL("DROP TABLE {}").format(stage))


def details(record):
    return Jsonb(
        {
            k: v
            for k, v in record.items()
            if k not in ("evidence", "access_evidence", "access_observations")
        }
    )


def import_entities(conn, view):
    versions = view["version"]
    case_ids = set(view["case"])
    case_ids.update(
        r["left"]
        for r in view["relation"].values()
        if r["relation"] in ("case_document", "case_meeting")
    )
    case_ids.update(r["case"] for kind in ("event", "milestone") for r in view[kind].values())
    case_rows, ids = [], set()
    for key in case_ids:
        rec = view["case"].get(key, {})
        case_rows.append((key, rec.get("title"), rec.get("short_title"), details(rec)))
        ids.add((key, "procedure", key))
        for scheme, field in (("CELEX", "celex"), ("COM", "commission_reference")):
            if rec.get(field):
                ids.add((key, scheme, rec[field]))
        ids.update((key, "URI", alias) for alias in rec.get("aliases", []))
    merge(conn, "legislative_case", "case_id title short_title details", "case_id", case_rows)
    merge(conn, "case_identifier", "case_id scheme identifier", "case_id scheme identifier", ids)
    merge(
        conn,
        "document",
        "base_id institution series number year",
        "base_id",
        {(r["base"], r["institution"], r["series"], r["number"], r["year"]) for r in versions.values()},
    )
    docs, editions = [], []
    # Phase 6E column; a database before that migration is imported without it.
    with_markings = conn.execute(
        """SELECT EXISTS(SELECT FROM information_schema.columns
           WHERE table_schema='monitor' AND table_name='version' AND column_name='markings')"""
    ).fetchone()[0]
    for key, rec in view["language"].items():
        editions.append(
            (
                key,
                rec["document"],
                rec["language"],
                rec.get("title"),
                rec["access"],
                rec.get("access_evidence", {}).get("observed"),
                bool(rec.get("access_evidence", {}).get("strong")),
            )
        )
    for key, rec in versions.items():
        title = rec.get("title") or rec.get("source_label")
        ev = rec["evidence"]
        url = next(
            (e["url"] for e in ev if e["source"] == "cellar" and "/resource/" in e["url"]),
            next((e["url"] for e in reversed(ev) if e["source"] == "register"), ev[-1]["url"]),
        )
        label = re.search(r"\(([^()]{3,80})\)\s*$", rec.get("source_label") or "")
        row = (
            key,
            rec["base"],
            rec["version"],
            title,
            rec.get("category"),
            rec.get("date") or None,
            url,
            rec["access"],
            rec.get("access_evidence", {}).get("observed"),
            bool(rec.get("access_evidence", {}).get("strong")),
            label[1] if label else None,
        )
        markings = sorted({m for m in rec.get("markings") or [] if isinstance(m, str) and m})
        docs.append(row + (markings,) if with_markings else row)
    # The search terms (monitor.version.metadata, monitor.search_metadata) are no longer written: the
    # global full-text search was removed (migration 20261204000400_remove_search.sql).
    merge(
        conn,
        "version",
        "version_id base_id version_label title category document_date source_url access access_observed "
        "strong_evidence subject_label" + (" markings" if with_markings else ""),
        "version_id",
        docs,
    )
    merge(
        conn,
        "edition",
        "edition_id version_id language title access access_observed strong_evidence",
        "edition_id",
        editions,
    )
    merge(
        conn,
        "procedure_event",
        "event_id case_id event_type event_date title details",
        "event_id",
        (
            (k, r["case"], r.get("event_type"), r.get("date") or None, r.get("title"), details(r))
            for k, r in view["event"].items()
        ),
    )
    bodies = {}
    for k, r in view["meeting"].items():
        bodies[k] = r.get("body") or body_name(r.get("title", "")) or r.get("title") or r.get("at_working_party")
    merge(conn, "council_body", "name", "name", {(n,) for n in bodies.values() if n})
    merge(
        conn,
        "meeting",
        "meeting_id body meeting_date title status source_url meeting_number guid event_id details",
        "meeting_id",
        (
            (
                k,
                bodies[k],
                r.get("date") or None,
                r.get("title") or r.get("at_working_party"),
                r.get("status"),
                r.get("url"),
                r.get("number"),
                r.get("guid"),
                r.get("event"),
                details(r),
            )
            for k, r in view["meeting"].items()
        ),
    )
    merge(
        conn,
        "milestone",
        "milestone_id case_id milestone_date title source_url details",
        "milestone_id",
        (
            (k, r["case"], r.get("date") or None, r.get("title"), r.get("url"), details(r))
            for k, r in view["milestone"].items()
        ),
    )

    def edges():
        for k, r in view["relation"].items():
            left, right = RELATIONS[r["relation"]]
            ends = {left: r["left"], right: r["right"]}
            yield (
                k,
                r["relation"],
                *(ends.get(c) for c in ENDPOINTS),
                r.get("automatic_confidence", r["confidence"]),
            )

    merge(
        conn,
        "relation",
        "relation_id kind " + " ".join(ENDPOINTS) + " automatic_confidence",
        "relation_id",
        edges(),
    )
    return case_ids


DAY_US = 86_400_000_000
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# The same fingerprint of an access observation in PostgreSQL as access_fingerprint gives in Python.
REMOTE_ACCESS = f"""
SELECT us / {DAY_US} AS day, count(*), sum(('x' || left(md5(concat_ws(E'\\x1f', coalesce(version_id, ''),
       coalesce(edition_id, ''), source, url, locator, us::text, access::text, file_url)), 15))::bit(60)::bigint)
FROM (SELECT *, (extract(epoch FROM observed) * 1000000)::bigint AS us FROM monitor.access_observation) a
GROUP BY 1"""


def micros(value):
    return (datetime.fromisoformat(instant(value)) - EPOCH) // timedelta(microseconds=1)


def access_fingerprint(version, edition, source, url, locator, us, access, file_url):
    text = "\x1f".join((version or "", edition or "", source, url, locator, str(us), access, file_url))
    return int(hashlib.md5(text.encode()).hexdigest()[:15], 16)


def unpublished_access(conn, db):
    """The access log rows of the days whose rows PostgreSQL does not have yet (read before the COPY).

    The access log only grows: a row is never changed, and only a case closure removes rows (from both
    sides). Sending the whole log made every publication carry every earlier day again. PostgreSQL
    returns one count and checksum per day (of the observation time); the rows of a day are sent only
    when the day differs, and the database keeps ignoring rows it already has.
    """
    remote = {day: (count, int(total)) for day, count, total in conn.execute(REMOTE_ACCESS)}
    days = defaultdict(list)
    for r in db.execute("SELECT * FROM access_log"):
        us = micros(r["observed"])
        row = (
            r["key"] if r["kind"] == "version" else None,
            r["key"] if r["kind"] == "language" else None,
            r["source"],
            r["url"],
            r["locator"],
            r["basis"],
            r["observed"],
            r["access"],
            r["file_url"],
            r["release"],
            bool(r["strong"]),
        )
        days[us // DAY_US].append((row, access_fingerprint(*row[:5], us, row[7], row[8])))
    return [
        row
        for day, rows in sorted(days.items())
        if remote.get(day) != (len(rows), sum(h for _, h in rows))
        for row, _ in rows
    ]


def import_observations(conn, db):
    merge(
        conn,
        "source_observation",
        "kind entity_key source url locator observed basis payload",
        "kind entity_key source url locator observed",
        (
            (
                r["kind"],
                r["key"],
                r["source"],
                r["url"],
                r["locator"],
                r["observed"],
                r["basis"],
                Jsonb(json.loads(r["data"])),
            )
            for r in db.execute("SELECT * FROM facts")
        ),
    )
    merge(
        conn,
        "access_observation",
        "version_id edition_id source url locator basis observed access file_url release_kind strong",
        "version_id edition_id source url locator observed access file_url",
        unpublished_access(conn, db),
        immutable=True,
    )
    merge(
        conn,
        "relation_review",
        "relation_id observed decision reviewer reason",
        "relation_id observed",
        db.execute("SELECT relation_key,observed,decision,reviewer,reason FROM relation_reviews"),
        immutable=True,
    )


def relink_checks(conn, db, case_ids, new_runs):
    """Give the published checks the case reference that sending them again would give them.

    A check refers to its case only while the case is collected (in case_ids); otherwise the reference
    is empty. PostgreSQL counts the referring checks per case (from its index); a case whose count
    differs from the checkpoint's is updated in PostgreSQL. That happens only when a case is closed,
    returns, or is collected for the first time after a failed attempt.
    """
    expected = Counter()
    for (case,) in db.execute(
        f"""SELECT json_extract(c.value,'$.case') FROM runs r, json_each(r.checks) c
            WHERE r.id NOT IN ({",".join("?" * len(new_runs))})""",
        new_runs,
    ):
        if case in case_ids:
            expected[case] += 1
    current = dict(
        conn.execute(
            "SELECT case_id,count(*) FROM monitor.source_check WHERE case_id IS NOT NULL GROUP BY case_id"
        )
    )
    gone = sorted(set(current) - set(expected))
    if gone:
        conn.execute("UPDATE monitor.source_check SET case_id=NULL WHERE case_id=ANY(%s)", (gone,))
    missing = sorted(case for case, n in expected.items() if current.get(case) != n)
    if missing:
        conn.execute(
            """UPDATE monitor.source_check SET case_id=detail->>'case'
               WHERE case_id IS NULL AND detail->>'case'=ANY(%s)""",
            (missing,),
        )
    return {"unlinked_cases": len(gone), "relinked_cases": len(missing)}


def import_logs(conn, db, case_ids):
    """Publish the runs that PostgreSQL does not have yet: their checks, changes and feed windows.

    A run in PostgreSQL came from this checkpoint history (validate_history), and the collector never
    changes the logs of a finished run, so its rows are not sent again. The one thing that can change
    afterwards is a check's case reference: it is empty while its case is not collected (closed, or not
    yet added). That is updated in PostgreSQL itself, so the result is the same as sending every run.
    """
    measurements = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='measurements'").fetchone():
        measurements = {r["run"]: r for r in db.execute("SELECT * FROM measurements")}
    published = {n for (n,) in conn.execute("SELECT run_id FROM monitor.collection_run")}
    runs = [r for r in db.execute("SELECT * FROM runs ORDER BY id") if r["id"] not in published]
    relink_checks(conn, db, case_ids, [r["id"] for r in runs])
    run_rows, checks = [], []
    for r in runs:
        m = measurements.get(r["id"])
        summary = json.loads(m["summary"]) if m else {}
        run_rows.append(
            (
                r["id"],
                r["observed"],
                m["local_day"] if m else None,
                bool(m["complete"]) if m else None,
                summary.get("gaps", []),
                Jsonb(summary) if m else None,
            )
        )
        for i, c in enumerate(json.loads(r["checks"])):
            case = c.get("case")
            checks.append(
                (
                    r["id"],
                    i,
                    case if case in case_ids else None,
                    c["source"],
                    c["status"],
                    c.get("url"),
                    Jsonb(c),
                )
            )
    merge(
        conn,
        "collection_run",
        "run_id observed measurement_day complete gaps summary",
        "run_id",
        run_rows,
    )
    merge(
        conn,
        "source_check",
        "run_id position case_id source status url detail",
        "run_id position",
        checks,
    )
    merge(
        conn,
        "change_event",
        "source_row run_id event_type subject_key old_value new_value",
        "source_row",
        (
            (n, run, typ, key, Jsonb(json.loads(old)), Jsonb(json.loads(new)))
            for n, run, typ, key, old, new in db.execute(
                "SELECT rowid,run,type,key,old,new FROM changes"
            )
            if run not in published
        ),
    )
    # A feed window is stored once and never changes; it is sent only when PostgreSQL lacks it.
    windows = {(f, instant(t.isoformat())) for f, t in conn.execute("SELECT feed,observed FROM monitor.feed_window")}
    merge(
        conn,
        "feed_window",
        "feed observed entry_count valid",
        "feed observed",
        (
            (f, t, n, bool(valid))
            for f, t, n, valid in db.execute("SELECT feed,observed,count,valid FROM feed_windows")
            if (f, instant(t)) not in windows
        ),
    )
    merge(
        conn,
        "feed_member",
        "feed observed position guid base_key version_key access source_updated",
        "feed observed position",
        (
            row
            for row in db.execute(
                "SELECT feed,observed,position,guid,base,version,access,source_updated FROM feed_members"
            )
            if (row[0], instant(row[1])) not in windows
        ),
    )
    merge(
        conn,
        "feed_sample",
        "run_id feed observed",
        "run_id feed",
        (row for row in db.execute("SELECT run,feed,observed FROM feed_samples") if row[0] not in published),
    )


def import_queue(conn, db, case_ids):
    """Publish the Austrian collection queue (phase 6E) per case and search. Skipped while the
    migration that creates monitor.collection_queue is not installed; the checkpoint keeps the queue."""
    if not conn.execute("SELECT to_regclass('monitor.collection_queue') IS NOT NULL").fetchone()[0]:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='parlament_at_tasks'").fetchone():
        return 0
    open_rows = defaultdict(lambda: [0, 0])
    tasks = db.execute(
        """SELECT case_id,task,kind,reason,state,total,items,attempts,last_error,updated,results_complete,
                  completed,due FROM parlament_at_tasks"""
    ).fetchall()
    states = {
        (r[0], r[1]): r[2]
        for r in db.execute("SELECT case_id,item,state FROM parlament_at_pending")
    }
    rows, searched = [], defaultdict(set)
    for case, task, kind, reason, state, total, items, attempts, error, updated, complete, completed, due in tasks:
        if case not in case_ids:
            continue
        urls = json.loads(items or "[]")
        searched[case].update(urls)
        pending = sum(states.get((case, u)) in ("pending", "failed") for u in urls)
        failed = sum(states.get((case, u)) == "failed" for u in urls)
        rows.append((case, "parlament_at", task, kind, reason, state, total, len(urls), pending, failed, attempts,
                     (error or "")[:300] or None, updated, complete, completed, due))
    # Rows reached by links, not by a search, are counted on a synthetic per-case entry.
    for (case, url), state in states.items():
        if case in case_ids and state in ("pending", "failed") and url not in searched[case]:
            open_rows[case][0] += 1
            open_rows[case][1] += state == "failed"
    for case, (pending, failed) in open_rows.items():
        rows.append((case, "parlament_at", "links", "links", "historical", "items_pending" if pending else "complete",
                     None, pending, pending, failed, 0, None, None, None, None, None))
    conn.execute("DELETE FROM monitor.collection_queue WHERE source='parlament_at'")
    # The collector is subject to RLS on the destination. DELETE and INSERT share the import transaction.
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO monitor.collection_queue(case_id,source,task,kind,reason,state,total,row_count,
               open_items,failed_items,attempts,last_error,updated,results_complete,completed,due)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            rows,
        )
    return len(rows)


def import_rss_review(conn, db, case_ids):
    """Publish how far each case's review of the retained RSS archive has come (scripts/backend/
    rss_inbox.py) to the collection queue, source 'rss_archive'. A run that read the whole archive
    (no change marker in the database) keeps no review state and publishes no rows."""
    if not conn.execute("SELECT to_regclass('monitor.collection_queue') IS NOT NULL").fetchone()[0]:
        return None
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cursor = db.execute("SELECT observed FROM rss_cursor").fetchone() if "rss_cursor" in names else None
    rows = []
    if cursor and "rss_case" in names:
        for case, sweep in db.execute("SELECT case_id,sweep FROM rss_case ORDER BY case_id"):
            if case not in case_ids:
                continue
            sweep = json.loads(sweep) if sweep else None
            state, total, read = ("partial", sweep.get("total"), sweep.get("read", 0)) if sweep else ("complete", None, 0)
            rows.append((case, "rss_archive", "archive", "archive", "historical", state, total, read, 0, 0, 0, None,
                         cursor[0], None, None, None))
    conn.execute("DELETE FROM monitor.collection_queue WHERE source='rss_archive'")
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO monitor.collection_queue(case_id,source,task,kind,reason,state,total,row_count,
               open_items,failed_items,attempts,last_error,updated,results_complete,completed,due)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            rows,
        )
    return len(rows)


def index_states(conn):
    """The release_file index states this database accepts. A database without the header-processing
    migration does not know 'not_needed'; such a file is then published as 'pending'."""
    definition = conn.execute(
        """SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c
           WHERE c.conrelid='monitor.release_file'::regclass AND c.contype='c'
             AND pg_get_constraintdef(c.oid) LIKE '%index_status%'"""
    ).fetchone()
    return set(re.findall(r"'([a-z_]+)'", definition[0])) if definition else set()


def import_text(conn, db, view):
    available = files(view)
    indexed = {r["key"]: r for r in db.execute("SELECT * FROM indexed")}
    states = index_states(conn)
    attempts = {r["key"]: r for r in db.execute("SELECT * FROM pdf_attempts")}
    permissions = {
        ed: (full, partial, cutoff)
        for ed, full, partial, cutoff in conn.execute("""
        SELECT e.edition_id,monitor.allowed(v.access,e.access,'full'),monitor.allowed(v.access,e.access,'partial'),
               greatest(v.withdrawal_at,e.withdrawal_at)
        FROM monitor.edition e JOIN monitor.version v USING(version_id)""")
    }
    previous_files = dict(conn.execute("SELECT file_id,sha256 FROM monitor.release_file WHERE active"))
    releases, readable = [], set()
    for key, r in available.items():
        url = r.get("url")
        if not url:
            continue
        ed = r.get("parent", key)
        full, partial, cutoff = permissions[ed]
        if not (partial if r["release"] == "partial" else full):
            continue
        idx = indexed.get(key)
        att = attempts.get(key)
        matches = idx is not None and idx["url"] == url
        if matches and cutoff is not None:
            # A retained SQLite text may predate a withdrawal recorded only in PostgreSQL.
            # A failed retry can reuse bytes only if they are already current here.
            fresh = att and instant(att["attempted"]) >= instant(cutoff.isoformat())
            matches = bool(
                fresh
                and (
                    idx["status"] in ("indexed", "partial_text", "no_text")
                    or previous_files.get(key) == idx["sha256"]
                    and bool(idx["sha256"])
                )
            )
        if matches and r["language"] in ("da", "en"):
            readable.add(key)
        part = r.get("part") or (url.rsplit("/", 1)[-1] if "/resource/cellar/" in url else "main")
        status = idx["status"] if matches else "pending"
        # A Danish copy that was not downloaded (scripts.monitor.pdf.NOT_NEEDED) has no file data.
        fetched = matches and status != "not_needed"
        releases.append(
            (
                key,
                ed,
                r["language"],
                part,
                url,
                r["release"],
                r.get("release_epoch") or None,
                True,
                status if status in states else "pending",
                idx["sha256"] if fetched else None,
                idx["bytes"] if fetched else None,
                idx["detail"] if fetched else None,
                att["attempted"] if att else None,
                att["attempts"] if att else 0,
            )
        )
    merge(
        conn,
        "release_file",
        "file_id edition_id language component url release_kind release_epoch active index_status sha256 byte_count error_detail last_attempt attempts",
        "file_id",
        releases,
    )
    conn.execute("""UPDATE monitor.release_file f SET active=false WHERE active
                    AND NOT EXISTS(SELECT FROM stage_release_file s WHERE s.file_id=f.file_id)""")
    # A broken/stale index may still contain pages. Never copy them even into staging.
    # Only the document header is published: the first page, at most HEADER_CHARS characters. A kept
    # checkpoint from before header processing still holds whole files; their other pages and the
    # rest of the first page never return to PostgreSQL.
    skipped, headers = 0, {}
    for key, text in db.execute("SELECT key,text FROM pages WHERE page=1 ORDER BY key"):
        if key not in readable:
            skipped += 1
            continue
        headers[key] = (available[key]["language"], text[:HEADER_CHARS])
    # Unchanged headers are not sent again. Read after the release files: their trigger has already
    # removed the pages of a changed file.
    current = dict(conn.execute("SELECT file_id,md5(body) FROM monitor.text_page WHERE page_no=1"))
    changed = [
        (key, language, 1, body)
        for key, (language, body) in headers.items()
        if current.get(key) != hashlib.md5(body.encode()).hexdigest()
    ]
    merge(conn, "text_page", "file_id language page_no body", "file_id page_no", changed)
    conn.execute(
        "DELETE FROM monitor.text_page WHERE page_no<>1 OR NOT (file_id=ANY(%s))", (sorted(headers),)
    )
    conn.execute("DROP TABLE stage_text_page, stage_release_file")
    return skipped


@contextmanager
def snapshot(path):
    """Open a consistent, private working copy; never upgrade the source in place."""
    with TemporaryDirectory() as td:
        snap = Path(td) / "checkpoint.sqlite"
        source = (
            nullcontext(path)
            if isinstance(path, sqlite3.Connection)
            else closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True))
        )
        with source as src, closing(sqlite3.connect(snap)) as dest:
            if not src.execute("SELECT 1 FROM sqlite_master WHERE name='facts'").fetchone():
                raise ValueError("Input is not a monitor checkpoint")
            src.backup(dest)
        raw = snap.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        store = Store(snap)
        # The exact bytes behind the digest. A durable checkpoint stores these, never a reopened file.
        store.checkpoint_bytes = raw
        del raw
        with closing(store.db):
            if store.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite integrity check failed")
            yield store, digest


def validate_history(conn, db):
    """Refuse a missing or divergent prefix before fetching sources or publishing."""
    runs = {n: instant(t) for n, t in db.execute("SELECT id,observed FROM runs")}
    for n, t in conn.execute("SELECT run_id,observed FROM monitor.collection_run"):
        if runs.get(n) != instant(t.isoformat()):
            raise ValueError("Checkpoint is older or belongs to a different collection history")
    return runs


def checkpoint_lineage(db):
    """Lineage stamped by scripts.backend.checkpoints. Phase 1B checkpoints have none."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='checkpoint_meta'").fetchone():
        return None
    row = db.execute("SELECT value FROM checkpoint_meta WHERE key='lineage'").fetchone()
    return row[0] if row else None


def validate_lineage(conn, db):
    """A production database accepts only its own lineage. Unstamped databases keep phase 2 behaviour."""
    row = conn.execute("SELECT lineage_id::text FROM monitor.collector_lineage").fetchone()
    stamped = checkpoint_lineage(db)
    if row and stamped != row[0]:
        raise ValueError("Checkpoint belongs to a different collection lineage")
    return stamped


def import_checkpoint(conn, path, after=None):
    """Atomically publish one cumulative collector lineage, including reviews and full feed windows.

    ``after(conn, store, digest, runs)`` runs inside the same transaction. The production pipeline
    uses it to store the durable checkpoint and its run record, so both commit or neither does.
    """
    with snapshot(path) as (store, digest), conn.transaction():
        db = store.db
        conn.execute("SELECT pg_advisory_xact_lock(7226030156)")
        validate_lineage(conn, db)
        runs = validate_history(conn, db)
        if not runs:
            raise ValueError("Checkpoint contains no observations")
        if conn.execute("SELECT 1 FROM monitor.import_receipt WHERE digest=%s", (digest,)).fetchone():
            return {"digest": digest, "already_imported": True}
        view = store.view()
        previous_setting = conn.execute("SELECT current_setting('monitor.importing',true)").fetchone()[0]
        conn.execute("SELECT set_config('monitor.importing','on',true)")
        ids = import_entities(conn, view)
        conn.execute("SELECT set_config('monitor.importing',%s,true)", (previous_setting or "",))
        import_observations(conn, db)
        import_logs(conn, db, ids)
        queued = import_queue(conn, db, ids)
        reviews = import_rss_review(conn, db, ids)
        skipped = import_text(conn, db, view)
        conn.execute(
            "INSERT INTO monitor.import_receipt(digest,last_run) VALUES (%s,%s)", (digest, max(runs))
        )
        extra = after(conn, store, digest, runs) if after else None
        return {
            **(extra or {}),
            "digest": digest,
            "already_imported": False,
            "versions": len(view["version"]),
            "pages": conn.execute("SELECT count(*) FROM monitor.text_page").fetchone()[0],
            "skipped_unpublished_pages": skipped,
            "collection_queue": queued,
            "rss_reviews": reviews,
        }
