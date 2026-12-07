"""Persist bounded Council feed snapshots independently of the production checkpoint."""

import hashlib
import json
import os
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from scripts.monitor.http import Client
from scripts.monitor.model import Batch, utcnow
from scripts.monitor.sources import document_feeds as feeds

RSS_LOCK = 7226030163
# GitHub's schedule trigger is best effort: the four-hourly cron has in practice run every 8-22 hours.
# A gap above POLL_GAP is recorded as delayed_poll, but a late run alone does not fail the job.
POLL_GAP = timedelta(hours=30)
SOFT_ISSUES = frozenset({"delayed_poll"})


def save_window(conn, channel, when, rows):
    """Update compact membership, close old appearances and open new ones atomically."""
    stamp = datetime.fromisoformat(when)
    payloads, window = {}, {}
    for row in rows:
        digest = feeds.digest(row)
        guid = row["guid"]
        if guid in window and window[guid] != digest:
            raise ValueError("Conflicting items with one GUID in the same window")
        window[guid] = digest
        payloads[digest] = row
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (RSS_LOCK,))
        previous = conn.execute(
            "SELECT observed,members FROM monitor.rss_window WHERE channel=%s", (channel,)
        ).fetchone()
        if previous and stamp <= previous[0]:
            return "already_observed"
        old = previous[1] if previous else {}
        new_keys = {g for g in window if old.get(g) != window[g]}
        ended = [g for g in old if window.get(g) != old[g]]
        overlap = len(window.keys() & old.keys()) if previous else None
        issues = []
        if not window:
            issues.append("empty_window")
        if overlap == 0:
            issues.append("no_overlap")
        if previous and stamp - previous[0] > POLL_GAP:
            issues.append("delayed_poll")
        issue = ",".join(issues) or None
        conn.execute(
            """INSERT INTO monitor.rss_poll(channel,observed,entries,overlap,changed,issue)
               VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (channel, stamp, len(rows), overlap, len(new_keys & old.keys()), issue),
        )
        if not window:
            return issue  # Keep the last usable window as the comparison baseline.
        if ended:
            conn.execute(
                """UPDATE monitor.rss_appearance SET closed_at=%s
                   WHERE channel=%s AND guid=ANY(%s) AND closed_at IS NULL""",
                (previous[0], channel, ended),
            )
        if new_keys:
            new_payloads = {window[g]: payloads[window[g]] for g in new_keys}
            conn.execute(
                """INSERT INTO monitor.rss_payload SELECT key,value FROM jsonb_each(%s)
                   ON CONFLICT DO NOTHING""", (Jsonb(new_payloads),)
            )
            conn.execute(
                """INSERT INTO monitor.rss_appearance(channel,guid,first_seen,digest)
                   SELECT %s,key,%s,value FROM jsonb_each_text(%s)""",
                (channel, stamp, Jsonb({g: window[g] for g in new_keys})),
            )
        index_window(conn, channel, stamp, rows)
        if previous and window == old:
            conn.execute("UPDATE monitor.rss_window SET observed=%s WHERE channel=%s", (stamp, channel))
        else:
            conn.execute(
                """INSERT INTO monitor.rss_window VALUES (%s,%s,%s) ON CONFLICT(channel) DO UPDATE
                   SET members=excluded.members,observed=excluded.observed""", (channel, stamp, Jsonb(window))
            )
    return issue


def index_window(conn, channel, stamp, rows):
    """Keep compact metadata of every versioned item without expiry (phase 6E). Skipped while the
    migration that creates the index is not installed."""
    if not conn.execute("SELECT to_regclass('monitor.rss_document_index') IS NOT NULL").fetchone()[0]:
        return
    entries = [
        (channel, r["guid"], r["version"], (next(iter(r["fields"].get("description", [])), "") or "")[:600],
         (next(iter(r["fields"].get("link", [])), "") or "")[:400], r["access"], r.get("source_time"), stamp, stamp)
        for r in rows if r.get("version")
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO monitor.rss_document_index VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (channel,guid,version_key) DO UPDATE SET last_seen=greatest(
                 monitor.rss_document_index.last_seen,excluded.last_seen),subject=excluded.subject,
                 link=excluded.link,access=excluded.access,source_time=excluded.source_time""",
            entries,
        )


