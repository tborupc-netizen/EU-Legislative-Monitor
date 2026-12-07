"""Deleting a closed case ("Luk sag") from the collector checkpoint and from PostgreSQL.

A user closes a case with public.monitor_close_case. When nobody else follows it, collection stops at
once and the closure waits in monitor.case_closure. The next production run:

1. ``prepare``: a closure whose case is followed or requested again is cancelled and collection
   resumes; the others are planned.
2. ``purge_store``: the case's own data leaves the restored SQLite working copy before collection.
3. ``purge_database``: inside the import transaction that publishes that copy, the same data leaves
   PostgreSQL and the closure is marked purged. A failure before publication changes nothing.

What belongs to the case: the case, its procedure events and milestones, its relations, and the
documents and meetings that no other case uses. A document or meeting linked to another case, or to a
document or meeting that is kept, stays. The retained RSS archive and the WK lists are shared source
archives and stay. Collection runs, source checks and change rows stay (a check's case reference
becomes empty); the SQLite change table keeps its row ids, which PostgreSQL uses as keys.

Older stored checkpoints (KEEP) still contain the data until they rotate out.
"""

import json
from dataclasses import dataclass, field

from scripts.monitor.store import dump

CASE_RELATIONS = ("case_document", "case_meeting")
SECTIONS = ("case", "event", "milestone", "meeting", "version", "language", "component", "relation")


@dataclass
class Plan:
    cases: set = field(default_factory=set)
    event: set = field(default_factory=set)
    milestone: set = field(default_factory=set)
    meeting: set = field(default_factory=set)
    version: set = field(default_factory=set)
    language: set = field(default_factory=set)
    component: set = field(default_factory=set)
    relation: set = field(default_factory=set)
    bases: set = field(default_factory=set)
    # Kept meetings whose procedure event is deleted lose that reference.
    detached_meetings: set = field(default_factory=set)
    # The view the plan was made from, so a smaller plan can be made if a case is followed again.
    view: dict | None = field(default=None, repr=False)

    def summary(self):
        return {
            "cases": len(self.cases), "documents": len(self.version), "languages": len(self.language),
            "meetings": len(self.meeting), "events": len(self.event), "relations": len(self.relation),
        }

    def __bool__(self):
        return bool(self.cases)


def prepare(conn):
    """Closures to carry out in this run. A closed case that is followed or requested again is
    reopened: its closure is cancelled and collection resumes."""
    planned = []
    rows = conn.execute(
        "SELECT case_id FROM monitor.case_closure WHERE status='pending' ORDER BY case_id FOR UPDATE"
    ).fetchall()
    for (case,) in rows:
        if followed(conn, case):
            reopen(conn, case)
        else:
            planned.append(case)
    return planned


def followed(conn, case):
    return conn.execute(
        """SELECT EXISTS(SELECT FROM public.monitor_watches WHERE case_id=%s)
                  OR EXISTS(SELECT FROM public.monitor_case_requests WHERE case_id=%s AND status<>'cancelled')""",
        (case, case),
    ).fetchone()[0]


def reopen(conn, case):
    conn.execute(
        """UPDATE monitor.case_closure SET status='cancelled',finished_at=now(),
           detail=jsonb_build_object('reason','Sagen følges igen') WHERE case_id=%s AND status='pending'""",
        (case,),
    )
    conn.execute("UPDATE monitor.collection_config SET active=true WHERE case_id=%s", (case,))


