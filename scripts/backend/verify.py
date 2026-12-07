"""Compare whole row sets, including page content, without exporting excerpts or private data."""

import hashlib
import json
from datetime import date, datetime

from scripts.monitor.access import files, instant
from scripts.monitor.pdf import HEADER_CHARS, NOT_NEEDED
from scripts.monitor.report import relations

from .importer import index_states, snapshot


def json_value(value):
    if isinstance(value, datetime):
        return instant(value.isoformat())
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def canonical(value):
    # PostgreSQL JSONB treats -0.0 and 0.0 as the same JSON number.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: canonical(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [canonical(v) for v in value]
    return value


def fingerprint(rows):
    hashes = []
    for row in rows:
        data = json.dumps(
            canonical(tuple(row)),
            default=json_value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        hashes.append(hashlib.sha256(data.encode()).digest())
    return {"rows": len(hashes), "sha256": hashlib.sha256(b"".join(sorted(hashes))).hexdigest()}


def verify_checkpoint(conn, path):
    checks = {}
    with snapshot(path) as (state, digest), conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock_shared(7226030156)")
        db = state.db
        v = state.view()

        def check(name, expected, query):
            left = fingerprint(expected)
            with conn.cursor(name="verify_" + name) as cursor:
                cursor.execute(query)
                right = fingerprint(cursor)
            checks[name] = {"sqlite": left, "postgres": right, "equal": left == right}

        expected_ids = set()
        for case, r in v["case"].items():
            for scheme, col in (("CELEX", "celex"), ("COM", "commission_reference")):
                if r.get(col):
                    expected_ids.add((case, scheme, r[col]))
            expected_ids.update((case, "URI", alias) for alias in r.get("aliases", []))
        check(
            "case_identifiers",
            expected_ids,
            "SELECT case_id,scheme,identifier FROM monitor.case_identifier WHERE scheme<>'procedure'",
        )
        check(
            "versions",
            ((k, r["base"], r["version"], r["access"]) for k, r in v["version"].items()),
            "SELECT version_id,base_id,version_label,access FROM monitor.version",
        )
        check(
            "editions",
            ((k, r["document"], r["language"], r["access"]) for k, r in v["language"].items()),
            "SELECT edition_id,version_id,language,access FROM monitor.edition",
        )
        check(
            "meetings",
            ((k, r.get("date") or None) for k, r in v["meeting"].items()),
            "SELECT meeting_id,meeting_date FROM monitor.meeting",
        )
        check(
            "relations",
            ((k, r.get("automatic_confidence", r["confidence"])) for k, r in v["relation"].items()),
            "SELECT relation_id,automatic_confidence FROM monitor.relation",
        )
        check(
            "reviews",
            (
                (k, instant(t), d, who, why)
                for k, t, d, who, why in db.execute("SELECT * FROM relation_reviews")
            ),
            "SELECT relation_id,observed,decision,reviewer,reason FROM monitor.relation_review",
        )
        check(
            "evidence",
            (
                (k, key, source, url, loc, basis, instant(t), json.loads(payload))
                for k, key, source, url, loc, basis, t, payload in db.execute("SELECT * FROM facts")
            ),
            """SELECT kind,entity_key,source,url,locator,basis,observed,payload FROM monitor.source_observation o
                 WHERE NOT EXISTS(SELECT FROM monitor.source_observation newer WHERE
                 (o.kind,o.entity_key,o.source,o.url,o.locator)=(newer.kind,newer.entity_key,newer.source,newer.url,newer.locator)
                 AND newer.observed>o.observed)""",
        )
        check(
            "disclosures",
            (
                (k, key, s, u, loc, b, instant(t), a, f, r, bool(strong))
                for k, key, s, u, loc, b, t, a, f, r, strong in db.execute("SELECT * FROM access_log")
            ),
            """SELECT case when edition_id is null then 'version' else 'language' end, coalesce(edition_id,version_id),
                 source,url,locator,basis,observed,access,file_url,release_kind,strong FROM monitor.access_observation""",
        )
        check(
            "feed_windows",
            (
                (f, instant(t), n, bool(valid))
                for f, t, n, valid in db.execute("SELECT * FROM feed_windows")
            ),
            "SELECT feed,observed,entry_count,valid FROM monitor.feed_window",
        )
        check(
            "feed_members",
            (
                (f, instant(t), pos, g, b, doc, a, sd)
                for f, t, pos, g, b, doc, a, sd in db.execute("SELECT * FROM feed_members")
            ),
            "SELECT feed,observed,position,guid,base_key,version_key,access,source_updated FROM monitor.feed_member",
        )
        check(
            "feed_samples",
            ((n, f, instant(t)) for n, f, t in db.execute("SELECT * FROM feed_samples")),
            "SELECT run_id,feed,observed FROM monitor.feed_sample",
        )
        check(
            "runs",
            ((n, instant(t)) for n, t in db.execute("SELECT id,observed FROM runs")),
            "SELECT run_id,observed FROM monitor.collection_run",
        )
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='measurements'").fetchone():
            check(
                "measurements",
                (
                    (n, t, bool(c), json.loads(raw))
                    for n, t, c, raw in db.execute(
                        "SELECT run,local_day,complete,summary FROM measurements"
                    )
                ),
                "SELECT run_id,measurement_day,complete,summary FROM monitor.collection_run WHERE measurement_day IS NOT NULL",
            )
        check(
            "source_checks",
            (
                (n, i, c)
                for n, raw in db.execute("SELECT id,checks FROM runs")
                for i, c in enumerate(json.loads(raw))
            ),
            "SELECT run_id,position,detail FROM monitor.source_check",
        )
        check(
            "changes",
            (
                (i, n, t, k, json.loads(a), json.loads(b))
                for i, n, t, k, a, b in db.execute("SELECT rowid,* FROM changes")
            ),
            "SELECT source_row,run_id,event_type,subject_key,old_value,new_value FROM monitor.change_event",
        )
        check(
            "events",
            ((k, r["case"], r.get("date") or None, r.get("event_type")) for k, r in v["event"].items()),
            "SELECT event_id,case_id,event_date,event_type FROM monitor.procedure_event",
        )
        available = files(v)
        idx = {r["key"]: r for r in db.execute("SELECT * FROM indexed")}
        published = {
            k: r for k, r in available.items() if r.get("url") and k in idx and idx[k]["url"] == r["url"]
        }
        attempts = {r["key"]: r for r in db.execute("SELECT * FROM pdf_attempts")}
        check(
            "releases",
            (
                (
                    k,
                    r.get("parent", k),
                    r["language"],
                    r.get("part")
                    or (r["url"].rsplit("/", 1)[-1] if "/resource/cellar/" in r["url"] else "main"),
                    r["url"],
                    r["release"],
                    instant(r["release_epoch"]) if r.get("release_epoch") else None,
                    instant(attempts[k]["attempted"]) if k in attempts else None,
                    attempts[k]["attempts"] if k in attempts else 0,
                )
                for k, r in available.items()
                if r.get("url")
            ),
            "SELECT file_id,edition_id,language,component,url,release_kind,release_epoch,last_attempt,attempts FROM monitor.release_file WHERE active",
        )
        # A Danish copy that was not downloaded has no file data; a database without the
        # header-processing migration shows it as pending (scripts.backend.importer.index_states).
        skip_known = NOT_NEEDED in index_states(conn)
        check(
            "indexed_files",
            (
                (k, r["language"], r["url"], idx[k]["status"], idx[k]["sha256"], idx[k]["bytes"])
                if idx[k]["status"] != NOT_NEEDED
                else (k, r["language"], r["url"], NOT_NEEDED, None, None)
                for k, r in published.items()
                if skip_known or idx[k]["status"] != NOT_NEEDED
            ),
            "SELECT file_id,language,url,index_status,sha256,byte_count FROM monitor.release_file WHERE active AND index_status<>'pending'",
        )
        # Only the document header is published (scripts.backend.importer.import_text).
        check(
            "pages",
            (
                (k, n, t[:HEADER_CHARS])
                for k, n, t in db.execute("SELECT key,page,text FROM pages WHERE page=1")
                if k in published
            ),
            "SELECT file_id,page_no,body FROM monitor.text_page",
        )
        case_meetings = {(r["left"], r["right"]) for r in relations(v, "case_meeting")}
        attached = {
            (c, r["right"]) for c, m in case_meetings for r in relations(v, "meeting_document", m)
        }
        documents = {(r["left"], r["right"]) for r in relations(v, "case_document")}
        check(
            "without_meeting",
            documents - attached,
            "SELECT case_id,version_id FROM public.monitor_unlinked_versions",
        )
    return {"digest": digest, "equal": all(c["equal"] for c in checks.values()), "checks": checks}
