"""Persist bounded Council feed snapshots independently of the production checkpoint."""

import json
import os
from collections import Counter
from datetime import datetime, timedelta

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


def project_history(conn, batch, studies, known, prior):
    matchers = []
    for case, study in studies.items():
        codes = {code for key in known[case] for code in
                 prior["version"].get(key, {}).get("register_subject_codes", [])}
        title = prior["case"].get(case, {}).get("title", "")
        for kind, key, _, data in batch.facts:
            if kind == "case" and key == case and data.get("title"):
                title = data["title"]
        matchers.append(feeds.Matcher.build(case, study, known[case], title, codes))
    hits = Counter()
    tracked = set(prior["version"])
    # A server-side cursor reads a single MVCC snapshot and streams retained observations.
    # A newly configured case can use old unmatched metadata on its first daily collection.
    with conn.transaction(), conn.cursor(name="rss_daily_history") as cur:
        cur.execute("""SELECT a.channel,a.first_seen,p.item FROM monitor.rss_appearance a
                       JOIN monitor.rss_payload p USING(digest)
                       ORDER BY a.first_seen,a.channel,a.guid""")
        for channel, observed, row in cur:
            matches = {m.case: evidence for m in matchers if (evidence := m.match(row))}
            if matches or row["version"] in tracked:
                # A changed entry can withdraw a file even if its subject no longer names the case.
                feeds.project(batch, channel, observed.isoformat(), row, matches)
                tracked.add(row["version"])
                hits.update(matches.keys())
    # Items whose full payload has expired (365 days) remain matchable through the compact index.
    if conn.execute("SELECT to_regclass('monitor.rss_document_index') IS NOT NULL").fetchone()[0]:
        with conn.transaction(), conn.cursor(name="rss_index_history") as cur:
            cur.execute("""SELECT i.channel,i.first_seen,i.guid,i.version_key,i.subject,i.link,i.access,i.source_time
                           FROM monitor.rss_document_index i
                           WHERE NOT EXISTS (SELECT FROM monitor.rss_appearance a
                                             WHERE a.channel=i.channel AND a.guid=i.guid)
                           ORDER BY i.first_seen,i.channel,i.guid""")
            for channel, observed, guid, version, subject, link, access, source_time in cur:
                row = {"guid": guid, "version": version, "base": " ".join(version.split()[:2]),
                       "access": access or "unknown",
                       "source_time": source_time, "fields": {"description": [subject or ""], "link": [link or ""]}}
                matches = {m.case: evidence for m in matchers if (evidence := m.match(row))}
                if matches and channel in feeds.CHANNELS:
                    feeds.project(batch, channel, observed.isoformat(), row, matches)
                    hits.update(matches.keys())
    recent = {ch: (issue, stale) for ch, issue, stale in conn.execute(
        """SELECT DISTINCT ON (channel) channel,issue,observed < now()-%s
           FROM monitor.rss_poll ORDER BY channel,observed DESC""", (POLL_GAP,))}
    for channel, url in feeds.CHANNELS.items():
        issue, stale = recent.get(channel, (None, True))
        if issue or stale:
            batch.check("rss", url, "partial", error=issue or "missing_recent_poll")
    # Preserve transient gaps that a successful subsequent poll has already cleared.
    for channel, observed, issue in conn.execute(
        """SELECT channel,observed,issue FROM monitor.rss_poll
           WHERE observed >= now()-interval '24 hours' AND issue IS NOT NULL ORDER BY observed"""
    ):
        batch.check("rss", feeds.CHANNELS[channel], "partial", feed=channel, observed=observed.isoformat(),
                    error=issue)
    batch.check("rss", feeds.CHANNELS["en/LD"], "parsed", feed="retained_document_history", matches=dict(hits))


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
