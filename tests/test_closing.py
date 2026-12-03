"""Which data a closed case takes with it (scripts/backend/closing.py). Synthetic facts; no network."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.backend import closing
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.store import Store

A, B = "2099/0001(COD)", "2099/0002(COD)"
EV = Evidence("tracker", "https://law-tracker.europa.eu/notice/timeline", "x", "Synthetic")
ONLY_A, SHARED, EXTRACT, MEETING_DOC = (reference(f"ST {n} 2099 INIT") for n in (1, 2, 3, 4))
REV = reference("ST 1 2099 REV 1")


class Closing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "s.sqlite")
        self.addCleanup(self.store.db.close)
        b = Batch(observed="2099-01-01T00:00:00+00:00")
        for case in (A, B):
            b.add("case", case, EV, title=case)
        for ref in (ONLY_A, REV, SHARED, EXTRACT, MEETING_DOC):
            b.document(ref, EV, access="public", title=ref.key)
            b.language(ref, "en", EV, "public", url=f"https://example.invalid/{ref.number}/{ref.version}")
        b.relate("case_document", A, ONLY_A.key, EV)
        b.relate("case_document", A, REV.key, EV)
        b.relate("case_document", A, SHARED.key, EV)
        b.relate("case_document", B, SHARED.key, EV)
        # A document of A that is an extract of B's document stays with B's.
        b.relate("case_document", B, EXTRACT.key, EV)
        b.relate("published_extract_of", ONLY_A.key, EXTRACT.key, EV)
        # A's event gives a meeting; B's meeting has a document that only that meeting names.
        b.add("event", "ev:a1", EV, case=A, title="Event")
        b.add("meeting", "event:a1", EV, date="2099-02-01", event="ev:a1", title="A meeting")
        b.relate("case_meeting", A, "event:a1", EV)
        b.add("meeting", "event:shared", EV, date="2099-02-02", event="ev:a1", title="Shared meeting")
        b.relate("case_meeting", A, "event:shared", EV)
        b.relate("case_meeting", B, "event:shared", EV)
        b.relate("meeting_document", "event:a1", MEETING_DOC.key, EV)
        b.add("milestone", "ms:a", EV, case=A, title="Milestone")
        self.store.apply(b)
        with self.store.db:
            self.store.db.execute("INSERT INTO pages VALUES (?,?,?)", (ONLY_A.key + "@en", 1, "text"))
            self.store.db.execute("INSERT INTO indexed VALUES (?,?,?,?,?,?)",
                                  (ONLY_A.key + "@en", "indexed", "u", "h", 1, None))

    def test_only_the_cases_own_entities_are_planned(self):
        p = closing.plan(self.store.view(), [A])
        self.assertEqual(p.cases, {A})
        self.assertEqual(p.version, {REV.key, MEETING_DOC.key})  # ONLY_A is kept: extract of B's document
        self.assertEqual(p.meeting, {"event:a1"})
        self.assertEqual(p.event, {"ev:a1"})
        self.assertEqual(p.milestone, {"ms:a"})
        self.assertEqual(p.detached_meetings, {"event:shared"})
        self.assertEqual(p.language, {REV.key + "@en", MEETING_DOC.key + "@en"})
        view = self.store.view()
        kept = {k for k, r in view["relation"].items() if k not in p.relation}
        self.assertTrue(all(view["relation"][k]["left"] != A for k in kept))
        self.assertEqual(p.bases, {MEETING_DOC.base})  # ST 1/2099 still has ONLY_A

    def test_purge_store_removes_facts_text_and_queue_and_keeps_the_rest(self):
        db = self.store.db
        with db:
            at.schema(db)
            queue = at.Queue()
            for case, url in ((A, "u/a"), (A, "u/shared"), (B, "u/shared")):
                queue.pending[case, url] = at.Pending(case, url, None, "term", discovered="2099-01-01")
            for url in ("u/a", "u/shared"):
                page = at.item(json.loads(json.dumps(ITEM)), url)
                queue.cache[url] = ("2099-01-01", page)
                queue.dirty_cache.add(url)
            at.save_queue(db, queue)
        runs = db.execute("SELECT count(*) FROM runs").fetchone()[0]
        changes = db.execute("SELECT rowid FROM changes ORDER BY rowid").fetchall()
        p = closing.purge_store(self.store, [A])
        view = self.store.view()
        self.assertNotIn(A, view["case"])
        self.assertIn(B, view["case"])
        self.assertNotIn(REV.key, view["version"])
        self.assertIn(ONLY_A.key, view["version"])
        self.assertIn(SHARED.key, view["version"])
        self.assertNotIn("event:a1", view["meeting"])
        self.assertNotIn("event", view["meeting"]["event:shared"])
        self.assertEqual(view["event"], {})
        self.assertEqual(db.execute("SELECT count(*) FROM pages").fetchone()[0], 1)  # ONLY_A's text stays
        self.assertEqual({r[0] for r in db.execute("SELECT item FROM parlament_at_item_cache")}, {"u/shared"})
        self.assertEqual({r[0] for r in db.execute("SELECT case_id FROM parlament_at_pending")}, {B})
        # History and change row ids are untouched.
        self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0], runs)
        self.assertEqual(db.execute("SELECT rowid FROM changes ORDER BY rowid").fetchall(), changes)
        self.assertEqual(p.summary()["cases"], 1)
        # A second purge finds nothing more of the case's own.
        again = closing.purge_store(self.store, [A])
        self.assertEqual((again.version, again.meeting, again.relation), (set(), set(), set()))

    def test_no_closed_cases_is_no_plan(self):
        self.assertFalse(closing.purge_store(self.store, []))


ITEM = {
    "pagetype": "eugeschichtsseite",
    "content": {"zitation": "1/EU XXVIII.GP", "type": "EU-V", "doktyp": "", "base": "RAT|WK 1/99", "gp_code": "XXVIII",
                "title": "Synthetic", "document": {"text": "RAT: WK 1/99"}},
}


if __name__ == "__main__":
    unittest.main()