def prune(conn):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (RSS_LOCK,))
        conn.execute("DELETE FROM monitor.rss_poll WHERE observed < now() - interval '90 days'")
        conn.execute("DELETE FROM monitor.rss_appearance WHERE closed_at < now() - interval '365 days'")
        conn.execute("""DELETE FROM monitor.rss_payload p WHERE NOT EXISTS
                       (SELECT FROM monitor.rss_appearance a WHERE a.digest=p.digest)""")


def poll_status(results):
    """'partial' for real collection problems, 'delayed' when the only issue is a late run."""
    issues = [set(r["issue"].split(",")) for r in results.values() if r["issue"]]
    if any(i - SOFT_ISSUES for i in issues):
        return "partial"
    return "delayed" if issues else "ok"


def poll(conn):
    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (RSS_LOCK,)).fetchone()[0]:
        return {"status": "skipped", "reason": "another_rss_poll"}
    batch = Batch()
    client = Client(batch, interval=1)
    results = {}
    stopped = False
    try:
        for channel, url in feeds.CHANNELS.items():
            when = utcnow()
            if stopped:
                issue = "skipped_after_access_block"
            else:
                try:
                    rows = feeds.parse(client.get("rss", url, feeds.MIME))
                    when = utcnow()
                    issue = save_window(conn, channel, when, rows)
                    results[channel] = {"entries": len(rows), "issue": issue}
                    continue
                except (ValueError, SyntaxError, OSError) as exc:
                    issue = str(exc)[:300]
                    stopped = feeds.access_block(batch.checks)
            conn.execute(
                "INSERT INTO monitor.rss_poll(channel,observed,issue) VALUES (%s,%s,%s)",
                (channel, when, issue),
            )
            results[channel] = {"issue": issue}
        prune(conn)
        return {"status": poll_status(results), "channels": results}
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (RSS_LOCK,))


# --- The daily run's projection of the retained archive (scripts/monitor/measurement.collect) --------
#
# A run reads only what it needs, in one REPEATABLE READ snapshot:
# - delta: rows whose change marker (migration 20261204000700) the previous run's snapshot did not see;
# - targeted: the items of document numbers whose standing changed for a case (a version or base
#   document that became, or stopped being, a confirmed part of the case);
# - tracked: every retained appearance of a document that became tracked (it entered the working copy
#   or matched now), so its later access changes and withdrawals are followed as before;
# - review: a new, reopened or changed case (keywords, title, COM, CELEX, bodies, subject codes,
#   matching rules) is matched against the whole archive, appearances then compact index, in
#   first-seen order, MONITOR_RSS_SWEEP_ROWS rows per run. The delta is matched for it meanwhile.
# Every row read is matched against every case. A row is projected when it matches a case or, for a
# full appearance, when its document is tracked; rows are projected in archive order (appearances,
# then compact index rows; each by first seen), so repeated observations of one item merge in time
# order. The result equals a projection of the whole archive (mode "full"), which the run does when
# its checkpoint has no snapshot yet (the first run after the migration), when the database lacks
# the change marker, when MONITOR_RSS_REMATCH=full, and after a database restore that put the
# transaction counter behind the stored snapshot.
#
# The snapshot, the per-case matching state, the review progress and the tracked documents are
# written to the working copy in the transaction that stores the run's facts (ArchiveProgress.save)
# and published with the checkpoint. A run that fails before publication stores nothing, and the
# next run reads the same rows again; a run never skips rows because another run failed.

# Part of every case's matching signature. Increase it when Matcher or project() change what a row
# yields: every case is then reviewed against the whole archive again, spread over runs.
MATCHER_VERSION = 1
SWEEP_ROWS = 250_000
APPEARANCE, INDEX = 0, 1
STATE_TABLES = (
    """CREATE TABLE IF NOT EXISTS rss_cursor(
         id INTEGER PRIMARY KEY CHECK (id = 1), snapshot TEXT NOT NULL, xmax TEXT NOT NULL, observed TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rss_case(
         case_id TEXT PRIMARY KEY, signature TEXT NOT NULL, versions TEXT NOT NULL, sweep TEXT)""",
    "CREATE TABLE IF NOT EXISTS rss_tracked(version TEXT PRIMARY KEY)",
)
FULL_ITEMS = """SELECT a.channel,a.guid,a.first_seen,p.item FROM monitor.rss_appearance a
                JOIN monitor.rss_payload p USING(digest)"""