def plan(view, cases):
    """The entities of the view that belong only to the closed cases."""
    cases = set(cases)
    p = Plan(cases=set(cases), view=view)
    if not cases:
        return p
    relations = view["relation"]
    others = {r["left"] for r in relations.values() if r["relation"] in CASE_RELATIONS} | set(view["case"])
    others -= cases
    p.event = {k for k, e in view["event"].items() if e.get("case") in cases}
    p.milestone = {k for k, m in view["milestone"].items() if m.get("case") in cases}
    own = {(r["relation"], r["right"]) for r in relations.values()
           if r["relation"] in CASE_RELATIONS and r["left"] in cases}
    shared = {(r["relation"], r["right"]) for r in relations.values()
              if r["relation"] in CASE_RELATIONS and r["left"] in others}
    meetings = {m for kind, m in own if kind == "case_meeting"} - {m for kind, m in shared if kind == "case_meeting"}
    meetings |= {k for k, m in view["meeting"].items() if m.get("event") in p.event} - {
        m for kind, m in shared if kind == "case_meeting"}
    versions = {v for kind, v in own if kind == "case_document"}
    versions |= {r["right"] for r in relations.values()
                 if r["relation"] == "meeting_document" and r["left"] in meetings}
    versions |= {r["right"] for r in relations.values()
                 if r["relation"] == "event_document" and r["left"] in p.event}
    versions -= {v for kind, v in shared if kind == "case_document"}
    versions &= set(view["version"])
    meetings &= set(view["meeting"])
    # A candidate linked to anything that is kept is kept too, until nothing changes.
    ends = [(r["relation"], r["left"], r["right"]) for r in relations.values()
            if r["relation"] not in CASE_RELATIONS]
    while True:
        kept = set()
        for kind, left, right in ends:
            if kind == "meeting_document":
                if left in meetings and right not in versions:
                    kept.add(("meeting", left))
                if right in versions and left not in meetings:
                    kept.add(("version", right))
            elif kind == "event_document":
                if right in versions and left not in p.event:
                    kept.add(("version", right))
            elif kind == "published_extract_of":
                if left in versions and right in view["version"] and right not in versions:
                    kept.add(("version", left))
                if right in versions and left not in versions:
                    kept.add(("version", right))
        if not kept:
            break
        meetings -= {k for t, k in kept if t == "meeting"}
        versions -= {k for t, k in kept if t == "version"}
    p.meeting, p.version = meetings, versions
    p.detached_meetings = {k for k, m in view["meeting"].items()
                           if m.get("event") in p.event and k not in meetings}
    p.language = {k for k, lang in view["language"].items() if lang.get("document") in versions}
    p.component = {k for k, c in view["component"].items() if c.get("parent") in p.language}
    endpoints = {"case": cases, "meeting": meetings, "event": p.event, "version": versions}
    for key, r in relations.items():
        kind = r["relation"]
        left_type = {"case_document": "case", "case_meeting": "case", "meeting_document": "meeting",
                     "event_document": "event"}.get(kind, "version")
        right_type = {"case_meeting": "meeting", "proposes_to_amend": None}.get(kind, "version")
        if r["left"] in endpoints[left_type] or (right_type and r["right"] in endpoints[right_type]):
            p.relation.add(key)
    p.bases = {view["version"][v]["base"] for v in versions}
    p.bases -= {d["base"] for k, d in view["version"].items() if k not in versions}
    return p


def _delete(db, sql, values):
    values = sorted(values)
    for i in range(0, len(values), 500):
        chunk = values[i:i + 500]
        db.execute(sql.format(",".join("?" * len(chunk))), chunk)


