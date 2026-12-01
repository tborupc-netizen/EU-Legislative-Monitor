"""Austrian EU database adapter and public WK lists. Synthetic data in the observed JSON structure.

No network: every response comes from a scripted client. Numbers, titles and dates are invented.
"""

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.monitor import report
from scripts.monitor.http import Redirected, SourceError
from scripts.monitor.model import Batch
from scripts.monitor.sources import parlament_at as at
from scripts.monitor.sources import wk_lists
from scripts.monitor.store import Store
from scripts.monitor.targets import Study

CASE = "2026/0901(COD)"
OTHER = "2025/0777(COD)"
TITLE = ("Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL on synthetic markets "
         "and fictional services, repealing Directive 2000/1/EU")
STUDY = Study("52026PC0901", ["Synthetic Market Act"], [], "COM 901/2026 FINAL")
T0 = "2026-12-01T06:00:00+00:00"
NOW = datetime.fromisoformat(T0)
ROBOTS = b"User-agent: *\nDisallow: /eu-internationales/eu-datenbank/dokumentennummer\nDisallow: /suche\n"
HEADER = [{"label": x} for x in ["gp", "ityp", "inr", "zukz", "frist_sort", "datum_sort", "Eingelangt", "Art",
                                   "Betreff", "EU-Nr.", "Frist", "Nr.", "Betreff-Standard", "RSS-Descr", "link"]]


def row(inr, number, title, kind="EUWK", day="10.11.2026"):
    return ["XXVIII", "EU", "1", None, "000000", "20261110", day, f'<span title="x">{kind}</span>', title[:60],
            number, None, f"{inr}/EU XXVIII.GP", f"{title} - englisch", "", f"/gegenstand/XXVIII/EU/{inr}"]


def result(rows):
    return {"pages": 1 if rows else 0, "count": len(rows), "header": HEADER, "rows": rows}


def copy(inr, number, title, marking="LIMITE", day="12.11.2026", file=False, language="englisch"):
    docs = [{"link": f"/dokument/XXVIII/EU/{inr}/imfname_1.pdf", "type": "PDF"}] if file else [{"type": "DEFAULT"}]
    return {"date": day, "zitation": f"{inr}/EU XXVIII.GP", "language": language, "classification": marking,
            "type": "Arbeitsdokument", "title": title, "arrival_date": day, "arrival_from": "CIxP Übermittlung",
            "document": {"text": f"RAT: {number}", "list": {"data": {"links": [{"documents": docs}]}}}}


def page(inr, base, title, *, procedures=(), marking="LIMITE", file=False, sessions=(), samemat=(),
         group=True, language="englisch", origin="RAT", doktyp="EUWK"):
    docs = [{"link": f"/dokument/XXVIII/EU/{inr}/imfname_2.pdf", "type": "PDF"}] if file else [{"type": "DEFAULT"}]
    return {
        "pagetype": "eugeschichtsseite",
        "content": {
            "gp_code": "XXVIII", "ityp": "EU", "inr": inr, "type": "EU-V: Arbeitsdokument", "doktyp": doktyp,
            "base": f"{origin}|{base}", "deleted": False, "title": title, "zitation": f"{inr}/EU XXVIII.GP",
            "classification": marking, "date": "10.11.2026", "arrival_date": "11.11.2026",
            "arrival_from": "CIxP Übermittlung", "language": language,
            "document": {"text": f"{origin}: {base}", "list": {"data": {"links": [{"documents": docs}]}}},
            "group": ('<a href="/eu-internationales/eu-datenbank/eu-gremien?R_AKTJM=JM&amp;EUST=WPSYN&amp;'
                      'SUCH=17.11.2026">Gruppe "Synthetische Märkte"</a>') if group else None,
            "sessions": [{"date": d} for d in sessions] or None,
            "interinst": {"entries": [{"text": p.replace("(", " ").replace(")", "")} for p in procedures]}
            if procedures else None,
            "subjectmatter": {"entries": [{"code": "MAP"}, {"code": "CODEC"}]},
            "samemat": list(samemat),
        },
    }


SEARCH = at.SEARCH.format(page=1, size=at.PAGE_SIZE)