COMPACT_ITEMS = """SELECT i.channel,i.guid,i.first_seen,i.version_key,i.subject,i.link,i.access,i.source_time
                   FROM monitor.rss_document_index i
                   WHERE NOT EXISTS (SELECT FROM monitor.rss_appearance a WHERE a.channel=i.channel AND a.guid=i.guid)"""
# Changed since the previous snapshot. A marker at or above the current xmax cannot come from this
# database's own transactions (only from a logical copy); the full projection that follows a restore
# has read such rows.
CHANGED = """{0}.change_xid >= pg_snapshot_xmin(%(prev)s::pg_snapshot)
             AND NOT pg_visible_in_snapshot({0}.change_xid, %(prev)s::pg_snapshot)
             AND {0}.change_xid < pg_snapshot_xmax(pg_current_snapshot())"""
PAIRS = "(SELECT * FROM unnest(%(channels)s::text[], %(guids)s::text[]))"


def compact_row(guid, version, subject, link, access, source_time):
    return {"guid": guid, "version": version, "base": " ".join(version.split()[:2]),
            "access": access or "unknown", "source_time": source_time,
            "fields": {"description": [subject or ""], "link": [link or ""]}}


def bases(versions):
    return {" ".join(v.split()[:2]) for v in versions}


def signature(matcher):
    data = [MATCHER_VERSION, matcher.com, matcher.celex, sorted(matcher.titles), sorted(matcher.terms),
            sorted(matcher.bodies), sorted(matcher.codes)]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def build_matchers(batch, studies, known, prior):
    matchers = []
    for case, study in studies.items():
        codes = {code for key in known[case] for code in
                 prior["version"].get(key, {}).get("register_subject_codes", [])}
        title = prior["case"].get(case, {}).get("title", "")
        for kind, key, _, data in batch.facts:
            if kind == "case" and key == case and data.get("title"):
                title = data["title"]
        matchers.append(feeds.Matcher.build(case, study, known[case], title, codes))
    return matchers


def sweep_rows():
    value = os.environ.get("MONITOR_RSS_SWEEP_ROWS", "")
    return max(1000, int(value)) if value.isdigit() else SWEEP_ROWS


def load_state(db):
    """The previous run's projection state from the working copy, or None."""
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"rss_cursor", "rss_case", "rss_tracked"} <= names:
        return None
    cursor = db.execute("SELECT snapshot,xmax FROM rss_cursor WHERE id=1").fetchone()
    if not cursor:
        return None
    cases = {case: {"signature": sig, "versions": set(json.loads(versions)),
                    "sweep": json.loads(sweep) if sweep else None}
             for case, sig, versions, sweep in db.execute("SELECT case_id,signature,versions,sweep FROM rss_case")}
    return {"snapshot": cursor[0], "xmax": int(cursor[1]), "cases": cases,
            "tracked": {v for (v,) in db.execute("SELECT version FROM rss_tracked")}}


def position(sweep):
    """Where a case's review stands, comparable across cases: (phase, first seen)."""
    after = sweep.get("after")
    return sweep["phase"], datetime.fromisoformat(after) if after else datetime.min.replace(tzinfo=UTC)


@dataclass
class ArchiveProgress:
    """What ArchiveProgress.save writes to the working copy after a successful projection."""

    snapshot: str | None
    xmax: int | None
    observed: str
    cases: dict = field(default_factory=dict)  # case -> (signature, versions, sweep or None)
    tracked: set = field(default_factory=set)

    def save(self, db):
        for statement in STATE_TABLES:
            db.execute(statement)
        if self.snapshot is None:
            # The database has no change marker: the next run reads the whole archive again.
            db.execute("DELETE FROM rss_cursor")
            return
        db.execute("INSERT OR REPLACE INTO rss_cursor VALUES (1,?,?,?)", (self.snapshot, str(self.xmax), self.observed))
        old = dict(db.execute("SELECT case_id,signature||' '||versions||' '||coalesce(sweep,'') FROM rss_case"))
        db.executemany("DELETE FROM rss_case WHERE case_id=?", [(c,) for c in old if c not in self.cases])
        rows = [(case, sig, json.dumps(sorted(versions)), json.dumps(sweep, sort_keys=True) if sweep else None)
                for case, (sig, versions, sweep) in sorted(self.cases.items())]
        db.executemany("INSERT OR REPLACE INTO rss_case VALUES (?,?,?,?)",
                       [r for r in rows if old.get(r[0]) != f"{r[1]} {r[2]} {r[3] or ''}"])
        stored = {v for (v,) in db.execute("SELECT version FROM rss_tracked")}
        db.executemany("DELETE FROM rss_tracked WHERE version=?", [(v,) for v in sorted(stored - self.tracked)])
        db.executemany("INSERT INTO rss_tracked VALUES (?)", [(v,) for v in sorted(self.tracked - stored)])


