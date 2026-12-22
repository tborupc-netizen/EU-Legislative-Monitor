"""Time the SQL behind each page as an authenticated user, through RLS, on an imported checkpoint.

The queries mirror the PostgREST requests of the web pages. Run against a disposable database:
  MONITOR_DATABASE_URL=... python tests/performance/query_benchmark.py [--explain NAME]
"""

import argparse
import hashlib
import json
import os
import statistics
import time
import uuid

import psycopg
from psycopg import sql as pgsql

CASE = "2099/0001(COD)"
CASES = [CASE, *[f"2098/{n:04d}(COD)" for n in range(1, 10)]]
QUERIES = {
    "layout.labels": ("SELECT case_id,short_title,label FROM public.monitor_my_cases ORDER BY case_id", ()),
    "overview.my_cases": ("SELECT * FROM public.monitor_my_cases ORDER BY case_id", ()),
    "overview.latest_per_case": ("""SELECT case_id,base_id,version_id,title,subject_label,series,document_date
        FROM public.monitor_versions WHERE case_id=%s ORDER BY document_date DESC NULLS LAST,version_id LIMIT 12""", (CASE,)),
    "overview.next_meetings": ("""SELECT case_id,meeting_date,bodies,meeting_evidence FROM public.monitor_next_meetings
        WHERE case_id = ANY(%s)""", (CASES,)),
    "case.header_full": ("SELECT * FROM public.monitor_cases WHERE case_id=%s", (CASE,)),
    "case.header_projected": ("""SELECT title,short_title,details,last_success,document_count
        FROM public.monitor_cases WHERE case_id=%s""", (CASE,)),
    "case.document_count": ("SELECT count(*) FROM public.monitor_documents WHERE case_id=%s", (CASE,)),
    "case.meeting_count": ("""SELECT count(*) FROM public.monitor_meeting_blocks
        WHERE case_id=%s AND confidence='confirmed'""", (CASE,)),
    "case.next_meeting": ("""SELECT meeting_date,bodies,meeting_evidence FROM public.monitor_next_meetings
        WHERE case_id=%s""", (CASE,)),
    "documents.versions": ("""SELECT base_id,version_id,version_label,title,series,access,document_date,subject_label,markings
        FROM public.monitor_versions WHERE case_id=%s ORDER BY version_id LIMIT 400""", (CASE,)),
    "documents.block_links": ("""SELECT version_id,block_id FROM public.monitor_meeting_block_documents WHERE case_id=%s
        ORDER BY version_id,block_id LIMIT 400""", (CASE,)),
    "documents.edition_page": ("""SELECT version_id,language,index_status,component,has_published_file,url,release_kind
        FROM public.monitor_case_editions WHERE case_id=%s ORDER BY version_id,language,component LIMIT 400""", (CASE,)),
    "documents.published_edition_page": ("""SELECT version_id,language,component,url,release_kind
        FROM public.monitor_case_editions WHERE case_id=%s AND has_published_file
        ORDER BY version_id,language,component LIMIT 400""", (CASE,)),
    "documents.first_page": ("""SELECT version_id,language,component,body FROM public.monitor_case_first_pages
        WHERE case_id=%s ORDER BY version_id,language,component LIMIT 400""", (CASE,)),
    "documents.recent_changes": ("""SELECT subject_key FROM public.monitor_recent_changes WHERE case_id=%s
        AND event_type IN ('new_document','new_version','new_revision','new_addendum','new_corrigendum')
        AND observed >= now() - interval '14 days' ORDER BY source_row LIMIT 400""", (CASE,)),
    "meetings.blocks": ("""SELECT block_id,meeting_date,end_date,confidence,timing,meeting_evidence,has_cancelled,bodies
        FROM public.monitor_meeting_blocks WHERE case_id=%s ORDER BY meeting_date NULLS LAST,block_id LIMIT 400""", (CASE,)),
    "meetings.block_documents": ("""SELECT block_id,base_id,version_id,version_label,title,access,document_confidence
        FROM public.monitor_meeting_block_documents WHERE case_id=%s ORDER BY block_id,version_id LIMIT 400""", (CASE,)),
    "coverage.case": ("SELECT * FROM public.monitor_source_coverage WHERE case_id=%s ORDER BY source", (CASE,)),
    "coverage.shared": ("SELECT * FROM public.monitor_source_coverage WHERE case_id IS NULL ORDER BY source", ()),
}


def as_user(conn, uid):
    conn.execute("SET ROLE authenticated")
    conn.execute("SELECT set_config('request.jwt.claims',%s,false)", (json.dumps({"sub": str(uid), "role": "authenticated"}),))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=7)
    p.add_argument("--explain")
    p.add_argument("--output")
    p.add_argument("--snapshot", help="Write stable fingerprints of the authenticated read model")
    p.add_argument("--plans", help="Write EXPLAIN ANALYZE for queries slower than 5 ms to this file")
    args = p.parse_args()
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if psycopg.conninfo.conninfo_to_dict(dsn).get("host") not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Measurements require a local disposable database")
    with psycopg.connect(dsn, autocommit=True) as conn:
        uid = uuid.uuid4()
        conn.execute("INSERT INTO auth.users(id,email) VALUES (%s,%s)", (uid, f"bench-{uid.hex[:8]}@example.invalid"))
        try:
            for case in CASES:
                conn.execute("""INSERT INTO public.monitor_watches(user_id,case_id)
                    SELECT %s,case_id FROM monitor.legislative_case WHERE case_id=%s""", (uid, case))
            as_user(conn, uid)
            results = {}
            for name, (sql, params) in QUERIES.items():
                if args.explain and name != args.explain:
                    continue
                if args.explain:
                    for line in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params):
                        print(line[0])
                    continue
                conn.execute(sql, params).fetchall()  # warm-up
                times = []
                for _ in range(args.runs):
                    t = time.perf_counter()
                    rows = conn.execute(sql, params).fetchall()
                    times.append((time.perf_counter() - t) * 1000)
                results[name] = {"median_ms": round(statistics.median(times), 2), "rows": len(rows)}
            if args.plans:
                with open(args.plans, "w") as f:
                    for name, r in sorted(results.items(), key=lambda kv: -kv[1]["median_ms"]):
                        sql, params = QUERIES[name]
                        f.write(f"== {name} ({r['median_ms']} ms)\n")
                        for line in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params):
                            f.write(line[0] + "\n")
            if args.snapshot:
                snapshot = {}
                for name in ("versions", "documents", "meetings", "meeting_registrations", "meeting_blocks",
                             "meeting_block_documents", "next_meetings", "my_cases", "source_coverage"):
                    query = pgsql.SQL("SELECT to_jsonb(v)::text FROM public.{} v ORDER BY 1").format(
                        pgsql.Identifier("monitor_" + name))
                    digest = hashlib.sha256()
                    count = 0
                    for (row,) in conn.execute(query):
                        digest.update(row.encode() + b"\n")
                        count += 1
                    snapshot[name] = {"rows": count, "sha256": digest.hexdigest()}
                with open(args.snapshot, "w") as f:
                    json.dump(snapshot, f, indent=2)
        finally:
            conn.execute("RESET ROLE")
            conn.execute("DELETE FROM auth.users WHERE id=%s", (uid,))
    if results:
        for name, r in sorted(results.items(), key=lambda kv: -kv[1]["median_ms"]):
            print(f"{r['median_ms']:9.2f} ms  {r['rows']:5d} rows  {name}")
        if args.output:
            with open(args.output, "w") as f:
                json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
