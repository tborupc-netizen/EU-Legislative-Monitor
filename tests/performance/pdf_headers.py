"""PDF processing before and after header-only extraction, on the same public files (storage optimisation).

Reads the PDF URLs that a production run processed from its report (measurement.json: the checks
with source "pdf"), downloads each file once through the collector's own HTTP client and limits,
and converts the same bytes twice: every page (the earlier processing, scripts.monitor.pdf.extract)
and the first page only (extract_header). Files are held in memory and handed to Poppler on stdin;
nothing of a PDF is written to disk, and no text is printed: the output has sizes, page counts,
times and HTTP statuses only.

--state names a checkpoint of the same run (read-only). It gives each URL's file key, so the report
can say which Danish copies the new rotation would not download because the English copy of the
same version and component gives a header with a subject (scripts.monitor.pdf.english_copy).
That number is an estimate for this batch: the new rotation fills the freed places with other files.

  python tests/performance/pdf_headers.py --report measurement.json --state monitor.sqlite
"""

import argparse
import json
import resource
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.monitor.http import Client  # noqa: E402
from scripts.monitor.model import Batch  # noqa: E402
from scripts.monitor.pdf import ACCEPT, english_copy, extract, extract_header, header_subject  # noqa: E402


def timed(function, data):
    start, cpu = monotonic(), resource.getrusage(resource.RUSAGE_CHILDREN)
    result = function(data)
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return result, round(monotonic() - start, 3), round(used.ru_utime + used.ru_stime - cpu.ru_utime - cpu.ru_stime, 3)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report", required=True, type=Path, help="measurement.json of a production run")
    parser.add_argument("--state", type=Path, help="checkpoint of the same run (read-only)")
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text())
    urls = [c["url"] for c in report.get("sources", []) if c.get("source") == "pdf" and c.get("pages")]
    keys, stored_headers = {}, {}
    if args.state:
        with closing(sqlite3.connect(args.state.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            keys = {url: key for key, url in db.execute("SELECT key,url FROM indexed")}
            stored_headers = {key: header_subject(text) for key, text in
                              db.execute("SELECT key,text FROM pages WHERE page=1")}
    batch = Batch()
    client = Client(batch)
    rows, headers = [], {}
    for url in urls:
        try:
            data = client.get("pdf", url, ACCEPT, 16 * 1024**2)
        except ValueError as error:
            rows.append({"url": url, "error": str(error)[:200]})
            continue
        check = batch.checks[-1]
        full, full_s, full_cpu = timed(extract, data)
        head, head_s, head_cpu = timed(extract_header, data)
        key = keys.get(url)
        headers[key] = header_subject(head.pages[0] if head.pages else "")
        rows.append({
            "url": url, "key": key, "http": check.get("http"), "mime": check.get("mime"), "bytes": len(data),
            "all_pages": {"status": full.status, "pages": len(full.pages), "utf8_bytes": sum(len(p.encode()) for p in full.pages),
                          "elapsed_s": full_s, "poppler_cpu_s": full_cpu},
            "first_page": {"status": head.status, "pages": len(head.pages), "utf8_bytes": sum(len(p.encode()) for p in head.pages),
                           "elapsed_s": head_s, "poppler_cpu_s": head_cpu, "subject_found": bool(headers[key])},
        })
        del data
    for row in rows:
        english = english_copy(row.get("key") or "")
        if english:
            subject = headers.get(english) or stored_headers.get(english)
            row["danish_copy_not_needed"] = bool(subject)
    done = [r for r in rows if "bytes" in r]
    skipped = [r for r in done if r.get("danish_copy_not_needed")]

    def total(part, field):
        return round(sum(r[part][field] for r in done), 3)

    summary = {
        "files": len(done), "failed": len(rows) - len(done), "downloaded_bytes": sum(r["bytes"] for r in done),
        "all_pages": {f: total("all_pages", f) for f in ("pages", "utf8_bytes", "elapsed_s", "poppler_cpu_s")},
        "first_page": {f: total("first_page", f) for f in ("pages", "utf8_bytes", "elapsed_s", "poppler_cpu_s")},
        "danish_copies_not_needed": len(skipped),
        "danish_copy_bytes_not_needed": sum(r["bytes"] for r in skipped),
        "requests": [{k: c.get(k) for k in ("url", "status", "http", "mime", "bytes")} for c in batch.checks],
        "observed": batch.observed,
    }
    print(json.dumps({"summary": summary, "files": rows}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
