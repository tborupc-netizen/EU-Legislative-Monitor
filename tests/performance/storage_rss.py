"""Storage and RSS measurements on a disposable PostgreSQL database (phase 7, storage optimisation).

Measures the code of the checkout given with ``--root`` (default: this checkout), so the same
script measures the main branch before and this branch after the change, on the same checkpoint
and the same synthetic RSS archive. It never contacts a source and never writes to the checkpoint
it is given: every step works on a private copy.

Typical use (see docs/storage-optimization.md for the full sequence and the recorded results):

  python tests/performance/storage_rss.py --root ../main setup --db eulm_measure
  python tests/performance/storage_rss.py --root ../main archive --db eulm_measure --days 365
  python tests/performance/storage_rss.py --root ../main publish --db eulm_measure --state work.sqlite
  python tests/performance/storage_rss.py --root ../main project --db eulm_measure --state work.sqlite
  python tests/performance/storage_rss.py sizes --db eulm_measure

Database bytes are counted on the wire by a local TCP proxy between the client and PostgreSQL.
Rows read are PostgreSQL's own table statistics (sequential and index tuple reads) for the RSS tables.
"""

import argparse
import gzip
import hashlib
import json
import os
import random
import shutil
import socket
import sys
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

ADMIN = os.environ.get("MONITOR_TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/postgres")
NOW = datetime(2026, 12, 4, 4, 0, tzinfo=UTC)  # The synthetic archive ends here (05.00 Copenhagen).
RSS_TABLES = ("rss_payload", "rss_appearance", "rss_document_index", "rss_window", "rss_poll")


def load(root):
    """Import the collector modules of the checkout under test."""
    sys.path.insert(0, str(Path(root).resolve()))
    import psycopg  # noqa: F401  (fail early without the PostgreSQL requirements)

    from scripts.monitor.store import Store  # noqa: F401

    return sys.modules


class Proxy:
    """Counts the bytes between the client and PostgreSQL. Loopback only, test tooling only."""

    def __init__(self, host="127.0.0.1", port=5432):
        self.upstream = (host, port)
        self.sent = self.received = 0
        self.lock = threading.Lock()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            upstream = socket.create_connection(self.upstream)
            for s in (client, upstream):  # Forward small protocol messages at once (no Nagle delay).
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self.pipe, args=(client, upstream, "sent"), daemon=True).start()
            threading.Thread(target=self.pipe, args=(upstream, client, "received"), daemon=True).start()

    def pipe(self, src, dst, field):
        try:
            while data := src.recv(65536):
                with self.lock:
                    setattr(self, field, getattr(self, field) + len(data))
                dst.sendall(data)
        except OSError:
            pass
        finally:
            for s in (src, dst):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def reset(self):
        with self.lock:
            self.sent = self.received = 0

    def counts(self):
        with self.lock:
            return {"sent_bytes": self.sent, "received_bytes": self.received}


def url(db, port=None):
    from psycopg.conninfo import make_conninfo

    extra = {"dbname": db}
    if port:
        extra.update(host="127.0.0.1", port=port, sslmode="disable")
    return make_conninfo(ADMIN, **extra)


def connect(db, port=None, **kw):
    import psycopg

    return psycopg.connect(url(db, port), autocommit=True, **kw)


def applied(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS public.measure_migration(name text PRIMARY KEY)")
    return {r[0] for r in conn.execute("SELECT name FROM public.measure_migration")}


def migrate(conn, root):
    """Apply the checkout's migrations not yet applied, as the installer would (in file order)."""
    done = applied(conn)
    new = []
    for path in sorted((Path(root) / "supabase/migrations").glob("*.sql")):
        if path.name in done:
            continue
        start = time.monotonic()
        with conn.transaction():
            conn.execute(path.read_text())
            conn.execute("INSERT INTO public.measure_migration VALUES (%s)", (path.name,))
        new.append({"name": path.name, "elapsed_s": round(time.monotonic() - start, 3)})
    return new


def cmd_setup(args):
    from psycopg import sql

    with connect("postgres") as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(args.db)))
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(args.db)))
    with connect(args.db) as conn:
        with conn.transaction():
            conn.execute((Path(args.root) / "tests/postgres/auth_fixture.sql").read_text())
        return {"migrations": migrate(conn, args.root)}


