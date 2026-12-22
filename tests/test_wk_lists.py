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

    def test_references_wrapped_in_the_reference_column(self):
        """Observed 2 December 2026 in ST 12845/24 ("WK 17198" / "2023 INIT"), ST 13642/24 ("WK 2072 2024" /
        "INIT", also across a page) and ST 6555/24 ("WK 14268 2023 REV" / "1")."""
        def cell(k, ref, date, subject, more_ref="", more=""):
            y = 80.0 + 26 * k
            lines = [(y, 56.0, ref), (y, 150.0, date), (y, 218.0, subject)]
            if more_ref:
                lines.append((y + 11.5, 56.0, more_ref))
            if more:
                lines.append((y + 11.5, 218.0, more))
            return lines

        first = [(40.0, 56.0, "Subject: List of working papers (WK) distributed in the Working Party on Synthetic"),
                 (52.0, 120.0, "Markets in the second semester of 2023"), (64.0, 56.0, "Ref. No. Date Subject")]
        first += cell(0, "WK 17198", "21/12/2023", "Synthetic Market Act: chemical provisions", "2023 INIT",
                      "- Presentation by the Commission")
        first += cell(1, "WK 2072 2023", "07/02/2023", "Synthetic Market Act - webinar", "INIT")
        first += cell(2, "WK 14268 2023 REV", "06/11/2023", "Revised AT comments", "1", "on the Synthetic Market Act")
        first += cell(3, "WK 300 2023 ADD 1", "05/11/2023", "Annex", "REV 2", "to the compromise")
        first += cell(4, "WK 2767 2023", "20/02/2023", "Synthetic Market Act - meeting -") + FOOTER
        second = [(60.0, 56.0, "REV 1"), (60.0, 218.0, "Revised discussion note")]
        second += [(y - 46.0, x, t) for y, x, t in cell(2, "WK 400 2023", "01/02/2023", "No version anywhere", "",
                                                         "second line")]
        second += [(y - 20.0, x, t) for y, x, t in cell(3, "WK 401 2023 INIT", "01/02/2023", "Last row")] + FOOTER
        parsed, subjects = self.subjects([page(first), page(second)])
        self.assertEqual(subjects, {
            "WK 17198/2023 INIT": "Synthetic Market Act: chemical provisions - Presentation by the Commission",
            "WK 2072/2023 INIT": "Synthetic Market Act - webinar",
            "WK 14268/2023 REV 1": "Revised AT comments on the Synthetic Market Act",
            "WK 300/2023 ADD 1 REV 2": "Annex to the compromise",
            "WK 2767/2023 REV 1": "Synthetic Market Act - meeting - Revised discussion note",
            "WK 401/2023 INIT": "Last row"})
        self.assertEqual({r.ref.key: r.created for r in parsed.rows}["WK 17198/2023 INIT"], "2023-12-21")
        # A reference without any version is reported, never given a guessed version.
        self.assertEqual(len(parsed.unparsed), 1)
        self.assertTrue(parsed.unparsed[0].startswith("WK 400 2023 01/02/2023"))

    def test_table_without_a_header_row_starts_at_its_first_reference(self):
        lines = [(40.0, 56.0, "Subject: Proposal for a REGULATION on synthetic markets - list of working papers"),
                 (52.0, 56.0, "The following working papers (WK) were distributed by the General Secretariat with"),
                 (64.0, 56.0, "regard to the file mentioned above:"),
                 (80.0, 56.0, "WK 500 2023 INIT"), (80.0, 150.0, "04/09/2023"), (80.0, 218.0, "Consolidated replies"),
                 (91.5, 218.0, "from 15 MS"),
                 (106.0, 56.0, "WK 501 2023 INIT"), (106.0, 150.0, "05/09/2023"), (106.0, 218.0, "Agenda")] + FOOTER
        _, subjects = self.subjects([page(lines)])
        self.assertEqual(subjects, {"WK 500/2023 INIT": "Consolidated replies from 15 MS", "WK 501/2023 INIT": "Agenda"})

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

    def test_austrian_list_search_resumes_on_its_next_page_and_keeps_rows(self):
        """Observed live 2 December 2026: the 2021 search has 3 pages and the budget of 3 requests ended on
        page 3 in every run, so the search restarted on page 1 and the lists on pages 1-2 were lost."""
        from test_parlament_at import Scripted, result, row as at_row

        from scripts.monitor.sources import parlament_at as at

        def listing(numbers):
            return [at_row(700 + n, f"{n}/21", f"List of working papers (WK) distributed in the Working Party on "
                           f"Synthetic Markets {n}", "EUWK") for n in numbers]

        term = "List of working papers"
        found = {("2021", term): result(listing([5001, 5002]), count=5, pages=3),
                 ("2021", term, 2): result(listing([5003, 5004]), count=5, pages=3),
                 ("2021", term, 3): result(listing([5005]), count=5, pages=3)}
        settings = at.AtSettings(mode="live", interval=3.0)
        now = datetime(2026, 12, 2, 6, 0)
        cases = {"2021/0106(COD)": None}
        keys, calls = [], []
        for observed in ("2026-12-02T06:00:00+00:00", "2026-12-02T10:00:00+00:00", "2026-12-02T14:00:00+00:00"):
            batch = Batch(observed=observed)
            client = Scripted(batch, found, {})
            rows, state = wk_lists.at_discovery(batch, self.store, settings, cases, now, client=client, budget=3)
            self.store.apply(batch, hook=lambda db, s=state: wk_lists.save_at(db, s))
            keys += [r[0] for r in rows]
            calls.append([c for c in client.calls if c[0] == "POST"])
        # Run 1: the current year and pages 1-2 of 2021; their rows are returned although page 3 is missing.
        self.assertEqual(calls[0], [("POST", "2026", term), ("POST", "2021", term), ("POST", "2021", term, 2)])
        self.assertEqual(set(keys[:4]), {"ST 5001/2021 INIT", "ST 5002/2021 INIT", "ST 5003/2021 INIT", "ST 5004/2021 INIT"})
        # Run 2 continues on page 3 instead of starting again, then goes on to the next years.
        self.assertEqual(calls[1][:2], [("POST", "2026", term), ("POST", "2021", term, 3)])
        self.assertIn("ST 5005/2021 INIT", keys)
        state = {y: (s, n) for y, s, n in self.store.db.execute("SELECT year,searched,next_page FROM wk_at_searches")}
        self.assertEqual(state[2021], ("2026-12-02T10:00:00+00:00", 1))
        # Run 3 does not search the completed year again (only after the revisit interval).
        self.assertNotIn(("POST", "2021", term), calls[2])

    def test_austrian_current_year_cannot_take_all_historical_requests(self):
        from test_parlament_at import Scripted, result, row as at_row
        from scripts.monitor.sources import parlament_at as at

        term = "List of working papers"
        listings = {("2026", term): result([at_row(701, "5001/26", term, "EUWK")], count=3, pages=3),
                    ("2021", term): result([at_row(702, "5002/21", term, "EUWK")], count=1, pages=1)}
        batch = Batch(observed="2026-12-02T06:00:00+00:00")
        client = Scripted(batch, listings, {})
        rows, state = wk_lists.at_discovery(batch, self.store, at.AtSettings(mode="live"),
                                            {"2021/0106(COD)": None}, datetime(2026, 12, 2), client=client)
        self.assertEqual(state[2026][2:], (2, 1))
        self.assertEqual(state[2021][0], batch.observed)
        self.assertEqual({row[0] for row in rows}, {"ST 5001/2026 INIT", "ST 5002/2021 INIT"})

    def test_austrian_list_state_of_an_older_checkpoint_gets_the_new_columns(self):
        self.store.db.execute("CREATE TABLE wk_at_searches (year INTEGER PRIMARY KEY, searched TEXT NOT NULL, total INTEGER)")
        self.store.db.execute("INSERT INTO wk_at_searches VALUES (2021,'2026-12-01T00:00:00+00:00',NULL)")
        wk_lists.save_at(self.store.db, {2022: ("", 200, 2, 100)})
        rows = [tuple(r) for r in self.store.db.execute("SELECT year,next_page,rows_read FROM wk_at_searches ORDER BY year")]
        self.assertEqual(rows, [(2021, 1, 0), (2022, 2, 100)])

    def test_working_party_phrases_prefer_the_configuration(self):
        """Observed 2 December 2026: "competitiveness and growth" named 35 Internal Market lists first,
        while the procurement case's meetings name the configuration (Public Procurement)."""
        procurement = (["Working Party on Competitiveness and Growth"]
                       + ["Working Party on Competitiveness and Growth (Public Procurement)"] * 5
                       + ["Working Party (Attachés) on Competitiveness and Growth (Public Procurement)",
                          "Working Party on Competitiveness and Growth (Public Procurement) (17 September am - attachés)",
                          "Working party", "Research Working Party Meeting", "Coreper I", "Council"])
        self.assertEqual(wk_lists.body_phrases(procurement), {"public procurement"})
        customs = (["Working Party on Customs Union"] * 4
                   + ["Working Party on Customs Union (Directors General of Customs)",
                      "Working Party on Customs Union - (Half-day meeting)", "Jurists/Linguists Group"])
        self.assertEqual(wk_lists.body_phrases(customs), {"customs union"})
        lists = {"a": {"list_key": "ST 1/2024 INIT", "listed": "2024-01-10",
                       "title": "List of working papers (WK) distributed in the Working Party on Competitiveness and "
                                "Growth (Internal Market) in the second semester of 2023"},
                 "b": {"list_key": "ST 2/2021 INIT", "listed": "2021-07-01",
                       "title": "List of working papers (WK) distributed in the Working Party on Public Procurement"},
                 "c": {"list_key": "ST 3/2027 INIT", "listed": "2027-01-15",
                       "title": "List of working papers (WK) distributed in the Working Party on Competitiveness and "
                                "Growth (Public Procurement) in the second semester of 2026"}}
        phrases = {"2026/0265(COD)": {"public procurement"}, "2021/0106(COD)": {"telecommunications and information society"}}
        named = {k: wk_lists._priority(v, phrases, phrases)[0] for k, v in lists.items()}
        # Another configuration is not named; a list older than the case is not named for it.
        self.assertEqual(named, {"a": False, "b": False, "c": True})

    def test_backlog_counts_unread_lists_of_the_cases_working_parties(self):
        class Client:
            def json(self, source, url, accept):
                return {"results": {"bindings": [
                    {"alias": {"value": f"http://publications.europa.eu/resource/consil/ST_{n}_2023_INIT"},
                     "title": {"value": f"List of working papers (WK) distributed in the Working Party on {wp}"},
                     "date": {"value": "2023-01-20"}}
                    for n, wp in ((12001, "Synthetic Markets"), (12002, "Synthetic Markets"), (12003, "Fisheries"))]}}

        original = wk_lists.read_list
        wk_lists.read_list = lambda client, ref: ("0" * 64, wk_lists.parse_words([page(header() + FOOTER)]))
        self.addCleanup(setattr, wk_lists, "read_list", original)
        out = wk_lists.collect(Batch(observed="2026-12-02T06:00:00+00:00"), self.store, {CASE: Study(None, [], [])},
                               {CASE: TITLE}, Client(), wk_lists.WkSettings(max_lists=1),
                               bodies={CASE: ["Working Party on Synthetic Markets"]})
        self.assertEqual(len(out.read), 1)
        self.assertEqual(out.summary()["backlog"], {"working_party_lists": 1, "period_lists": 1})

    def test_a_list_without_rows_is_read_again_by_a_newer_parser(self):
        db = self.store.db
        db.execute(wk_lists.STATE[0])  # a checkpoint from before the parser version
        db.execute("INSERT INTO wk_lists(list_key,title,sources,discovered,listed,public,state,attempts) VALUES "
                   "('ST 12845/2024 INIT','List of working papers (WK) distributed in the Working Party on Toys',"
                   "'[\"cellar\"]','2026-12-01','2024-08-27',1,'empty',1)")
        db.commit()

        class Client:
            def json(self, source, url, accept):
                return {"results": {"bindings": []}}

        reads = []
        original = wk_lists.read_list
        wk_lists.read_list = lambda client, ref: reads.append(ref.key) or ("0" * 64, wk_lists.parse_words([page(header() + FOOTER)]))
        self.addCleanup(setattr, wk_lists, "read_list", original)
        batch = Batch(observed="2026-12-02T06:00:00+00:00")
        out = wk_lists.collect(batch, self.store, {CASE: Study(None, [], [])}, {CASE: TITLE}, Client(), wk_lists.WkSettings())
        self.store.apply(batch, hook=lambda db: wk_lists.save(db, out))
        self.assertEqual(reads, ["ST 12845/2024 INIT"])
        self.assertEqual(tuple(db.execute("SELECT state,parser FROM wk_lists").fetchone()), ("empty", wk_lists.PARSER_VERSION))
        # The same parser does not read it again.
        batch = Batch(observed="2026-12-02T10:00:00+00:00")
        out = wk_lists.collect(batch, self.store, {CASE: Study(None, [], [])}, {CASE: TITLE}, Client(), wk_lists.WkSettings())
        self.assertEqual(reads, ["ST 12845/2024 INIT"])

    def test_disabled(self):
        batch = Batch()
        out = wk_lists.collect(batch, self.store, {}, {}, None, wk_lists.WkSettings(mode="off"))
        self.assertEqual(out.status, "disabled")
        with self.assertRaises(ValueError):
            wk_lists.WkSettings.from_env({"MONITOR_WK_LISTS": "maybe"})


if __name__ == "__main__":
    unittest.main()
