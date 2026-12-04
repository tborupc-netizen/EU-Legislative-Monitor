"""Remove text beyond the document header from the collector's SQLite working copy.

Since December 2026 the collector keeps only the document header of each public file: the first page,
at most HEADER_CHARS characters (scripts/monitor/pdf.py). Checkpoints from before kept every page. The
production run calls clean_file() on the restored working copy before it collects anything, so the
cleanup is published together with the run's other changes, or not at all:

- Idempotent: a working copy without such text is left exactly as it is (not even rewritten).
- Resumable: the deletion is one transaction. An interrupted run publishes nothing, and the next run
  starts again from the last published checkpoint.
- The file status (status, SHA-256, size, attempts) is kept, so no file is downloaded again, and the
  withdrawal mechanism keeps working on what is left.
- Freed pages are zeroed (secure_delete), so the removed text does not stay in the stored, compressed
  checkpoint. A free list of 1 MiB or more is then compacted with VACUUM INTO a new file, which replaces the
  working copy only after a check that the row ids of the change log (PostgreSQL keys
  monitor.change_event by them), every table's row count, the user version and the integrity are
  unchanged. Otherwise the zeroed, uncompacted working copy is kept.
"""

import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from scripts.monitor.pdf import HEADER_CHARS

# Compact after a deletion that leaves at least 1 MiB free. A smaller free list is left to SQLite, which
# reuses it. (A 2-year synthetic archive freed about a fifth of its file; it is compacted as well.)
COMPACT_MIN_BYTES = 1024**2


def clean(db):
    """Delete pages after the first and shorten longer first pages, in one transaction."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pages'").fetchone():
        return {"pages_removed": 0, "headers_shortened": 0, "text_bytes_removed": 0}
    before = db.execute("SELECT coalesce(sum(length(CAST(text AS BLOB))),0) FROM pages").fetchone()[0]
    found = db.execute(
        "SELECT count(*) FROM pages WHERE page>1 OR (page=1 AND length(text)>?)", (HEADER_CHARS,)
    ).fetchone()[0]
    if not found:
        return {"pages_removed": 0, "headers_shortened": 0, "text_bytes_removed": 0}
    db.execute("PRAGMA secure_delete=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        removed = db.execute("DELETE FROM pages WHERE page>1").rowcount
        shortened = db.execute(
            "UPDATE pages SET text=substr(text,1,?) WHERE page=1 AND length(text)>?", (HEADER_CHARS, HEADER_CHARS)
        ).rowcount
    after = db.execute("SELECT coalesce(sum(length(CAST(text AS BLOB))),0) FROM pages").fetchone()[0]
    return {"pages_removed": removed, "headers_shortened": shortened, "text_bytes_removed": before - after}


def fingerprint(db):
    """What a compaction must not change: the change log with its row ids, each table's row count,
    the user version."""
    log = hashlib.sha256()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='changes'").fetchone():
        for row in db.execute("SELECT rowid,* FROM changes ORDER BY rowid"):
            log.update(repr(tuple(row)).encode())
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    counts = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
    return log.hexdigest(), counts, db.execute("PRAGMA user_version").fetchone()[0]


def compact(path):
    """Replace the file with a compacted copy if the copy is verified, else keep it. Returns a status."""
    path = Path(path)
    tmp = path.with_name(path.name + ".compact")
    tmp.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(path)) as db:
            expected = fingerprint(db)
            db.execute("VACUUM INTO ?", (str(tmp),))
        with closing(sqlite3.connect(tmp)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return "kept: integrity check of the compacted copy failed"
            if fingerprint(db) != expected:
                return "kept: the compacted copy would change row ids or row counts"
        os.replace(tmp, path)
        return "compacted"
    finally:
        tmp.unlink(missing_ok=True)


def clean_file(path):
    """Clean the working copy at path; compact it after a large deletion. Returns a summary."""
    path = Path(path)
    with closing(sqlite3.connect(path, timeout=30)) as db:
        result = clean(db)
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0] * page_size
        total = db.execute("PRAGMA page_count").fetchone()[0] * page_size
    result["bytes_before"] = total
    if result["pages_removed"] or result["headers_shortened"]:
        if free >= COMPACT_MIN_BYTES:
            result["compaction"] = compact(path)
        else:
            result["compaction"] = "not needed"
    result["bytes_after"] = path.stat().st_size
    return result