class Projection:
    """Rows read in one run, matched against every case."""

    def __init__(self, matchers, prior_versions):
        self.matchers = matchers
        self.prior = prior_versions
        self.rows = {}  # (kind, first seen, channel, guid) -> (row, matches)
        self.matched = set()
        self.read = Counter()

    def consider(self, phase, kind, channel, guid, first_seen, row):
        self.read[phase] += 1
        key = (kind, first_seen, channel, guid)
        if key in self.rows:
            return
        matches = {m.case: evidence for m in self.matchers if (evidence := m.match(row))}
        if matches:
            self.matched.add(row["version"])
        # Items of a document that becomes tracked later in the run are read again by number.
        if matches or (kind == APPEARANCE and (row["version"] in self.prior or row["version"] in self.matched)):
            self.rows[key] = (row, matches)

    def read_full(self, conn, phase, where="", params=None, name="rss_full"):
        with conn.cursor(name=name) as cur:
            cur.itersize = 2000
            cur.execute(FULL_ITEMS + (" WHERE " + where if where else ""), params)
            for channel, guid, first_seen, row in cur:
                self.consider(phase, APPEARANCE, channel, guid, first_seen, row)

    def read_compact(self, conn, phase, where="", params=None, name="rss_compact"):
        with conn.cursor(name=name) as cur:
            cur.itersize = 2000
            cur.execute(COMPACT_ITEMS + (" AND " + where if where else ""), params)
            for channel, guid, first_seen, *values in cur:
                self.consider(phase, INDEX, channel, guid, first_seen, compact_row(guid, *values))

    def read_pairs(self, conn, phase, pairs):
        if not pairs:
            return
        params = {"channels": [c for c, _ in pairs], "guids": [g for _, g in pairs]}
        self.read_full(conn, phase, f"(a.channel,a.guid) IN {PAIRS}", params, name="rss_pairs_full")
        self.read_compact(conn, phase, f"(i.channel,i.guid) IN {PAIRS}", params, name="rss_pairs_compact")

    def project(self, batch, tracked):
        hits, projected = Counter(), 0
        for (kind, first_seen, channel, guid), (row, matches) in sorted(self.rows.items(), key=lambda r: r[0]):
            if kind == INDEX and (not matches or channel not in feeds.CHANNELS):
                continue
            if kind == APPEARANCE and not matches and row["version"] not in tracked:
                continue
            feeds.project(batch, channel, first_seen.isoformat(), row, matches)
            hits.update(matches.keys())
            projected += 1
        return hits, projected


def has_column(conn, table, column):
    return conn.execute(
        """SELECT EXISTS (SELECT FROM pg_attribute WHERE attrelid=to_regclass(%s) AND attname=%s AND NOT attisdropped)""",
        (table, column),
    ).fetchone()[0]


def item_pairs(conn, versions=(), base_keys=(), indexed=True):
    """Channel and GUID of every retained item with one of the document numbers or base documents."""
    if not versions and not base_keys:
        return set()
    if indexed:
        query = "SELECT DISTINCT channel,guid FROM monitor.rss_document_index WHERE version_key=ANY(%s)"
        if base_keys:
            # The same expression as the index rss_index_base (20261204000700_rss_change_marker.sql).
            query += " OR split_part(version_key,' ',1)||' '||split_part(version_key,' ',2)=ANY(%s)"
    else:
        query = """SELECT DISTINCT a.channel,a.guid FROM monitor.rss_appearance a JOIN monitor.rss_payload p
                   USING(digest) WHERE p.item->>'version'=ANY(%s)"""
        if base_keys:
            query += " OR p.item->>'base'=ANY(%s)"
    params = (sorted(versions), sorted(base_keys)) if base_keys else (sorted(versions),)
    return set(map(tuple, conn.execute(query, params).fetchall()))


