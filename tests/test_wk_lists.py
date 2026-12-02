"""Phase 6E WK list parsing and collection. Synthetic word boxes in the geometry of the real lists.

The real lists (for example ST 5635/23, ST 11378/21 and ST 12132/24) place the reference on the first,
the last or the middle line of a multi-line subject cell. Inside a cell the lines follow at a constant
leading; between cells the gap is larger. Numbers, subjects and dates below are invented.
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.monitor import report
from scripts.monitor.model import Batch
from scripts.monitor.sources import wk_lists
from scripts.monitor.store import Store
from scripts.monitor.targets import Study

CASE = "2022/0901(COD)"
TITLE = ("Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL on harmonised rules for "
         "synthetic markets (Synthetic Market Act)")


def page(lines, height=842.0):
    """Word boxes for one page from (y, x, text) lines."""
    words = []
    for y, x, text in lines:
        for i, word in enumerate(text.split()):
            words.append((x + 6 * i, y, x + 6 * i + 5, y + 9, word))
    return [height, words]


def header(y=60.0):
    return [(40.0, 56.0, "Subject: List of working papers (WK) distributed in the Working Party on Synthetic"),
            (52.0, 120.0, "Markets in the second semester of 2022"),
            (y, 76.0, "Reference Nr. Creation Date Subject")]


def row(y, number, date, text=""):
    return (y, 56.0, f"WK {number} 2022 INIT {date} {text}".strip())


def text(y, value):
    return (y, 260.0, value)


FOOTER = [(778.0, 56.0, "12001/23 AB/cd 3"), (794.0, 270.0, "TREE.2.B EN")]


class Layouts(unittest.TestCase):
    def subjects(self, pages):
        parsed = wk_lists.parse_words(pages)
        return parsed, {r.ref.key: r.subject for r in parsed.rows}

    def test_bottom_aligned_rows_take_the_lines_above_their_number(self):
        lines = header() + [
            row(80.0, 100, "15/11/2022", "One-line paper"),
            text(92.0, "Synthetic Market Act"),
            row(103.5, 101, "14/11/2022", "- RU non-paper on governance"),
            text(115.5, "Other file: correspondence table for the"),
            row(127.0, 102, "13/11/2022", "recitals"),
            text(139.0, "Synthetic Market Act - XX comments on the 2nd"),
            text(150.5, "compromise proposal (document 12549/22; Arts 30-"),
            row(162.0, 103, "12/11/2022", "85)"),
        ] + FOOTER
        parsed, subjects = self.subjects([page(lines)])
        self.assertEqual(parsed.layout, "bottom")
        self.assertEqual(subjects["WK 101/2022 INIT"], "Synthetic Market Act - RU non-paper on governance")
        self.assertEqual(subjects["WK 102/2022 INIT"], "Other file: correspondence table for the recitals")
        self.assertEqual(subjects["WK 103/2022 INIT"],
                         "Synthetic Market Act - XX comments on the 2nd compromise proposal (document 12549/22; Arts 30- 85)")
        self.assertEqual({r.method for r in parsed.rows}, {"cell"})

    def test_top_aligned_rows_continue_below_and_across_a_page(self):
        first = header() + [
            row(80.0, 200, "28/06/2022", "Presidency flash - meeting of 2"),
            text(91.4, "July 2022"),
            row(103.4, 201, "27/06/2022", "Synthetic Market Act - compromise text"),
            text(114.9, "(Articles 1-7)"),
            text(126.4, "- revised"),
            row(138.4, 202, "26/06/2022", "A paper continued on the next"),
        ] + FOOTER
        second = [text(60.0, "page, with the Synthetic Market Act"), row(72.0, 203, "25/06/2022", "Last row")] + FOOTER
        parsed, subjects = self.subjects([page(first), page(second)])
        self.assertEqual(parsed.layout, "top")
        self.assertEqual(subjects["WK 200/2022 INIT"], "Presidency flash - meeting of 2 July 2022")
        self.assertEqual(subjects["WK 201/2022 INIT"], "Synthetic Market Act - compromise text (Articles 1-7) - revised")
        self.assertEqual(subjects["WK 202/2022 INIT"], "A paper continued on the next page, with the Synthetic Market Act")
        self.assertEqual(subjects["WK 203/2022 INIT"], "Last row")

    def test_centred_rows_split_at_the_cell_padding(self):
        lines = header() + [
            text(80.0, "Comprehensive examination of"),
            text(93.4, "the situation of synthetic markets"),
            (100.2, 56.0, "WK 300 2022 INIT 19/01/2022"),
            text(106.9, "in Europe"),
            text(120.3, "- Presentation"),
            text(137.4, "Synthetic Market Act"),
            (144.1, 56.0, "WK 301 2022 INIT 18/01/2022"),
            text(150.8, "- Joint opinion"),
            text(168.0, "Commission work programme under the"),
            (181.4, 56.0, "WK 302 2022 INIT 17/01/2022 Presidency of the Council"),
            text(194.8, "- Presentation"),
        ] + FOOTER
        parsed, subjects = self.subjects([page(lines)])
        self.assertEqual(parsed.layout, "centre")
        self.assertEqual(subjects["WK 300/2022 INIT"],
                         "Comprehensive examination of the situation of synthetic markets in Europe - Presentation")
        self.assertEqual(subjects["WK 301/2022 INIT"], "Synthetic Market Act - Joint opinion")
        self.assertEqual(subjects["WK 302/2022 INIT"], "Commission work programme under the Presidency of the Council - Presentation")

    def test_versions_and_a_revision_without_number(self):
        lines = header() + [
            (80.0, 56.0, "WK 400 2022 REV 1 ADD 2 10/06/2022 Composite version"),
            (93.3, 56.0, "WK 401 2022 REV 26/10/2022 Revision without its number"),
            (106.6, 56.0, "WK 402 22 COR 1 09/06/2022 Two-digit year"),
        ] + FOOTER
        parsed, subjects = self.subjects([page(lines)])
        self.assertIn("WK 400/2022 REV 1 ADD 2", subjects)
        self.assertIn("WK 402/2022 COR 1", subjects)
        self.assertNotIn("WK 401/2022 REV 26", subjects)
        self.assertEqual(len(parsed.unparsed), 1)

    def test_file_specific_list_and_candidates(self):
        lines = [(30.0, 300.0, "Interinstitutional File:"), (40.0, 300.0, "2022/0901(COD)"),
                 (60.0, 56.0, "Subject: Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND"),
                 (72.0, 160.0, "OF THE COUNCIL on synthetic markets - list of working papers (WK)"),
                 (90.0, 76.0, "Document Identifier Document date Title"),
                 row(110.0, 500, "22/12/2022", "Drafting suggestions")] + FOOTER
        parsed = wk_lists.parse_words([page(lines)])
        self.assertEqual(parsed.files, [CASE])
        self.assertTrue(parsed.file_specific)
        info = {"files": json.dumps(parsed.files), "file_specific": 1, "title": parsed.title}
        stored = [(r.ref.key, r.created, r.subject, r.line, r.page, r.method, r.working_party) for r in parsed.rows]
        [(found, level, basis)] = wk_lists.candidates_for(CASE, info, stored, [], None)
        self.assertEqual((found.ref.key, level), ("WK 500/2022 INIT", "confirmed"))

    def test_evidence_is_the_row_cell_and_never_the_working_party(self):
        lines = header() + [
            text(92.0, "Synthetic Market Act"),
            row(103.5, 101, "14/11/2022", "- RU non-paper"),
            row(116.8, 104, "13/11/2022", "Working Party on Synthetic Markets: flash"),
            row(130.1, 105, "12/11/2022", "Note on [ref. 2022/0901 (COD)]"),
        ] + FOOTER
        parsed = wk_lists.parse_words([page(lines)])
        hits = {r.ref.key: lvl for r, lvl, _ in wk_lists.layout_candidates(parsed, CASE, ["Synthetic Market Act"])}
        self.assertEqual(hits, {"WK 101/2022 INIT": "probable", "WK 105/2022 INIT": "confirmed"})


class Collection(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.dir.name) / "m.sqlite")

    def tearDown(self):
        self.store.db.close()
        self.dir.cleanup()

    def test_discovery_reading_and_matching_with_state(self):
        lines = header() + [text(92.0, "Synthetic Market Act"), row(103.5, 101, "14/11/2022", "- RU non-paper"),
                            row(116.8, 106, "13/11/2022", "Unrelated paper")] + FOOTER
        parsed = wk_lists.parse_words([page(lines)])

        class Client:
            calls = []

            def json(self, source, url, accept):
                self.calls.append(url)
                return {"results": {"bindings": [
                    {"alias": {"value": "http://publications.europa.eu/resource/consil/ST_12001_2023_INIT"},
                     "title": {"value": "List of working papers (WK) distributed in the Working Party on Synthetic Markets"},
                     "date": {"value": "2023-01-20"}}]}}

        reads = []
        original = wk_lists.read_list
        wk_lists.read_list = lambda client, ref: reads.append(ref.key) or ("0" * 64, parsed)
        self.addCleanup(setattr, wk_lists, "read_list", original)
        study = Study(None, [], [])
        batch = Batch(observed="2026-12-02T06:00:00+00:00")
        out = wk_lists.collect(batch, self.store, {CASE: study}, {CASE: TITLE}, Client(), wk_lists.WkSettings())
        self.store.apply(batch, hook=lambda db: wk_lists.save(db, out))
        links = {r["right"]: r["confidence"] for r in report.relations(self.store.view(), "case_document", CASE)}
        # The official short title (Synthetic Market Act) in the row's own cell: probable, never confirmed.
        self.assertEqual(links, {"WK 101/2022 INIT": "probable"})
        version = self.store.view()["version"]["WK 101/2022 INIT"]
        self.assertEqual((version["access"], version["date"]), ("unknown", "2022-11-14"))
        self.assertEqual(reads, ["ST 12001/2023 INIT"])
        # Stored rows are matched again later without reading the list again; a LIMITE list is never read.
        batch = Batch(observed="2026-12-03T06:00:00+00:00")
        out = wk_lists.collect(batch, self.store, {CASE: study}, {CASE: TITLE}, Client(), wk_lists.WkSettings(),
                               at_rows=[("ST 5061/2024 INIT", "List of working papers (WK) Customs", "2024-01-10", "LIMITE")])
        self.store.apply(batch, hook=lambda db: wk_lists.save(db, out))
        self.assertEqual(reads, ["ST 12001/2023 INIT"])
        states = dict(self.store.db.execute("SELECT list_key,state FROM wk_lists").fetchall())
        self.assertEqual(states, {"ST 12001/2023 INIT": "parsed", "ST 5061/2024 INIT": "not_public"})
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM wk_list_rows").fetchone()[0], 2)

    def test_disabled(self):
        batch = Batch()
        out = wk_lists.collect(batch, self.store, {}, {}, None, wk_lists.WkSettings(mode="off"))
        self.assertEqual(out.status, "disabled")
        with self.assertRaises(ValueError):
            wk_lists.WkSettings.from_env({"MONITOR_WK_LISTS": "maybe"})


if __name__ == "__main__":
    unittest.main()