def cmd_migrate(args):
    with connect(args.db) as conn:
        return {"migrations": migrate(conn, args.root)}


# --------------------------------------------------------------------------------------------
# Synthetic RSS archive. Deterministic for a given seed and length; shaped after the observed
# Council channels (500-item document windows, about 200 new documents per working day).
# --------------------------------------------------------------------------------------------

THEMES = ["THMGA", "THMER", "THMEFA", "THMJHA", "THMESPHCA", "THMCOM", "THMTTE", "THMAF", "THMENV",
          "THMEYC", "THMENL"]
AGENDAS = ["AGNDCONS", "AGNDCRP1", "AGNDCRP2", "AGNDCSA", "AGNDCATS", "AGNDTXCM"]
WORDS = ("regulation directive council working party proposal amendment presidency compromise text "
         "customs union energy market digital services artificial intelligence migration asylum fisheries "
         "agriculture budget transport maritime aviation public procurement competition taxation health "
         "medicinal products chemicals climate emissions packaging waste water rail road safety data "
         "protection financial services banking insurance capital markets trade sanctions enlargement "
         "security defence cohesion education youth culture employment social affairs").split()


def window_size(channel):
    return 500 if channel.split("/")[1] in ("LD", "LPD") else 100


class Archive:
    """Documents published on working days; each appears in several channels and leaves each
    channel's window when the window is full. Some documents change later (a new appearance)."""

    def __init__(self, seed, cases, known):
        self.rng = random.Random(seed)
        self.cases = cases  # case -> (com, celex)
        self.known = known  # existing version keys of the checkpoint (tracked versions)
        self.counter = {}

    def version(self, year):
        series = self.rng.choices(["ST", "WK", "CM", "PE-CONS", "SN"], [60, 20, 15, 3, 2])[0]
        self.counter[series, year] = n = self.counter.get((series, year), 4999) + self.rng.randint(1, 3)
        suffix = self.rng.choices(["INIT", "REV 1", "ADD 1", "COR 1", "REV 2", "ADD 1 REV 1"],
                                  [70, 12, 9, 4, 3, 2])[0]
        return f"{series} {n}/{year} {suffix}"

    def document(self, when):
        rng = self.rng
        if self.known and rng.random() < 0.004:
            key = rng.choice(self.known)  # A version the store already tracks
        else:
            key = self.version(when.year)
        subject = " ".join(rng.choice(WORDS) for _ in range(rng.randint(6, 18))).capitalize()
        roll = rng.random()
        if roll < 0.012:
            case = rng.choice(sorted(self.cases))
            subject += f" - Interinstitutional file: {case[:9]} ({case[10:13]})"
        elif roll < 0.016:
            case = rng.choice(sorted(self.cases))
            com, celex = self.cases[case]
            if com:
                subject += f" COM({com.split('/')[1].split()[0]}) {int(com.split()[1].split('/')[0])} final"
        access = rng.choices(["public", "not_public", "partial"], [35, 60, 5])[0]
        series, rest = key.split(" ", 1)
        number, rest = rest.split("/", 1)
        year, version = rest.split(" ", 1)
        code = "-".join([series, number, year, *version.split()])
        link = f"https://data.consilium.europa.eu/doc/document/{code}/en/pdf" if access != "not_public" else ""
        return {"key": key, "subject": subject, "access": access, "code": code, "link": link,
                "themes": rng.sample(THEMES, rng.choice([0, 1, 1, 2])),
                "agenda": rng.choice(AGENDAS) if rng.random() < 0.05 else None}

    def item(self, doc, channel, when, revision=0):
        lang = channel.split("/")[0]
        link = doc["link"].replace("/en/pdf", f"/{lang}/pdf") if doc["link"] else ""
        content = {"public": "", "partial": "Partially accessible version",
                   "not_public": "This document is not accessible to the public"}[doc["access"]]
        fields = {"title": [doc["key"]], "link": [link], "description": [doc["subject"]],
                  "guid": [f"{doc['code']}_{lang.upper()}"], "updated": [when.isoformat()]}
        if channel.split("/")[1] == "LD":
            fields["content"] = [content]
        if channel.split("/")[1].startswith("THM"):
            fields["category"] = [channel.split("/")[1]]
        if revision:
            fields["description"] = [doc["subject"] + f" (revised {revision})"]
        base = " ".join(doc["key"].split()[:2])
        return {"guid": fields["guid"][0], "base": base, "version": doc["key"], "access": doc["access"],
                "source_time": when.isoformat(), "fields": fields}

    def channels(self, doc):
        out = ["en/LD", "da/LD"]
        if doc["access"] == "public":
            out.append("en/LPD")
        for theme in doc["themes"]:
            out += [f"en/{theme}", f"da/{theme}"]
        if doc["agenda"]:
            out += [f"en/{doc['agenda']}", f"da/{doc['agenda']}"]
        return out