class Scripted:
    """Answers search bodies and item URLs; records every request; can simulate HTTP failures."""

    def __init__(self, batch, searches, items, robots=ROBOTS, fail=None):
        self.batch = batch
        self.searches = searches
        self.items = items
        self.robots = robots
        self.fail = fail or {}
        self.calls = []

    def get(self, source, url, accept, limit=5_000_000):
        self.calls.append(("GET", url))
        if url == at.ROBOTS:
            if isinstance(self.robots, int):
                self.batch.check(source, url, "failed", http=self.robots, error="HTTP")
                raise SourceError("HTTP")
            return self.robots
        path = url.removeprefix(at.ROOT).removesuffix("?json=TRUE")
        if path in self.fail:
            self.batch.check(source, url, "failed", http=self.fail[path], error=f"HTTP Error {self.fail[path]}")
            raise SourceError(f"HTTP Error {self.fail[path]}")
        answer = self.items.get(path)
        if isinstance(answer, str):
            self.batch.check(source, url, "redirected", location=answer)
            raise Redirected(answer)
        if answer is None:
            raise SourceError("unexpected URL " + url)
        return json.dumps(answer).encode()

    def post_json(self, source, url, payload, limit=5_000_000):
        self.calls.append(("POST", payload["JAMO"][0], payload["SUCH"][0]))
        key = (payload["JAMO"][0], payload["SUCH"][0])
        if "search" in self.fail:
            self.batch.check(source, url, "failed", http=self.fail["search"], error="HTTP")
            raise SourceError("HTTP")
        return self.searches.get(key, result([]))


WK_TITLE = "Draft proposal for a Regulation on synthetic markets and fictional services/Presidency text"
ROWS = [
    row(100, "WK 900/26 <BR>LIMITE", WK_TITLE),
    row(101, "WK 900/26 REV1<BR>LIMITE", WK_TITLE + " revised"),
    row(200, "12345/26 ", "Proposal for a REGULATION on synthetic markets and fictional services", "EUST"),
    row(300, "WK 950/26 <BR>LIMITE", "Agenda item on synthetic markets and fictional services (other file)"),
    row(400, "846/26 <BR>LIMITE", "Antici note mentioning synthetic markets and fictional services", "EUB"),
    row(500, "CM 777/26 ", "Working Party on Synthetic Markets meeting", "EUTO"),
]
ITEMS = {
    "/gegenstand/XXVIII/EU/100": page(100, "WK 900/26", WK_TITLE, procedures=(CASE,), sessions=("17.11.2026", "18.11.2026"),
                                      samemat=[copy(101, "WK 900/26 REV  1", WK_TITLE + " revised"),
                                               copy(102, "WK 900/26 REV  1 ADD  1", WK_TITLE + " comments by Ruritania")]),
    "/gegenstand/XXVIII/EU/101": "/gegenstand/XXVIII/EU/100",
    "/gegenstand/XXVIII/EU/200": page(200, "12345/26", "Proposal for a REGULATION on synthetic markets and fictional services",
                                      procedures=(CASE, OTHER), marking="PUBLIC", file=True, doktyp="EUST",
                                      samemat=[copy(201, "12345/26", "Vorschlag für eine Verordnung", "PUBLIC",
                                                    file=True, language="deutsch")]),
    "/gegenstand/XXVIII/EU/300": page(300, "WK 950/26", "Agenda item (other file)", procedures=(OTHER,)),
    "/gegenstand/XXVIII/EU/400": page(400, "846/26", "Antici note", origin="BMEIA", doktyp="EUB"),
    "/gegenstand/XXVIII/EU/500": page(500, "CM 777/26", "Working Party on Synthetic Markets meeting", group=True,
                                      sessions=("17.11.2026",), marking=None),
}


def searches(rows=ROWS, term="on synthetic markets and fictional services"):
    return {("2026", term): result(rows)}


class AtCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.dir.name) / "m.sqlite")

    def tearDown(self):
        self.store.db.close()
        self.dir.cleanup()

    def run_at(self, client=None, settings=None, historical=True, known=None, batch=None, items=ITEMS, found=None):
        batch = batch or Batch(observed=T0)
        client = client or Scripted(batch, searches() if found is None else found, items)
        client.batch = batch
        settings = settings or at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=50)
        outcome = at.collect(batch, self.store, {CASE: STUDY}, known or {}, settings, titles={CASE: TITLE},
                             priority_cases=(CASE,) if historical else (), client=client, now=NOW)
        run_id, changes = self.store.apply(batch)
        at.save_state(self.store.db, outcome.state, outcome.items)
        return batch, outcome, changes, client