def project_archive(conn, batch, studies, known, prior, db, *, rematch=None, budget=None):
    """Project the retained archive into the batch. Returns the ArchiveProgress to store with it."""
    rematch = os.environ.get("MONITOR_RSS_REMATCH") == "full" if rematch is None else rematch
    budget = sweep_rows() if budget is None else budget
    matchers = build_matchers(batch, studies, known, prior)
    signatures = {m.case: signature(m) for m in matchers}
    state = load_state(db)
    projection = Projection(matchers, set(prior["version"]))
    idle = conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    with conn.transaction():
        if idle:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snapshot, xmax = conn.execute(
            "SELECT pg_current_snapshot()::text, pg_snapshot_xmax(pg_current_snapshot())::text::bigint"
        ).fetchone()
        indexed = conn.execute("SELECT to_regclass('monitor.rss_document_index') IS NOT NULL").fetchone()[0]
        marked = indexed and has_column(conn, "monitor.rss_appearance", "change_xid") and has_column(
            conn, "monitor.rss_document_index", "change_xid")
        reason = ("not_installed" if not marked else "rematch" if rematch else "no_snapshot" if state is None
                  else "snapshot_regression" if xmax < state["xmax"] else None)
        cases, tracked_before = {}, set()
        if reason:
            projection.read_full(conn, "full")
            if indexed:
                projection.read_compact(conn, "full")
            tracked_before = set(prior["version"])  # Every item of these was read above.
            cases = {m.case: (signatures[m.case], m.versions, None) for m in matchers}
        else:
            prev = {"prev": state["snapshot"]}
            projection.read_full(conn, "delta", CHANGED.format("a"), prev, name="rss_delta_full")
            projection.read_compact(conn, "delta", CHANGED.format("i"), prev, name="rss_delta_compact")
            # Rows whose standing changed for a case that keeps its matching signature.
            changed_versions, changed_bases, sweeping = set(), set(), {}
            for m in matchers:
                old = state["cases"].get(m.case)
                if old is None or old["signature"] != signatures[m.case]:
                    # New, reopened or changed: reviewed against the whole archive.
                    sweeping[m.case] = {"phase": APPEARANCE, "after": None, "read": 0,
                                        "started": batch.observed}
                    continue
                changed_versions |= old["versions"] ^ m.versions
                changed_bases |= bases(old["versions"]) ^ bases(m.versions)
                if old["sweep"]:
                    sweeping[m.case] = old["sweep"]
            projection.read_pairs(conn, "targeted", item_pairs(conn, changed_versions, changed_bases))
            if sweeping:
                review(conn, projection, sweeping, budget)
                if any(sweeping.values()):
                    # The rows a review reads in all, for the progress shown in Kildestatus.
                    total = conn.execute(
                        f"""SELECT (SELECT count(*) FROM monitor.rss_appearance)
                                   + (SELECT count(*) FROM ({COMPACT_ITEMS}) i)""").fetchone()[0]
                    sweeping = {case: sweep and {**sweep, "total": total} for case, sweep in sweeping.items()}
            tracked_before = state["tracked"]
            cases = {m.case: (signatures[m.case], m.versions, sweeping.get(m.case)) for m in matchers}
        # Tracked documents: every retained appearance of a document that is tracked now and was not
        # before. A row read here can match a case and make another document tracked.
        done = set(tracked_before)
        while todo := (set(prior["version"]) | projection.matched) - done:
            done |= todo
            projection.read_pairs(conn, "tracked", item_pairs(conn, todo, indexed=indexed))
        tracked = set(prior["version"]) | projection.matched
        hits, projected = projection.project(batch, tracked)
        poll_checks(conn, batch)
    open_reviews = {case: sweep for case, (_, _, sweep) in cases.items() if sweep}
    batch.check(
        "rss", feeds.CHANNELS["en/LD"], "parsed", feed="retained_document_history", matches=dict(hits),
        mode="full" if reason else "incremental", reason=reason, rows_read=dict(projection.read),
        rows_projected=projected, reviews_open=sorted(open_reviews),
    )
    return ArchiveProgress(snapshot if marked else None, xmax if marked else None, batch.observed, cases, tracked)