def cmd_archive(args):
    """Write `days` of archive history ending at NOW straight into the archive tables."""
    from psycopg.types.json import Jsonb
    from scripts.monitor.sources import document_feeds as feeds
    from scripts.monitor.store import Store

    prior = Store(args.state).view() if args.state else {"case": {}, "version": {}}
    cases = {c: (r.get("commission_reference"), r.get("celex")) for c, r in prior["case"].items()}
    archive = Archive(args.seed, cases, sorted(prior["version"]))
    start = NOW - timedelta(days=args.days)
    events = []  # (when, channel, doc, revision)
    day = start
    while day < NOW:
        if day.weekday() < 5:
            for _ in range(int(args.per_day * archive.rng.uniform(0.7, 1.3))):
                when = day + timedelta(hours=archive.rng.uniform(6, 18))
                doc = archive.document(when)
                for channel in archive.channels(doc):
                    if channel in feeds.CHANNELS:
                        events.append((when, channel, doc, 0))
                if archive.rng.random() < 0.06:  # A later change: access, title or link.
                    later = when + timedelta(days=archive.rng.uniform(0.5, 20))
                    if later < NOW:
                        changed = dict(doc, access=archive.rng.choice(["public", "not_public", "partial"]))
                        for channel in archive.channels(changed):
                            if channel in feeds.CHANNELS:
                                events.append((later, channel, changed, 1))
        day += timedelta(days=1)
    events.sort(key=lambda e: e[0])
    # Replay per channel: a 4-hourly poll observes each item; items leave when the window overflows.
    windows = {}  # channel -> OrderedDict {guid: (first_seen, digest, item)}, oldest first
    payloads, appearances, index = {}, [], {}
    polls = []
    for when, channel, doc, revision in events:
        item = archive.item(doc, channel, when, revision)
        seen = when.replace(minute=47, second=0, microsecond=0) + timedelta(hours=(4 - when.hour % 4) % 4)
        d = feeds.digest(item)
        payloads[d] = item
        members = windows.setdefault(channel, OrderedDict())
        old = members.get(item["guid"])
        if old and old[1] == d:
            continue
        if old:
            appearances.append((channel, item["guid"], old[0], seen, old[1]))
            del members[item["guid"]]
        members[item["guid"]] = (seen, d, item)
        if len(members) > window_size(channel):
            oldest, (first, dg, _) = members.popitem(last=False)
            appearances.append((channel, oldest, first, seen, dg))
        key = (channel, item["guid"], item["version"])
        row = index.get(key)
        sub = item["fields"]["description"][0][:600]
        lnk = item["fields"]["link"][0][:400]
        if row:
            row.update(subject=sub, link=lnk, access=item["access"], source_time=item["source_time"],
                       last_seen=max(row["last_seen"], seen))
        else:
            index[key] = dict(subject=sub, link=lnk, access=item["access"], source_time=item["source_time"],
                              first_seen=seen, last_seen=seen)
    for channel, members in windows.items():
        for guid, (first, d, _) in members.items():
            appearances.append((channel, guid, first, None, d))
    for channel in feeds.CHANNELS:
        t = NOW - timedelta(days=min(args.days, 90))
        while t < NOW:
            polls.append((channel, t, window_size(channel), window_size(channel) - 3, 1, None))
            t += timedelta(hours=4)
    # Retention as rss_inbox.prune applies it: closed appearances older than 365 days go, their
    # payloads with them; the compact index keeps every versioned item.
    cutoff = NOW - timedelta(days=365)
    kept = [a for a in appearances if a[3] is None or a[3] >= cutoff]
    used = {a[4] for a in kept}
    with connect(args.db) as conn, conn.transaction():
        cur = conn.cursor()
        with cur.copy("COPY monitor.rss_payload(digest,item) FROM STDIN") as cp:
            for d in used:
                cp.write_row((d, Jsonb(payloads[d])))
        with cur.copy("COPY monitor.rss_appearance(channel,guid,first_seen,closed_at,digest) FROM STDIN") as cp:
            for row in kept:
                cp.write_row(row)
        with cur.copy("""COPY monitor.rss_document_index(channel,guid,version_key,subject,link,access,source_time,
                         first_seen,last_seen) FROM STDIN""") as cp:
            for (channel, guid, version), r in index.items():
                if version:
                    cp.write_row((channel, guid, version, r["subject"], r["link"], r["access"], r["source_time"],
                                  r["first_seen"], r["last_seen"]))
        for channel, members in windows.items():
            cur.execute("INSERT INTO monitor.rss_window VALUES (%s,%s,%s)",
                        (channel, NOW - timedelta(hours=1), Jsonb({g: m[1] for g, m in members.items()})))
        with cur.copy("COPY monitor.rss_poll(channel,observed,entries,overlap,changed,issue) FROM STDIN") as cp:
            for row in polls:
                cp.write_row(row)
        conn.execute("ANALYZE")
    return {"days": args.days, "documents_per_working_day": args.per_day, "payloads": len(used),
            "appearances": len(kept), "pruned_appearances": len(appearances) - len(kept),
            "index_rows": len(index), "polls": len(polls)}