class Normalisation(unittest.TestCase):
    def test_numbers_versions_and_origin(self):
        cases = {
            ("WK 14963/26 REV1ADD5 LIMITE", "RAT"): "WK 14963/2026 REV 1 ADD 5",
            ("RAT: WK 14963/26 REV  1 ADD  1", None): "WK 14963/2026 REV 1 ADD 1",
            ("12969/26 ADD3", "RAT"): "ST 12969/2026 ADD 3",
            ("RAT: 8190/26 REV 2 ADD 1", None): "ST 8190/2026 REV 2 ADD 1",
            ("RAT: CM 4828/26 ", None): "CM 4828/2026 INIT",
            ("RAT: PE-CONS 24/24", None): "PE-CONS 24/2024 INIT",
            ("COM: COM(2021) 206 final", None): "COM 206/2021 FINAL",
            ("COM: SEC(2021) 167", None): "SEC 167/2021 UNSPECIFIED",
            ("COM: SEC(2026) 590 final", None): "SEC 590/2026 UNSPECIFIED",
            ("COM: SWD(2026) 591 final", None): "SWD 591/2026 FINAL",
            ("RAT: WK 1/99", None): "WK 1/1999 INIT",
            ("RAT: 12173/25 INIT", None): "ST 12173/2025 INIT",
        }
        for (value, origin), expected in cases.items():
            self.assertEqual(at.number(value, origin=origin).key, expected, value)
        # Bare numbers can be Austrian or ministry numbers: no origin, no reference.
        self.assertIsNone(at.number("846/26 LIMITE"))
        self.assertIsNone(at.number("846/26", origin="BMEIA"))
        self.assertIsNone(at.number("COM: C(2026) 12"))
        self.assertIsNone(at.number("RS C-640/26 LIMITE", origin="RAT"))
        self.assertEqual(at.tentative("846/26 <BR>LIMITE").key, "ST 846/2026 INIT")

    def test_rows_require_the_documented_columns(self):
        count, pages, rows = at.rows(result(ROWS[:2]))
        self.assertEqual((count, pages, len(rows)), (2, 1, 2))
        self.assertEqual(rows[1].ref.key, "WK 900/2026 REV 1")
        self.assertEqual(rows[1].marking, "LIMITE")
        self.assertEqual(rows[0].received, "2026-11-10")
        broken = result(ROWS[:1])
        broken["header"] = broken["header"][:-1]
        with self.assertRaises(ValueError):
            at.rows(broken)

    def test_item_metadata(self):
        item = at.item(ITEMS["/gegenstand/XXVIII/EU/100"], at.ITEM.format(gp="XXVIII", inr=100))
        self.assertEqual(item.ref.key, "WK 900/2026 INIT")
        self.assertEqual(item.procedures, [CASE])
        self.assertEqual(item.meeting_dates, ["2026-11-17", "2026-11-18"])
        self.assertEqual(item.working_party_code, "WPSYN")
        self.assertEqual(item.subject_codes, ["CODEC", "MAP"])
        self.assertEqual([c.ref.key for c in item.copies], ["WK 900/2026 REV 1", "WK 900/2026 REV 1 ADD 1"])
        self.assertEqual(item.language, "en")
        self.assertFalse(item.file_shown)
        with self.assertRaises(ValueError):
            at.item({"pagetype": "geschichtsseite", "content": {}}, "x")

    def test_terms_and_title_phrase(self):
        self.assertEqual(at.title_phrase(TITLE), "on synthetic markets and fictional services")
        self.assertIsNone(at.title_phrase("Proposal for a REGULATION OF THE COUNCIL on fees"))
        self.assertEqual(at.terms_for(CASE, STUDY, TITLE),
                         ["2026/0901", "COM(2026) 901", "on synthetic markets and fictional services",
                          "Synthetic Market Act"])

    def test_relevance_never_from_working_party_or_date(self):
        rel = at.relevance
        self.assertEqual(rel("x", [CASE], "K", CASE, set(), [], 2026)[0], "confirmed")
        self.assertEqual(rel("x", [], "K", CASE, {"K"}, [], 2026)[0], "confirmed")
        self.assertEqual(rel("[ref. 2026/0901 (COD) - COM(2026) 901]", [], "K", CASE, set(), [], 2026)[0], "confirmed")
        self.assertIsNone(rel("on synthetic markets", [OTHER], "K", CASE, set(), [], 2026))
        self.assertEqual(rel("Synthetic Market Act/comments", [], "K", CASE, set(), ["Synthetic Market Act", "x"], 2026)[0],
                         "probable")
        self.assertEqual(rel("a phrase x", [], "K", CASE, set(), ["Synthetic Market Act", "phrase x"], 2026)[0], "possible")
        self.assertIsNone(rel("Synthetic Market Act", [], "K", CASE, set(), ["Synthetic Market Act"], 2025))
        self.assertIsNone(rel("Working Party on Synthetic Markets", [], "K", CASE, set(), ["Synthetic Market Act"], 2026))
        # Word boundaries: a longer word is not the phrase.
        self.assertIsNone(rel("Statement of the Synthetic Market Action Summit", [], "K", CASE, set(),
                              ["Synthetic Market Act"], 2026))

    def test_languages(self):
        self.assertEqual(at._language("englisch"), "en")
        self.assertEqual(at._language("deutsch (orginalsprache englisch)"), "de")
        self.assertIsNone(at._language("mehrsprachig (orginalsprache englisch)"))


