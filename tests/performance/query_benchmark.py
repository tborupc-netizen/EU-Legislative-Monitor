"""Time the SQL behind each page as an authenticated user, through RLS, on an imported checkpoint.

The queries mirror the PostgREST requests of the web pages. Run against a disposable database:
  MONITOR_DATABASE_URL=... python tests/performance/query_benchmark.py [--explain NAME]
"""

import argparse
import json
import os
import statistics
import time
import uuid

import psycopg

CASES = ["2021/0106(COD)", "2023/0156(COD)", "2026/0265(COD)"]
ISSUES = ["failed", "partial", "blocked", "download_error", "extract_error"]
QUERIES = {
    "layout.my_cases": ("SELECT case_id,short_title FROM public.monitor_my_cases ORDER BY case_id", ()),
    "overview.my_cases": ("SELECT * FROM public.monitor_my_cases ORDER BY case_id", ()),
    "overview.latest_per_case": ("""SELECT case_id,base_id,version_id,title,subject_label,series,document_date,access
        FROM public.monitor_versions WHERE case_id=%s ORDER BY document_date DESC NULLS LAST,version_id LIMIT 12""",
        (CASES[1],)),
    "overview.meetings": ("""SELECT case_id,meeting_date,body,title,event_id FROM public.monitor_meetings
        WHERE case_id = ANY(%s) AND confidence='confirmed' AND timing='upcoming_or_today' ORDER BY meeting_date LIMIT 30""", (CASES,)),
    "overview.new_events": ("""SELECT case_id,subject_key FROM public.monitor_recent_changes WHERE case_id = ANY(%s)
        AND event_type IN ('new_document','new_version','new_revision','new_addendum','new_corrigendum')
        AND observed >= now() - interval '14 days' LIMIT 2000""", (CASES,)),
    "overview.requests": ("SELECT identifier,status FROM public.monitor_my_requests", ()),
    "case.header": ("SELECT * FROM public.monitor_cases WHERE case_id=%s", (CASES[1],)),
    "case.document_count": ("SELECT count(*) FROM public.monitor_documents WHERE case_id=%s", (CASES[1],)),
    "documents.first_pages_30": ("""SELECT version_id,language,component,body FROM public.monitor_first_pages
        WHERE version_id IN (SELECT version_id FROM public.monitor_versions WHERE case_id=%s ORDER BY version_id LIMIT 30)
        ORDER BY version_id,language,component LIMIT 400""", (CASES[1],)),
    "documents.case_meetings": ("""SELECT meeting_id,meeting_date,body,title,confidence FROM public.monitor_meetings
        WHERE case_id=%s ORDER BY meeting_id LIMIT 400""", (CASES[1],)),
    "documents.versions": ("""SELECT base_id,version_id,version_label,title,series,category,access,document_date,subject_label
        FROM public.monitor_versions WHERE case_id=%s ORDER BY version_id LIMIT 400""", (CASES[1],)),
    "documents.meeting_links": ("""SELECT version_id,meeting_id FROM public.monitor_meeting_documents WHERE case_id=%s
        ORDER BY version_id,meeting_id LIMIT 400""", (CASES[1],)),
    "documents.editions_30": ("""SELECT version_id,language,index_status,component,has_published_file,url,release_kind
        FROM public.monitor_editions WHERE version_id IN (
          SELECT version_id FROM public.monitor_versions WHERE case_id=%s ORDER BY version_id LIMIT 30)
        ORDER BY version_id,language,component LIMIT 400""", (CASES[1],)),
    "meetings.case_confirmed": ("""SELECT meeting_id,meeting_date,title,body,details,meeting_number,event_id,source_url,timing,confidence
        FROM public.monitor_meetings WHERE confidence='confirmed' AND case_id=%s
        ORDER BY meeting_date NULLS LAST,meeting_id LIMIT 1000""", (CASES[1],)),
    "meetings.documents": ("""SELECT meeting_id,base_id,version_id,title FROM public.monitor_meeting_documents
        WHERE case_id=%s ORDER BY version_id LIMIT 2000""", (CASES[1],)),
    "meetings.duplicates": ("SELECT * FROM public.monitor_meeting_duplicates WHERE case_id=%s", (CASES[2],)),
    # Phase 6E: the consolidated meeting blocks and case-filtered editions used by the web app.
    "overview.next_meetings": ("""SELECT case_id,meeting_date,bodies,meeting_evidence FROM public.monitor_next_meetings
        WHERE case_id = ANY(%s)""", (CASES,)),
    "case.next_meeting": ("SELECT meeting_date,bodies,meeting_evidence FROM public.monitor_next_meetings WHERE case_id=%s",
                          (CASES[1],)),
    "documents.block_links": ("""SELECT version_id,block_id FROM public.monitor_meeting_block_documents WHERE case_id=%s
        ORDER BY version_id,block_id LIMIT 400""", (CASES[1],)),
    "documents.blocks": ("""SELECT block_id,meeting_date,bodies,confidence FROM public.monitor_meeting_blocks
        WHERE case_id=%s ORDER BY block_id LIMIT 400""", (CASES[1],)),
    "documents.case_editions": ("""SELECT version_id,language,index_status,component,has_published_file,url,release_kind
        FROM public.monitor_case_editions WHERE case_id=%s ORDER BY version_id,language,component LIMIT 400""", (CASES[1],)),
    "meetings.blocks_all": ("""SELECT block_id,meeting_date,end_date,confidence,timing,meeting_evidence,has_cancelled,bodies
        FROM public.monitor_meeting_blocks WHERE case_id=%s ORDER BY meeting_date NULLS LAST,block_id LIMIT 400""",
                            (CASES[1],)),
    "meetings.block_documents": ("""SELECT block_id,base_id,version_id,version_label,title,access,document_confidence
        FROM public.monitor_meeting_block_documents WHERE case_id=%s ORDER BY block_id,version_id LIMIT 400""",
                                 (CASES[1],)),
    "search.blocks": ("""SELECT block_id,meeting_date,bodies FROM public.monitor_meeting_blocks
        ORDER BY meeting_date DESC NULLS LAST,block_id LIMIT 300""", ()),
    "search.cases": ("SELECT case_id,short_title,title FROM public.monitor_cases ORDER BY case_id LIMIT 1000", ()),
    "search.meetings": ("""SELECT meeting_id,body,title,meeting_date FROM public.monitor_meetings
        ORDER BY meeting_date DESC NULLS LAST LIMIT 300""", ()),
    "search.rpc": ("""SELECT * FROM public.monitor_search('toldmyndighederne',p_case=>%s,p_language=>'da',p_limit=>11,
        p_hits_per_document=>3)""", (CASES[1],)),
    "coverage.case": ("SELECT * FROM public.monitor_source_coverage WHERE case_id=%s ORDER BY source", (CASES[1],)),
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
    p.add_argument("--plans", help="Write EXPLAIN ANALYZE for queries slower than 5 ms to this file")
    args = p.parse_args()
    with psycopg.connect(os.environ["MONITOR_DATABASE_URL"], autocommit=True) as conn:
        uid = uuid.uuid4()
        conn.execute("INSERT INTO auth.users(id,email) VALUES (%s,%s)", (uid, f"bench-{uid.hex[:8]}@example.invalid"))
        try:
            for case in CASES:
                conn.execute("INSERT INTO public.monitor_watches(user_id,case_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (uid, case))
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
                        if r["median_ms"] < 5:
                            continue
                        sql, params = QUERIES[name]
                        f.write(f"== {name} ({r['median_ms']} ms)\n")
                        for line in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params):
                            f.write(line[0] + "\n")
            conn.execute("RESET ROLE")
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