def cmd_polls(args):
    """One day of 4-hourly polls through the poller's own save_window (and prune at the end)."""
    from scripts.backend import rss_inbox
    from scripts.monitor.sources import document_feeds as feeds
    from scripts.monitor.store import Store

    prior = Store(args.state).view() if args.state else {"case": {}, "version": {}}
    cases = {c: (r.get("commission_reference"), r.get("celex")) for c, r in prior["case"].items()}
    archive = Archive(args.seed * 1000 + args.day, cases, sorted(prior["version"]))
    # Fresh document numbers above the history's.
    archive.counter = {(s, 2026): 500000 + 20000 * args.day for s in ("ST", "WK", "CM", "PE-CONS", "SN")}
    start = NOW + timedelta(days=args.day - 1)
    docs = [(start + timedelta(hours=archive.rng.uniform(0, 24)), archive.document(start))
            for _ in range(int(args.per_day))]
    with connect(args.db) as conn:
        windows = {ch: m for ch, m in conn.execute("SELECT channel,members FROM monitor.rss_window")}
        items = {}
        for channel, members in windows.items():
            digests = list(members.values())
            for d, item in conn.execute("SELECT digest,item FROM monitor.rss_payload WHERE digest=ANY(%s)", (digests,)):
                items[d] = item
        order = {}
        for channel, guid, first in conn.execute(
                "SELECT channel,guid,first_seen FROM monitor.rss_appearance WHERE closed_at IS NULL"):
            order[channel, guid] = first
        current = {ch: {g: items[d] for g, d in m.items() if d in items} for ch, m in windows.items()}
        polls = 0
        for poll in range(6):
            when = start + timedelta(hours=4 * poll + 0.8)
            fresh = [doc for t, doc in docs if when - timedelta(hours=4) < t <= when]
            changed = archive.rng.sample(sorted({g for m in current.values() for g in m}),
                                         k=min(3, sum(len(m) for m in current.values())))
            for channel in feeds.CHANNELS:
                members = current.setdefault(channel, {})
                for doc in fresh:
                    if channel in archive.channels(doc):
                        item = archive.item(doc, channel, when)
                        members[item["guid"]] = item
                        order[channel, item["guid"]] = when
                for guid in changed:
                    if guid in members:  # An access change of an item still in the window.
                        item = json.loads(json.dumps(members[guid]))
                        item["access"] = "not_public" if item["access"] != "not_public" else "public"
                        item["fields"]["updated"] = [when.isoformat()]
                        members[guid] = item
                        order[channel, guid] = when
                while len(members) > window_size(channel):
                    oldest = min(members, key=lambda g: order.get((channel, g), NOW))
                    members.pop(oldest)
                rss_inbox.save_window(conn, channel, when.isoformat(), list(members.values()))
                polls += 1
        rss_inbox.prune(conn)
        conn.execute("ANALYZE")
    return {"day": args.day, "polls": polls, "new_documents": len(docs)}


