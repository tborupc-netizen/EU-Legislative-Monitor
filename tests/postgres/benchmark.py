"""Read-only measurements on the three actual cases. Emits counts and page references, never page bodies."""

import json
import os
from statistics import median
from time import perf_counter

import psycopg

SEARCHES = [
    ("2023/0156(COD)", "da", "toldmyndighederne"),
    ("2023/0156(COD)", "en", '"customs authorities"'),
    ("2021/0106(COD)", "da", '"kunstig intelligens"'),
    ("2021/0106(COD)", "en", '"artificial intelligence"'),
    ("2026/0265(COD)", "da", '"offentlige udbud"'),
    ("2026/0265(COD)", "en", '"public procurement"'),
]


def measure(conn):
    sizes = dict(
        conn.execute("""
        SELECT relname,pg_total_relation_size(c.oid)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='monitor' AND c.relkind='r'""")
    )
    index_sizes = dict(
        conn.execute("""
        SELECT relname,pg_relation_size(c.oid) FROM pg_class c
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='monitor' AND relname IN ('page_da_fts','page_en_fts','metadata_fts')""")
    )
    result = {
        "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        "monitor_table_bytes_including_indexes": sum(sizes.values()),
        "pages_bytes_including_indexes": sizes["text_page"],
        "gin_bytes": index_sizes,
        "queries": [],
    }
    conn.execute("SET LOCAL ROLE authenticated")
    for case, lang, term in SEARCHES:
        times = []
        for iteration in range(6):
            start = perf_counter()
            rows = conn.execute(
                """SELECT * FROM public.monitor_search(%s,p_case=>%s,p_language=>%s,
                p_limit=>20,p_hits_per_document=>3)""",
                (term, case, lang),
            ).fetchall()
            if iteration:
                times.append(round((perf_counter() - start) * 1000, 2))
        pages = [
            (h["version_id"], h["component"], h["page"])
            for _, _, hits in rows
            for h in hits
            if h["page"]
        ]
        result["queries"].append(
            {
                "case": case,
                "language": lang,
                "query": term,
                "returned_groups": len(rows),
                "hits_in_returned_groups": sum(n for _, n, _ in rows),
                "page_example": next(iter(pages), None),
                "revision_example": next((p for p in pages if "REV" in p[0]), None),
                "median_ms": median(times),
            }
        )
    return result


if __name__ == "__main__":
    with psycopg.connect(os.environ["MONITOR_DATABASE_URL"]) as conn:
        print(json.dumps(measure(conn), ensure_ascii=False, indent=2))
