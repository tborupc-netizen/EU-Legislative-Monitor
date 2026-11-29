"""A feed window is an observation of every row, independent of relevance to any case."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .access import instant


def schema(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS feed_windows (
        feed TEXT, observed TEXT, count INTEGER NOT NULL, valid INTEGER NOT NULL,
        PRIMARY KEY(feed,observed));
      CREATE TABLE IF NOT EXISTS feed_members (
        feed TEXT, observed TEXT, position INTEGER, guid TEXT, base TEXT, version TEXT,
        access TEXT, source_updated TEXT, PRIMARY KEY(feed,observed,position));
      CREATE TABLE IF NOT EXISTS feed_samples (
        run INTEGER,feed TEXT,observed TEXT,PRIMARY KEY(run,feed));
      CREATE INDEX IF NOT EXISTS feed_guid ON feed_members(feed,guid,observed);
      CREATE INDEX IF NOT EXISTS feed_version ON feed_members(feed,version,observed);
    """)


def save(db, feed, observed, entries):
    observed = instant(observed)
    unique = {e[0] for e in entries}
    valid = bool(entries and "" not in unique and len(unique) == len(entries))
    cursor = db.execute(
        "INSERT OR IGNORE INTO feed_windows VALUES (?,?,?,?)", (feed, observed, len(entries), valid)
    )
    if cursor.rowcount:
        db.executemany(
            "INSERT INTO feed_members VALUES (?,?,?,?,?,?,?,?)",
            ((feed, observed, i, *entry) for i, entry in enumerate(entries)),
        )


def record(db, feed, observed, entries):
    save(db, feed, observed, entries)
    return window(db, feed, instant(observed))


def window(db, feed, observed):
    current = db.execute(
        "SELECT * FROM feed_windows WHERE feed=? AND observed=?", (feed, observed)
    ).fetchone()
    previous = db.execute(
        """SELECT max(observed) FROM feed_windows
        WHERE feed=? AND valid AND observed<?""",
        (feed, observed),
    ).fetchone()[0]

    def rows(when):
        return db.execute(
            "SELECT * FROM feed_members WHERE feed=? AND observed=? ORDER BY position", (feed, when)
        ).fetchall()

    now, prior = rows(observed), rows(previous)
    guids = {r["guid"] for r in now if r["guid"]}
    previous_guids = {r["guid"] for r in prior}
    overlap = len(guids & previous_guids) if previous else None
    history = db.execute(
        """SELECT guid,min(observed),max(observed) FROM feed_members
                            WHERE feed=? AND guid<>'' AND observed<=? GROUP BY guid""",
        (feed, observed),
    ).fetchall()
    # Prior valid windows are the baseline for introductions and disclosure transitions.
    old = db.execute(
        """SELECT m.base,m.version,m.access FROM feed_members m JOIN feed_windows w
       USING(feed,observed) WHERE feed=? AND observed<? AND w.valid ORDER BY observed,position""",
        (feed, observed),
    )
    bases, versions, statuses = set(), set(), {}
    for row in old:
        if row["version"]:
            bases.add(row["base"])
            versions.add(row["version"])
            if row["access"] != "unknown":
                statuses[row["version"]] = row["access"]
    changes = sorted(
        {
            (r["version"], statuses[r["version"]], r["access"])
            for r in now
            if r["version"] in statuses and r["access"] not in ("unknown", statuses[r["version"]])
        }
    )
    versions_seen = db.execute(
        """SELECT version,min(observed),max(observed) FROM feed_members
                            WHERE feed=? AND version<>'' AND observed<=? GROUP BY version""",
        (feed, observed),
    ).fetchall()
    issues = []
    missing_days = []
    if previous:
        zone = ZoneInfo("Europe/Copenhagen")
        day = datetime.fromisoformat(previous).astimezone(zone).date() + timedelta(days=1)
        today = datetime.fromisoformat(observed).astimezone(zone).date()
        while day < today:
            if day.weekday() < 5:
                missing_days.append(day.isoformat())
            day += timedelta(days=1)
        if missing_days:
            issues.append("missed_weekday_observation")
    if not current["valid"]:
        issues.append("empty_feed" if not now else "missing_or_duplicate_guid")
    if overlap == 0:
        issues.append("no_overlap")
    current_versions = {m["version"] for m in now}
    return {
        "feed": feed,
        "observed": observed,
        "previous": previous,
        "entries": current["count"],
        "unique_guids": len(guids),
        "overlap": overlap,
        "new_to_window": sorted(guids - previous_guids),
        "new_bases": sorted({r["base"] for r in now if r["base"]} - bases),
        "new_versions": sorted({r["version"] for r in now if r["version"]} - versions),
        "access_changes": changes,
        "missed_weekdays": missing_days,
        "version_observations": {r[0]: [r[1], r[2]] for r in versions_seen if r[0] in current_versions},
        "unparsed_versions": sum(not r["version"] for r in now),
        "access_counts": dict(Counter(r["access"] for r in now)),
        "issues": issues,
        "members": [
            {k: r[k] for k in ("guid", "base", "version", "access", "source_updated")} for r in now
        ],
        "guid_observations": {r[0]: [r[1], r[2]] for r in history if r[0] in guids},
    }


def across_feeds(db, run, windows=()):
    """Match disclosure by version even when its GUID or its publishing feed changes."""
    db.executemany(
        "INSERT OR IGNORE INTO feed_samples VALUES (?,?,?)",
        [(run, w["feed"], w["observed"]) for w in windows],
    )

    def states(sample):
        result = defaultdict(set)
        for row in db.execute(
            """SELECT DISTINCT m.version,m.access FROM feed_samples s
            JOIN feed_windows w USING(feed,observed) JOIN feed_members m USING(feed,observed)
            WHERE run=? AND w.valid AND m.version<>'' AND m.access<>'unknown'""",
            (sample,),
        ):
            result[row[0]].add(row[1])
        return result

    previous = db.execute(
        """SELECT max(run) FROM (SELECT run FROM feed_samples s
          JOIN feed_windows w USING(feed,observed) WHERE run<? AND w.valid GROUP BY run
          HAVING count(DISTINCT feed)=2)""",
        (run,),
    ).fetchone()[0]
    old, current = states(previous), states(run)
    return {
        "previous_run": previous,
        "changes": [
            (v, next(iter(old[v])), next(iter(current[v])))
            for v in sorted(old.keys() & current.keys())
            if len(old[v]) == len(current[v]) == 1 and old[v] != current[v]
        ],
        "conflicts": {v: sorted(values) for v, values in current.items() if len(values) > 1},
    }