def purge_store(store, cases):
    """Remove the closed cases' own data from the SQLite working copy in one transaction."""
    p = plan(store.view(), cases)
    if not p:
        return p
    db = store.db
    # Freed pages are zeroed, so the stored (compressed) checkpoint shrinks. No VACUUM: it could
    # renumber the change table's row ids, which PostgreSQL uses as keys.
    db.execute("PRAGMA secure_delete=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        for kind, keys in (("case", p.cases), ("event", p.event), ("milestone", p.milestone),
                           ("meeting", p.meeting), ("version", p.version), ("language", p.language),
                           ("component", p.component), ("relation", p.relation)):
            _delete(db, f"DELETE FROM facts WHERE kind='{kind}' AND key IN ({{}})", keys)
            if kind in ("version", "language"):
                _delete(db, f"DELETE FROM access_log WHERE kind='{kind}' AND key IN ({{}})", keys)
        for table in ("indexed", "pages", "pdf_attempts"):
            _delete(db, f"DELETE FROM {table} WHERE key IN ({{}})", p.language | p.component)
        _delete(db, "DELETE FROM relation_reviews WHERE relation_key IN ({})", p.relation)
        for row in db.execute("SELECT rowid,data FROM facts WHERE kind='meeting'").fetchall():
            data = json.loads(row["data"])
            if data.get("event") in p.event:
                data.pop("event")
                db.execute("UPDATE facts SET data=? WHERE rowid=?", (dump(data), row["rowid"]))
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "parlament_at_pending" in tables:
            mine = {r[0] for r in db.execute(
                f"SELECT item FROM parlament_at_pending WHERE case_id IN ({','.join('?' * len(p.cases))})",
                sorted(p.cases))}
            aliases = dict(db.execute("SELECT item,target FROM parlament_at_alias").fetchall())
            for table in ("parlament_at_tasks", "parlament_at_pending", "parlament_at_queries"):
                _delete(db, f"DELETE FROM {table} WHERE case_id IN ({{}})", p.cases)
            rest = {r[0] for r in db.execute("SELECT item FROM parlament_at_pending")}
            used = rest | {aliases.get(u, u) for u in rest}
            only = ({aliases.get(u, u) for u in mine} | mine) - used
            _delete(db, "DELETE FROM parlament_at_item_cache WHERE item IN ({})", only)
            _delete(db, "DELETE FROM parlament_at_items WHERE item IN ({})", only)
            _delete(db, "DELETE FROM parlament_at_alias WHERE item IN ({})", only)
        if "register_queries" in tables:
            _delete(db, "DELETE FROM register_queries WHERE case_id IN ({})", p.cases)
        if "rss_case" in tables:
            # A reopened case is reviewed against the RSS archive again, and its removed documents
            # count as new when they become tracked again (scripts/backend/rss_inbox.py).
            _delete(db, "DELETE FROM rss_case WHERE case_id IN ({})", p.cases)
            _delete(db, "DELETE FROM rss_tracked WHERE version IN ({})", p.version)
    return p