class Collection(AtCase):
    def test_disabled_by_default_sends_nothing(self):
        settings = at.AtSettings.from_env({})
        self.assertEqual(settings.mode, "off")
        batch = Batch(observed=T0)
        client = Scripted(batch, {}, {})
        outcome = at.collect(batch, self.store, {CASE: STUDY}, {}, settings, client=client)
        self.assertEqual((outcome.status, client.calls), ("disabled", []))
        self.assertEqual(batch.checks[-1]["status"], "disabled")
        with self.assertRaises(ValueError):
            at.AtSettings.from_env({"MONITOR_AT_MODE": "on"})
        with self.assertRaises(ValueError):
            at.AtSettings.from_env({"MONITOR_AT_MODE": "live", "MONITOR_AT_INTERVAL": "1"})

    def test_historical_collection_relations_markings_and_meetings(self):
        batch, outcome, _, client = self.run_at()
        self.assertEqual(outcome.status, "parsed")
        view = self.store.view()
        links = {r["right"]: r["confidence"] for r in report.relations(view, "case_document", CASE)}
        self.assertEqual(links, {
            "WK 900/2026 INIT": "confirmed", "WK 900/2026 REV 1": "confirmed", "WK 900/2026 REV 1 ADD 1": "confirmed",
            "ST 12345/2026 INIT": "confirmed",
        })
        # A meeting of the case's working party without title evidence is not linked.
        self.assertNotIn("CM 777/2026 INIT", links)
        # Another dossier on the item excludes the title match; an Austrian number is never a Council number.
        self.assertNotIn("WK 950/2026 INIT", links)
        self.assertNotIn("ST 846/2026 INIT", view["version"])
        # Many-to-many: the second dossier on the item is linked as well.
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(view, "case_document", OTHER)})
        wk = view["version"]["WK 900/2026 INIT"]
        self.assertEqual(wk["markings"], ["LIMITE"])
        self.assertEqual(wk["access"], "unknown")  # LIMITE is a marking, not an access status
        self.assertEqual(wk["at_meeting_dates"], ["2026-11-17", "2026-11-18"])
        self.assertEqual(wk["at_working_party_code"], "WPSYN")
        self.assertNotIn("at_meeting_dates", view["version"]["WK 900/2026 REV 1"])
        self.assertFalse(report.relations(view, "meeting_document"))
        self.assertFalse(report.relations(view, "case_meeting"))
        # PUBLIC with a file shown by the Parliament: weak public assertion, never a download link.
        st = view["version"]["ST 12345/2026 INIT"]
        self.assertEqual(st["access"], "public")
        self.assertEqual(st["access_evidence"]["strong"], 0)
        self.assertEqual(sorted(k for k in view["language"] if k.startswith("ST 12345")),
                         ["ST 12345/2026 INIT@de", "ST 12345/2026 INIT@en"])
        for lang in view["language"].values():
            self.assertNotIn("url", lang)
        # The version row redirects to its base item, read once; no other host and no file was requested.
        gets = [u for m, u in [(c[0], c[1]) for c in client.calls if c[0] == "GET"]]
        self.assertEqual(gets.count(at.ROOT + "/gegenstand/XXVIII/EU/100?json=TRUE"), 1)
        self.assertTrue(all(u.startswith(at.ROOT) and "/dokument/" not in u and "dokumentennummer" not in u for u in gets))

    def test_title_phrase_is_probable_without_dossier(self):
        items = dict(ITEMS)
        items["/gegenstand/XXVIII/EU/100"] = page(100, "WK 900/26", WK_TITLE)
        self.run_at(items=items)
        links = {r["right"]: r["confidence"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertEqual(links["WK 900/2026 INIT"], "probable")

    def test_repeated_import_is_idempotent_and_incremental(self):
        self.run_at()
        before = self.store.view()
        batch, outcome, changes, client = self.run_at(historical=False)
        self.assertEqual(changes, [])
        self.assertEqual(self.store.view()["relation"].keys(), before["relation"].keys())
        # Only the current year is searched again; unchanged rows need no item read.
        self.assertFalse([c for c in client.calls if c[0] == "GET" and "/gegenstand/" in c[1]])

    def test_new_revision_is_an_event(self):
        self.run_at()
        items = dict(ITEMS)
        items["/gegenstand/XXVIII/EU/100"] = page(
            100, "WK 900/26", WK_TITLE, procedures=(CASE,),
            samemat=[copy(101, "WK 900/26 REV  1", WK_TITLE + " revised"),
                     copy(102, "WK 900/26 REV  1 ADD  1", WK_TITLE + " comments by Ruritania"),
                     copy(103, "WK 900/26 REV  2", WK_TITLE + " second revision")])
        rows = ROWS + [row(103, "WK 900/26 REV2<BR>LIMITE", WK_TITLE + " second revision")]
        items["/gegenstand/XXVIII/EU/103"] = "/gegenstand/XXVIII/EU/100"
        _, _, changes, _ = self.run_at(historical=False, items=items, found=searches(rows))
        self.assertIn("WK 900/2026 REV 2", {c[1] for c in changes})

    def test_robots_disallow_blocks_before_any_search(self):
        batch = Batch(observed=T0)
        client = Scripted(batch, searches(), ITEMS, robots=b"User-agent: *\nDisallow: /Filter/\n")
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "blocked")
        self.assertEqual([c for c in client.calls if c[0] == "POST"], [])

    def test_unreadable_robots_or_rate_limit_stops_the_run(self):
        batch = Batch(observed=T0)
        client = Scripted(batch, searches(), ITEMS, robots=503)
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "blocked")
        batch = Batch(observed=T0)
        client = Scripted(batch, searches(), ITEMS, fail={"search": 429})
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "blocked")
        self.assertEqual(len([c for c in client.calls if c[0] == "POST"]), 1)

    def test_item_failure_is_partial_and_keeps_others(self):
        batch = Batch(observed=T0)
        client = Scripted(batch, searches(), ITEMS, fail={"/gegenstand/XXVIII/EU/200": 500})
        _, outcome, _, _ = self.run_at(client=client, batch=batch)
        self.assertEqual(outcome.status, "partial")
        links = {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertIn("WK 900/2026 INIT", links)
        self.assertNotIn("ST 12345/2026 INIT", links)
        # The failed item is not marked as read and is retried next time.
        self.assertNotIn(at.ITEM.format(gp="XXVIII", inr=200),
                         {r[0] for r in self.store.db.execute("SELECT item FROM parlament_at_items")})

    def test_item_budget_defers_without_losing_rows(self):
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=2)
        _, outcome, _, _ = self.run_at(settings=settings)
        self.assertEqual(outcome.status, "budget")
        self.assertEqual(len(outcome.items), 2)
        _, outcome, _, _ = self.run_at(historical=False)
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)})

    def test_plan_reads_old_years_once(self):
        state = {(CASE, f"{y}:{t}"): {"complete": True} for y in (2026,) for t in at.terms_for(CASE, STUDY, TITLE)}
        later = datetime.fromisoformat("2027-03-01T06:00:00+00:00")
        keys = [q.key for q in at.plan(CASE, STUDY, state, later, False, TITLE)]
        self.assertTrue(all(k.startswith("2027:") for k in keys))
        january = datetime.fromisoformat("2027-01-05T06:00:00+00:00")
        self.assertTrue(any(q.key.startswith("2026:") for q in at.plan(CASE, STUDY, state, january, False, TITLE)))

    def test_state_tables(self):
        db = sqlite3.connect(":memory:")
        at.save_state(db, {(CASE, "2026:x"): {"total": 1, "digest": "d", "complete": True, "last_checked": T0}},
                      {"u": ("r", T0)})
        state, items = at.load_state(db)
        self.assertEqual(state[(CASE, "2026:x")]["total"], 1)
        self.assertEqual(items, {"u": "r"})