# --------------------------------------------------------------------------------------------
# Publication and projection
# --------------------------------------------------------------------------------------------


def table_reads(conn):
    conn.execute("SELECT pg_stat_clear_snapshot()")
    return {r[0]: (r[1] or 0) + (r[2] or 0) for r in conn.execute(
        """SELECT relname,seq_tup_read,idx_tup_fetch FROM pg_stat_user_tables
           WHERE schemaname='monitor' AND relname=ANY(%s)""", (list(RSS_TABLES),))}


def studies_of(view):
    """The collection configuration PostgresTarget.studies() would give without extra keywords."""
    from scripts.monitor.model import reference
    from scripts.monitor.targets import Study

    studies = {}
    for case, rec in sorted(view["case"].items()):
        com, celex = rec.get("commission_reference"), rec.get("celex")
        words = [case]
        if com:
            ref = reference(com)
            words += [com, f"COM({ref.year}) {ref.number}"]
        if celex:
            words.append(celex)
        studies[case] = Study(celex, list(dict.fromkeys(words)), [], com)
    return studies


def known_of(view, studies):
    from scripts.monitor import report

    return {case: {r["right"] for r in report.relations(view, "case_document", case)
                   if r["confidence"] == "confirmed"} for case in studies}


@contextmanager
def measured(proxy, db):
    with connect(db) as stats:
        before = table_reads(stats)
        proxy.reset()
        start, cpu = time.monotonic(), time.process_time()
        result = {}
        yield result
        result["elapsed_s"] = round(time.monotonic() - start, 3)
        result["client_cpu_s"] = round(time.process_time() - cpu, 3)
        result.update(proxy.counts())
        time.sleep(1.2)  # Let the measured backend report its table statistics.
        after = table_reads(stats)
        result["rows_read"] = {t: after.get(t, 0) - before.get(t, 0) for t in RSS_TABLES}
        result["rows_read_total"] = sum(result["rows_read"].values())


