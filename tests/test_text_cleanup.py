"""Removal of text beyond the document header from a SQLite working copy (scripts/backend/text_cleanup.py)."""

import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_monitor import PDF, PROOF, REF, seed

from scripts.backend import text_cleanup
from scripts.monitor.model import Batch, reference
from scripts.monitor.pdf import HEADER_CHARS, Extraction
from scripts.monitor.store import Store

MARKER = "Confidential later page marker"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class TextCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.sqlite"
        store = Store(self.path)
        b = seed(Batch(observed="2026-11-01T10:00:00+00:00"))
        b.language(REF, "en", PROOF, "public", url=PDF)
        store.apply(b)
        pages = ["Subject: header " + "h" * 5000] + [f"{MARKER} {n} " + "x" * 3000 for n in range(400)]
        store.save_text(REF.key + "@en", PDF, Extraction("indexed", 123, "a" * 64, pages))
        # Several runs with new documents, so the change log has row ids that a compaction must keep.
        for day in range(2, 6):
            store.apply(seed(Batch(observed=f"2026-11-0{day}T10:00:00+00:00"), ref=reference(f"ST {day} 2026 INIT")))
        assert store.db.execute("SELECT count(*) FROM changes").fetchone()[0] >= 4
        self.changes = store.db.execute("SELECT rowid,* FROM changes ORDER BY rowid").fetchall()
        self.status = store.db.execute("SELECT * FROM indexed").fetchall()
        self.attempts = store.db.execute("SELECT * FROM pdf_attempts").fetchall()
        store.db.close()

    def read(self, query):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(query).fetchall()

    def test_removes_text_beyond_the_header_and_keeps_status(self):
        result = text_cleanup.clean_file(self.path)
        self.assertEqual((result["pages_removed"], result["headers_shortened"]), (400, 1))
        self.assertEqual(result["compaction"], "compacted")
        self.assertLess(result["bytes_after"], result["bytes_before"] / 3)
        self.assertEqual(self.read("SELECT key,page,length(text) FROM pages"), [(REF.key + "@en", 1, HEADER_CHARS)])
        # File status and attempts stay, so the file is not downloaded again.
        self.assertEqual(self.read("SELECT * FROM indexed"), [tuple(r) for r in self.status])
        self.assertEqual(self.read("SELECT * FROM pdf_attempts"), [tuple(r) for r in self.attempts])
        # PostgreSQL keys change_event by these row ids.
        self.assertEqual(self.read("SELECT rowid,* FROM changes ORDER BY rowid"), [tuple(r) for r in self.changes])
        self.assertNotIn(MARKER.encode(), self.path.read_bytes())
        self.assertEqual(self.read("PRAGMA integrity_check"), [("ok",)])
        Store(self.path).db.close()

    def test_compacts_when_the_text_was_a_small_share_of_the_file(self):
        # Other data dominates the file (as the RSS history does in a large archive).
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE other_data(value BLOB)")
            db.executemany("INSERT INTO other_data VALUES (?)", ((bytes([n % 251]) * 4000,) for n in range(1500)))
            db.commit()
        result = text_cleanup.clean_file(self.path)
        self.assertLess(result["bytes_before"] - result["bytes_after"], result["bytes_before"] / 4)
        self.assertEqual(result["compaction"], "compacted")
        self.assertGreater(result["bytes_before"] - result["bytes_after"], 1024**2)
        self.assertEqual(self.read("SELECT count(*) FROM other_data"), [(1500,)])
        self.assertEqual(self.read("PRAGMA freelist_count"), [(0,)])

    def test_idempotent_without_rewriting_the_file(self):
        text_cleanup.clean_file(self.path)
        before = digest(self.path)
        again = text_cleanup.clean_file(self.path)
        self.assertEqual((again["pages_removed"], again["headers_shortened"], again["text_bytes_removed"]), (0, 0, 0))
        self.assertNotIn("compaction", again)
        self.assertEqual(digest(self.path), before)

    def test_zeroed_pages_are_kept_when_compaction_would_change_row_ids(self):
        calls = iter([("a", {}, 1), ("b", {}, 1)])
        with patch.object(text_cleanup, "fingerprint", side_effect=lambda db: next(calls)):
            result = text_cleanup.clean_file(self.path)
        self.assertTrue(result["compaction"].startswith("kept"))
        self.assertEqual(result["bytes_after"], result["bytes_before"])
        # The removed text does not stay in the file: its pages were zeroed.
        self.assertNotIn(MARKER.encode(), self.path.read_bytes())
        self.assertFalse(list(Path(self.tmp.name).glob("*.compact")))

    def test_one_transaction(self):
        before = digest(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "CREATE TRIGGER fail BEFORE UPDATE ON pages BEGIN SELECT RAISE(ABORT, 'interrupted'); END"
            )
            db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            text_cleanup.clean_file(self.path)
        self.assertEqual(self.read("SELECT count(*) FROM pages"), [(401,)])
        self.assertNotEqual(digest(self.path), before)  # Only the trigger was added.

    def test_new_working_copy_without_pages(self):
        empty = Path(self.tmp.name) / "empty.sqlite"
        sqlite3.connect(empty).close()
        self.assertEqual(text_cleanup.clean_file(empty)["pages_removed"], 0)


if __name__ == "__main__":
    unittest.main()