WK_PAGE = """Council of the
European Union
                                   Brussels, 4 July 2026
                                   12001/26

INFORMATION NOTE
From:           General Secretariat of the Council
To:             Delegations
Subject:        List of working papers (WK) distributed in the Working Party on Synthetic
                Markets in the period January - June 2026

    Reference Nr.      Creation        Subject
                        Date
WK 900 2026 INIT       26/06/2026   Draft Regulation on synthetic markets and fictional services
                                    - Presidency text
WK 901 2026 REV 1      25/06/2026   State of play of another file
                                    Synthetic Market Act - PPT presentation

WK 902 2026 INIT       24/06/2026   Note on [ref. 2026/0901 (COD)]
WK 903 2026 INIT       23/06/2026   Synthetic Market Act - comments
12001/26                                                   AB/cd                1
                                   ECOMP 3 A                                   EN"""


class WkLists(unittest.TestCase):
    def test_parse_rows_versions_and_continuations(self):
        parsed = wk_lists.parse([WK_PAGE, "WK 904 2026 ADD 1 REV 2   20/06/2026   Last row\n"
                                          "WK 905 2026 INIT   19/06/2026\n                    Subject below\n"
                                          "WK 906 2026 REV    18/06/2026   Revision without number\n"])
        self.assertEqual(parsed.working_party, "Working Party on Synthetic Markets")
        self.assertEqual([r.ref.key for r in parsed.rows],
                         ["WK 900/2026 INIT", "WK 901/2026 REV 1", "WK 902/2026 INIT", "WK 903/2026 INIT",
                          "WK 904/2026 ADD 1 REV 2", "WK 905/2026 INIT"])
        self.assertEqual(parsed.rows[-1].subject, "Subject below")
        # A version the list does not number is reported, not guessed.
        self.assertEqual(parsed.unparsed, ["WK 906 2026 REV 18/06/2026 Revision without number"])
        self.assertEqual(parsed.rows[0].subject,
                         "Draft Regulation on synthetic markets and fictional services - Presidency text")
        self.assertEqual(parsed.rows[1].line, "State of play of another file")
        self.assertEqual(parsed.rows[1].created, "2026-06-25")
        self.assertEqual(parsed.rows[3].subject, "Synthetic Market Act - comments")

    def test_candidates_never_from_working_party(self):
        parsed = wk_lists.parse([WK_PAGE])
        # WK 901 mentions the act only on a following line, which may belong to a neighbouring row.
        hits = {r.ref.key: lvl for r, lvl, _ in wk_lists.candidates(
            parsed, CASE, ["on synthetic markets and fictional services", "Synthetic Market Act"])}
        self.assertEqual(hits, {"WK 900/2026 INIT": "probable", "WK 902/2026 INIT": "confirmed",
                                "WK 903/2026 INIT": "possible"})
        # Every row comes from the case's working party; only the explicit procedure number qualifies.
        self.assertEqual([r.ref.key for r, _, _ in wk_lists.candidates(parsed, CASE, ["Working Party on Synthetic Markets"])],
                         ["WK 902/2026 INIT"])


if __name__ == "__main__":
    unittest.main()