def cmd_project(args):
    """The daily collection's RSS archive step, against --state (a working copy of a checkpoint).
    The projected facts are applied to the copy, as the daily collection does."""
    from scripts.backend import rss_inbox
    from scripts.monitor.model import Batch
    from scripts.monitor.store import Store

    store = Store(args.state)
    prior = store.view()
    studies = studies_of(prior)
    known = known_of(prior, studies)
    proxy = Proxy()
    batch = Batch(observed=(NOW + timedelta(days=args.day, hours=2)).isoformat())
    progress = None
    with measured(proxy, args.db) as result:
        with connect(args.db, proxy.port) as conn:
            incremental = getattr(rss_inbox, "project_archive", None)
            if incremental and not args.full:
                progress = incremental(conn, batch, studies, known, prior, store.db)
                result["function"] = "project_archive"
            else:
                rss_inbox.project_history(conn, batch, studies, known, prior)
                result["function"] = "project_history"
    start = time.monotonic()
    run, changes = store.apply(batch, hook=progress.save if progress else None)
    result["apply_s"] = round(time.monotonic() - start, 3)
    result["projected_facts"] = sum(1 for f in batch.facts)
    result["changes"] = len(changes)
    result["run"] = run
    check = next((c for c in batch.checks if c.get("feed") == "retained_document_history"), {})
    result["summary_check"] = {k: v for k, v in check.items() if k not in ("source", "url", "status")}
    # What the projection did (full or incremental, and why); the code before December 2026 always read all.
    result["mode"] = check.get("mode", "full")
    if args.facts:
        rows = store.db.execute("""SELECT kind,key,source,url,locator,observed,data FROM facts WHERE source='rss'
                                   ORDER BY 1,2,3,4,5""").fetchall()
        access = store.db.execute("""SELECT * FROM access_log WHERE source='rss' ORDER BY 1,2,3,4,5,6,7,8""").fetchall()
        Path(args.facts).write_text(json.dumps({"facts": [list(r) for r in rows],
                                                 "access_log": [list(r) for r in access]}, ensure_ascii=False))
        result["rss_facts"] = len(rows)
        result["rss_access_log"] = len(access)
    store.db.close()
    return result


def cmd_publish(args):
    """Publish --state as the production pipeline does (the import transaction), after the
    checkout's own checkpoint maintenance when it has one. Measures time and wire bytes."""
    from scripts.backend import importer

    proxy = Proxy()
    result = {}
    maintenance = None
    try:
        from scripts.backend import text_cleanup as maintenance
    except ImportError:
        pass
    if maintenance and not args.no_cleanup:
        result["cleanup"] = maintenance.clean_file(args.state)
    # Bytes sent per merged table (the COPY of its staging rows and the merge statement).
    per_table, merge = {}, importer.merge

    def counted(conn, table, *rest, **kw):
        before = proxy.counts()["sent_bytes"]
        try:
            return merge(conn, table, *rest, **kw)
        finally:
            per_table[table] = per_table.get(table, 0) + proxy.counts()["sent_bytes"] - before

    importer.merge = counted
    with measured(proxy, args.db) as m:
        with connect(args.db, proxy.port) as conn:
            info = importer.import_checkpoint(conn, args.state)
    importer.merge = merge
    result.update(m)
    result["sent_bytes_by_table"] = dict(sorted(per_table.items(), key=lambda kv: -kv[1]))
    result["import"] = {k: v for k, v in info.items() if k in ("already_imported", "versions", "pages")}
    return result