def purge_database(conn, p):
    """Delete the plan's entities in PostgreSQL. Call inside the import transaction, after the import,
    so nothing in the published checkpoint refers to them. Returns the purged cases."""
    if not p:
        return []
    cases = sorted(p.cases)
    rows = conn.execute(
        "SELECT case_id FROM monitor.case_closure WHERE case_id=ANY(%s) AND status='pending' FOR UPDATE",
        (cases,),
    ).fetchall()
    purge = {c for (c,) in rows if not followed(conn, c)}
    for case in set(cases) - purge:
        # Followed again during the run: the case stays, and collection resumes. Its data returns
        # with the next collection; until then PostgreSQL keeps what it had.
        reopen(conn, case)
    if not purge:
        return []
    if purge != set(cases):
        # Only the purged cases' own entities; what they shared with a reopened case stays here.
        p = plan(p.view, purge)
        cases = sorted(purge)
    ids = sorted
    relations, versions, languages = ids(p.relation), ids(p.version), ids(p.language)
    meetings, events = ids(p.meeting), ids(p.event)
    run = conn.execute
    run("DELETE FROM monitor.notification_item WHERE case_id=ANY(%s)", (cases,))
    run("DELETE FROM monitor.relation_review WHERE relation_id IN (SELECT relation_id FROM monitor.relation "
        "WHERE relation_id=ANY(%s) OR case_id=ANY(%s) OR meeting_id=ANY(%s) OR event_id=ANY(%s) "
        "OR version_id=ANY(%s) OR related_version=ANY(%s))",
        (relations, cases, meetings, events, versions, versions))
    run("DELETE FROM monitor.source_observation WHERE relation_id IN (SELECT relation_id FROM monitor.relation "
        "WHERE relation_id=ANY(%s) OR case_id=ANY(%s) OR meeting_id=ANY(%s) OR event_id=ANY(%s) "
        "OR version_id=ANY(%s) OR related_version=ANY(%s))",
        (relations, cases, meetings, events, versions, versions))
    run("DELETE FROM monitor.relation WHERE relation_id=ANY(%s) OR case_id=ANY(%s) OR meeting_id=ANY(%s) "
        "OR event_id=ANY(%s) OR version_id=ANY(%s) OR related_version=ANY(%s)",
        (relations, cases, meetings, events, versions, versions))
    for kind, keys in (("case", cases), ("event", events), ("milestone", ids(p.milestone)), ("meeting", meetings),
                       ("version", versions), ("language", languages), ("component", ids(p.component))):
        run("DELETE FROM monitor.source_observation WHERE kind=%s AND entity_key=ANY(%s)", (kind, keys))
    run("DELETE FROM monitor.access_observation WHERE version_id=ANY(%s) OR edition_id=ANY(%s) "
        "OR edition_id IN (SELECT edition_id FROM monitor.edition WHERE version_id=ANY(%s))",
        (versions, languages, versions))
    # Pages go with their file (ON DELETE CASCADE).
    run("DELETE FROM monitor.release_file WHERE edition_id IN (SELECT edition_id FROM monitor.edition "
        "WHERE version_id=ANY(%s))", (versions,))
    # The search table exists only until migration 20261204000400_remove_search.sql is installed.
    if conn.execute("SELECT to_regclass('monitor.search_metadata') IS NOT NULL").fetchone()[0]:
        run("DELETE FROM monitor.search_metadata WHERE version_id=ANY(%s)", (versions,))
    run("DELETE FROM monitor.edition WHERE version_id=ANY(%s)", (versions,))
    run("DELETE FROM monitor.version WHERE version_id=ANY(%s)", (versions,))
    run("DELETE FROM monitor.document d WHERE base_id=ANY(%s) AND NOT EXISTS("
        "SELECT FROM monitor.version v WHERE v.base_id=d.base_id)", (ids(p.bases),))
    run("UPDATE monitor.meeting SET event_id=NULL WHERE event_id=ANY(%s)", (events,))
    run("DELETE FROM monitor.meeting WHERE meeting_id=ANY(%s)", (meetings,))
    run("DELETE FROM monitor.milestone WHERE case_id=ANY(%s)", (cases,))
    run("DELETE FROM monitor.procedure_event WHERE case_id=ANY(%s)", (cases,))
    run("UPDATE monitor.source_check SET case_id=NULL WHERE case_id=ANY(%s)", (cases,))
    jobs = [r[0] for r in run("SELECT identifier FROM monitor.case_request_job WHERE case_id=ANY(%s)",
                              (cases,)).fetchall()]
    run("DELETE FROM public.monitor_case_requests WHERE identifier=ANY(%s) OR case_id=ANY(%s)", (jobs, cases))
    run("DELETE FROM monitor.case_request_job WHERE identifier=ANY(%s)", (jobs,))
    for table in ("collection_queue", "case_activation", "case_identifier", "collection_config"):
        if run("SELECT to_regclass(%s) IS NOT NULL", (f"monitor.{table}",)).fetchone()[0]:
            run(f"DELETE FROM monitor.{table} WHERE case_id=ANY(%s)", (cases,))
    run("DELETE FROM monitor.legislative_case WHERE case_id=ANY(%s)", (cases,))
    run(
        "UPDATE monitor.case_closure SET status='purged',finished_at=now(),detail=%s::jsonb WHERE case_id=ANY(%s)",
        (json.dumps(p.summary()), cases),
    )
    return cases