def review(conn, projection, sweeping, budget):
    """Advance the archive review of the given cases by up to `budget` rows. Every row read is matched
    against every case, so a case whose review stands further ahead also counts as reviewed up to
    where this run stopped."""
    start = min(position(s) for s in sweeping.values())
    phase, after = start
    remaining, reached = budget, start
    while remaining > 0:
        table = "monitor.rss_appearance a" if phase == APPEARANCE else "monitor.rss_document_index i"
        alias = "a" if phase == APPEARANCE else "i"
        only = "" if phase == APPEARANCE else (
            " AND NOT EXISTS (SELECT FROM monitor.rss_appearance x WHERE x.channel=i.channel AND x.guid=i.guid)")
        # Whole first-seen groups (one poll of one channel), so a position is a plain timestamp.
        bound = conn.execute(
            f"""SELECT {alias}.first_seen FROM {table} WHERE {alias}.first_seen > %s{only}
                ORDER BY {alias}.first_seen OFFSET %s LIMIT 1""", (after, remaining - 1),
        ).fetchone()
        before = sum(projection.read.values())
        where = f"{alias}.first_seen > %(after)s" + (f" AND {alias}.first_seen <= %(upper)s" if bound else "")
        params = {"after": after, "upper": bound[0] if bound else None}
        if phase == APPEARANCE:
            projection.read_full(conn, "review", where, params, name="rss_review_full")
        else:
            projection.read_compact(conn, "review", where, params, name="rss_review_compact")
        remaining -= sum(projection.read.values()) - before
        if bound:
            after = bound[0]
            reached = (phase, after)
            continue
        if phase == INDEX:
            reached = None  # The whole archive is reviewed.
            break
        phase, after = INDEX, datetime.min.replace(tzinfo=UTC)
        reached = (phase, after)
    rows = projection.read["review"]
    for case, sweep in list(sweeping.items()):
        if position(sweep) > (reached or (INDEX + 1, start[1])):
            continue  # Further ahead than this run reached.
        if reached is None:
            sweeping[case] = None
        else:
            sweeping[case] = {**sweep, "phase": reached[0], "after": reached[1].isoformat(),
                              "read": sweep.get("read", 0) + rows}


def issue_status(issue):
    """A late poll alone is a warning ('delayed'): the window was read and compared. Anything else,
    also together with a delay, is a gap in the archive ('partial')."""
    return "delayed" if issue and not set(issue.split(",")) - SOFT_ISSUES else "partial"


def poll_checks(conn, batch):
    recent = {ch: (issue, stale) for ch, issue, stale in conn.execute(
        """SELECT DISTINCT ON (channel) channel,issue,observed < now()-%s
           FROM monitor.rss_poll ORDER BY channel,observed DESC""", (POLL_GAP,))}
    for channel, url in feeds.CHANNELS.items():
        issue, stale = recent.get(channel, (None, True))
        if stale:
            batch.check("rss", url, "partial", feed=channel, error=issue or "missing_recent_poll")
        elif issue:
            batch.check("rss", url, issue_status(issue), feed=channel, error=issue)
    # Preserve transient gaps that a successful subsequent poll has already cleared.
    for channel, observed, issue in conn.execute(
        """SELECT channel,observed,issue FROM monitor.rss_poll
           WHERE observed >= now()-interval '24 hours' AND issue IS NOT NULL ORDER BY observed"""
    ):
        batch.check("rss", feeds.CHANNELS[channel], issue_status(issue), feed=channel,
                    observed=observed.isoformat(), error=issue)


def project_history(conn, batch, studies, known, prior):
    """The whole retained archive, read in one run (kept for tools that have no working copy)."""
    import sqlite3

    with closing(sqlite3.connect(":memory:")) as db:
        return project_archive(conn, batch, studies, known, prior, db, rematch=True)


def main():
    if os.environ.get("MONITOR_RSS_ENABLED") != "true":
        print(json.dumps({"status": "disabled"}))
        return 0
    with psycopg.connect(os.environ["MONITOR_DATABASE_URL"], autocommit=True) as conn:
        result = poll(conn)
    print(json.dumps(result, ensure_ascii=False))
    return int(result["status"] == "partial")


if __name__ == "__main__":
    raise SystemExit(main())