def cmd_sizes(args):
    """Relation sizes of the app's schemas (tables with TOAST, and each index), and the database."""
    with connect(args.db) as conn:
        if args.vacuum:
            conn.execute("VACUUM FULL ANALYZE" if args.vacuum == "full" else "VACUUM ANALYZE")
        tables = {}
        for schema, name, heap, toast, indexes in conn.execute(
            """SELECT n.nspname,c.relname,pg_relation_size(c.oid),
                      coalesce(pg_total_relation_size(c.reltoastrelid),0),pg_indexes_size(c.oid)
               FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE c.relkind IN ('r','p') AND n.nspname IN ('monitor','public')
               ORDER BY 1,2"""
        ):
            tables[f"{schema}.{name}"] = {"table": heap + toast, "indexes": indexes}
        index_sizes = {f"{s}.{i}": n for s, i, n in conn.execute(
            """SELECT schemaname,indexname,pg_relation_size(format('%I.%I',schemaname,indexname)::regclass)
               FROM pg_indexes WHERE schemaname IN ('monitor','public') ORDER BY 1,2""")}
        counts = {}
        for table in ("document", "version", "edition", "meeting", "relation", "release_file", "text_page",
                      "source_observation", "access_observation", "change_event", "rss_appearance",
                      "rss_payload", "rss_document_index"):
            if conn.execute("SELECT to_regclass(%s)", (f"monitor.{table}",)).fetchone()[0]:
                counts[table] = conn.execute(f"SELECT count(*) FROM monitor.{table}").fetchone()[0]
        text = conn.execute("""SELECT count(*),coalesce(sum(octet_length(body)),0),count(*) FILTER (WHERE page_no>1)
                               FROM monitor.text_page""").fetchone()
        return {
            "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
            "app_bytes": sum(t["table"] + t["indexes"] for t in tables.values()),
            "tables": tables,
            "indexes": index_sizes,
            "counts": counts,
            "text_pages": {"rows": text[0], "body_bytes": text[1], "rows_after_page_1": text[2]},
        }


def cmd_checkpoint(args):
    """Raw and gzip-compressed size of a checkpoint as checkpoints.store_checkpoint stores it."""
    from scripts.backend import importer

    with importer.snapshot(args.state) as (store, digest):
        raw = store.checkpoint_bytes
        pages = store.db.execute("SELECT count(*),coalesce(sum(length(CAST(text AS BLOB))),0) FROM pages").fetchone()
        free = store.db.execute("PRAGMA freelist_count").fetchone()[0]
        size = store.db.execute("PRAGMA page_size").fetchone()[0]
    return {"raw_bytes": len(raw), "gzip_bytes": len(gzip.compress(raw, compresslevel=6)),
            "freelist_bytes": free * size, "pages": pages[0], "page_text_bytes": pages[1],
            "digest": digest}


def cmd_copy(args):
    shutil.copyfile(args.source, args.state)
    return {"state": args.state, "sha256": hashlib.sha256(Path(args.state).read_bytes()).hexdigest()}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--db", required=True)
    s = sub.add_parser("migrate")
    s.add_argument("--db", required=True)
    s = sub.add_parser("copy")
    s.add_argument("--source", required=True)
    s.add_argument("--state", required=True)
    s = sub.add_parser("archive")
    s.add_argument("--db", required=True)
    s.add_argument("--state")
    s.add_argument("--days", type=int, default=365)
    s.add_argument("--per-day", type=float, default=200)
    s.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("polls")
    s.add_argument("--db", required=True)
    s.add_argument("--state")
    s.add_argument("--day", type=int, required=True)
    s.add_argument("--per-day", type=float, default=200)
    s.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("project")
    s.add_argument("--db", required=True)
    s.add_argument("--state", required=True)
    s.add_argument("--day", type=int, default=0)
    s.add_argument("--full", action="store_true", help="Force the complete archive pass")
    s.add_argument("--facts", help="Write the resulting RSS facts to this JSON file")
    s = sub.add_parser("publish")
    s.add_argument("--db", required=True)
    s.add_argument("--state", required=True)
    s.add_argument("--no-cleanup", action="store_true")
    s = sub.add_parser("sizes")
    s.add_argument("--db", required=True)
    s.add_argument("--vacuum", choices=("plain", "full"))
    s = sub.add_parser("checkpoint")
    s.add_argument("--state", required=True)
    args = p.parse_args(argv)
    load(args.root)
    result = globals()["cmd_" + args.command](args)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
