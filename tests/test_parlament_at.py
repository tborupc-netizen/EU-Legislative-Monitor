"""Austrian EU database adapter and public WK lists. Synthetic data in the observed JSON structure.

No network: every response comes from a scripted client. Numbers, titles and dates are invented.
"""

import json
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.monitor import report
from scripts.monitor.access import files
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


def result(rows, count=None, pages=None):
    return {"pages": (1 if rows else 0) if pages is None else pages, "count": len(rows) if count is None else count,
            "header": HEADER, "rows": rows}


SESSION_HEADER = [{"label": x} for x in ["gp", "ityp", "inr", "zukz", "datumsort", "Datum", "Art", "Betreff",
                                           "EU-Nr.", "Nr.", "Arbeitsgruppe", "Betreff-Standard", "RSS-Descr", "link"]]


def session_row(inr, number, title, session="17.11.2026", kind="EUWK"):
    return ["XXVIII", "EU", "1", None, "20261117", session, f'<span title="x">{kind}</span>', title[:60], number,
            f"{inr}/EU XXVIII.GP", 'Gruppe "Synthetische Märkte"', title, "", f"/gegenstand/XXVIII/EU/{inr}"]


def sessions_result(rows):
    return {"pages": 1 if rows else 0, "count": len(rows), "header": SESSION_HEADER, "rows": rows}


def copy(inr, number, title, marking="LIMITE", day="12.11.2026", file=False, language="englisch"):
    docs = [{"link": f"/dokument/XXVIII/EU/{inr}/imfname_1.pdf", "type": "PDF"}] if file else [{"type": "DEFAULT"}]
    return {"date": day, "zitation": f"{inr}/EU XXVIII.GP", "language": language, "classification": marking,
            "type": "Arbeitsdokument", "title": title, "arrival_date": day, "arrival_from": "CIxP Übermittlung",
            "document": {"text": f"RAT: {number}", "list": {"data": {"links": [{"documents": docs}]}}}}


def page(inr, base, title, *, procedures=(), marking="LIMITE", file=False, sessions=(), samemat=(),
         group=True, language="englisch", origin="RAT", doktyp="EUWK", agenda=(), related=(), samesession=()):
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
            "agenda": {"entries": [{"text": f"RAT: {n}", "link": f'<a href="/gegenstand/XXVIII/EU/{i}">x</a>'}
                                   for n, i in agenda]} if agenda else None,
            "proposal": {"entries": [{"text": f"RAT: {n}", "link": f'<a href="/gegenstand/XXVIII/EU/{i}">x</a>'}
                                     for n, i in related]} if related else None,
            "samesession": [{"date": "10.11.2026", "type": t, "nr": f"RAT: {n}",
                             "link": f'<a href="/gegenstand/XXVIII/EU/{i}">x</a>'} for n, i, t in samesession] or None,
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
        term = payload["SUCH"][0] if "SUCH" in payload else "EUST:" + payload["EUST"][0]
        page = int(re.search(r"pageNumber=(\d+)", url)[1])
        self.calls.append(("POST", payload["JAMO"][0], term) + ((page,) if page > 1 else ()))
        key = (payload["JAMO"][0], term) + ((page,) if page > 1 else ())
        fail = self.fail.get("search")
        if fail and (not isinstance(fail, tuple) or key == fail[1]):
            code = fail[0] if isinstance(fail, tuple) else fail
            self.batch.check(source, url, "failed", http=code, error="HTTP")
            raise SourceError("HTTP")
        default = sessions_result([]) if term.startswith("EUST:") else result([])
        return self.searches.get(key, default)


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

    def run_at(self, client=None, settings=None, historical=True, known=None, batch=None, items=ITEMS, found=None,
               studies=None, titles=None, now=None):
        batch = batch or Batch(observed=T0)
        client = client or Scripted(batch, searches() if found is None else found, items)
        client.batch = batch
        settings = settings or at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=50)
        outcome = at.collect(batch, self.store, studies or {CASE: STUDY}, known or {}, settings,
                             titles=titles or {CASE: TITLE}, priority_cases=(CASE,) if historical else (),
                             client=client, now=now or NOW)
        run_id, changes = self.store.apply(batch, hook=lambda db: at.save_queue(db, outcome.queue)
                                           if outcome.queue else None)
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
        self.assertTrue(at._multilingual("mehrsprachig"))
        self.assertTrue(at._multilingual("Mehrsprachig (orginalsprache englisch)"))
        for single in ("englisch", "deutsch (orginalsprache englisch)", "portugiesisch", "", None):
            self.assertFalse(at._multilingual(single), single)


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
        # Phase 6E: the explicit session list of a confirmed case document gives a probable treatment
        # and a confirmed document-to-session link. The document date never creates a meeting.
        meetings = {r["right"]: r["confidence"] for r in report.relations(view, "case_meeting", CASE)}
        self.assertEqual(meetings, {"at:WPSYN:2026-11-17": "probable", "at:WPSYN:2026-11-18": "probable"})
        docs = {(r["left"], r["right"]) for r in report.relations(view, "meeting_document")}
        self.assertEqual(docs, {("at:WPSYN:2026-11-17", "WK 900/2026 INIT"), ("at:WPSYN:2026-11-18", "WK 900/2026 INIT")})
        self.assertNotIn("2026-11-10", {m["date"] for m in view["meeting"].values()})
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
        # The failed item stays in the queue and is retried next time; its search is not complete.
        state = dict(self.store.db.execute("SELECT item,state FROM parlament_at_pending").fetchall())
        self.assertEqual(state[at.ITEM.format(gp="XXVIII", inr=200)], "failed")
        task = self.store.db.execute("SELECT state FROM parlament_at_tasks WHERE task LIKE 'term:2026:on synthetic%'").fetchone()
        self.assertEqual(task[0], "items_pending")
        self.run_at(historical=False)
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)})

    def test_item_budget_defers_without_losing_rows(self):
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=2)
        _, outcome, _, _ = self.run_at(settings=settings)
        self.assertEqual(outcome.status, "budget")
        self.assertEqual(outcome.item_reads, 2)
        self.assertGreater(outcome.progress[CASE]["pending_items"], 0)
        self.assertFalse(outcome.progress[CASE]["historical_complete"])
        _, outcome, _, _ = self.run_at(historical=False)
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)})

    def test_plan_reads_old_years_once_then_revisits(self):
        queue = at.Queue()
        settings = at.AtSettings(mode="live", revisit_days=30)
        later = datetime.fromisoformat("2027-03-01T06:00:00+00:00")
        tasks = at.plan(queue, CASE, STUDY, later, TITLE, settings)
        self.assertEqual({t.reason for t in tasks if t.key.startswith("term:2026:")}, {"historical"})
        self.assertEqual({t.reason for t in tasks if t.key.startswith("term:2027:")}, {"current"})
        for t in tasks:
            t.state, t.completed, t.due = "complete", later.isoformat(), "2027-03-31T06:00:00+00:00"
        again = at.plan(queue, CASE, STUDY, datetime.fromisoformat("2027-03-02T06:00:00+00:00"), TITLE, settings)
        self.assertEqual({t.state for t in again if t.key.startswith("term:2026:")}, {"complete"})
        self.assertEqual({t.state for t in again if t.key.startswith("term:2027:")}, {"planned"})
        due = at.plan(queue, CASE, STUDY, datetime.fromisoformat("2027-04-02T06:00:00+00:00"), TITLE, settings)
        self.assertEqual({(t.state, t.reason) for t in due if t.key.startswith("term:2026:")}, {("planned", "revisit")})
        january = datetime.fromisoformat("2028-01-05T06:00:00+00:00")
        self.assertTrue(any(t.reason == "current" for t in at.plan(queue, CASE, STUDY, january, TITLE, settings)
                            if t.key.startswith("term:2027:")))

    def test_queue_tables_round_trip(self):
        db = sqlite3.connect(":memory:")
        queue = at.Queue()
        queue.tasks[CASE, "term:2026:x"] = at.Task(CASE, "term:2026:x", "term", {"JAMO": ["2026"]}, "historical",
                                                   "partial", next_page=2, items=["u1"], created=T0, updated=T0)
        queue.pending[CASE, "u1"] = at.Pending(CASE, "u1", "term:2026:x", "term", discovered=T0, info={"ref": "WK 1/2026 INIT"})
        page = at.item(ITEMS["/gegenstand/XXVIII/EU/100"], at.ITEM.format(gp="XXVIII", inr=100))
        queue.cache[page.url] = (T0, page)
        queue.dirty_cache.add(page.url)
        with db:
            at.save_queue(db, queue)
        loaded = at.load_queue(db)
        self.assertEqual(loaded.tasks[CASE, "term:2026:x"].next_page, 2)
        self.assertEqual(loaded.pending[CASE, "u1"].info, {"ref": "WK 1/2026 INIT"})
        self.assertEqual(loaded.cache[page.url][1], page)

    def test_public_english_copy_keeps_its_file_link_only_as_a_link(self):
        """December 2026: the site links straight to a public English PDF in the EU database. The
        address is kept as at_file_link; the file is never requested and never becomes a release."""
        _, _, _, client = self.run_at()
        view = self.store.view()
        english = view["language"]["ST 12345/2026 INIT@en"]
        german = view["language"]["ST 12345/2026 INIT@de"]
        self.assertEqual(english["access"], "public")
        self.assertEqual(english["at_file_link"], at.ROOT + "/dokument/XXVIII/EU/200/imfname_2.pdf")
        self.assertNotIn("at_file_link", german)  # a German copy gets no direct link
        for key in ("ST 12345/2026 INIT@en", "ST 12345/2026 INIT@de"):
            self.assertNotIn("url", view["language"][key])
            self.assertNotIn("url", files(view).get(key, {}))
        self.assertFalse([c for c in client.calls if "/dokument/" in c[1]])

    def test_restricted_english_copy_gets_no_file_link(self):
        items = dict(ITEMS)
        items["/gegenstand/XXVIII/EU/100"] = page(100, "WK 900/26", WK_TITLE, procedures=(CASE,), file=True)
        self.run_at(items=items)
        self.assertNotIn("at_file_link", self.store.view()["language"]["WK 900/2026 INIT@en"])

    def test_file_link_parsing_accepts_only_parliament_pdfs(self):
        def doc(*documents):
            return {"list": {"data": {"links": [{"documents": list(documents)}]}}}

        good = {"link": "/dokument/XXVIII/EU/105993/imfname_11708943.pdf", "type": "PDF"}
        self.assertEqual(at._file_link(doc(good)), at.ROOT + good["link"])
        self.assertEqual(at._file_link(doc({"type": "DEFAULT"}, good)), at.ROOT + good["link"])
        for bad in ({"link": good["link"], "type": "DOCX"},
                    {"link": "/dokument/XXVIII/EU/105993/imfname_1.docx", "type": "PDF"},
                    {"link": "https://example.org/dokument/XXVIII/EU/1/a.pdf", "type": "PDF"},
                    {"link": "/dokument/XXVIII/EU/1/../a.pdf", "type": "PDF"},
                    {"link": "/dokument/XXVIII/EU/1/a.pdf?x=1", "type": "PDF"}):
            self.assertIsNone(at._file_link(doc(bad)), bad)
        self.assertIsNone(at._file_link(None))

    def test_item_cached_before_file_links_is_read_once_more(self):
        page = at.item(ITEMS["/gegenstand/XXVIII/EU/200"], at.ITEM.format(gp="XXVIII", inr=200))
        self.assertTrue(page.file_link_checked)
        old = json.loads(at.dump_item(page))
        for key in ("file_link", "file_link_checked"):
            old.pop(key)
        for c in old["copies"]:
            c.pop("file_link")
        cached = at.load_item(json.dumps(old))  # an entry written before December 2026 still loads
        self.assertFalse(cached.file_link_checked)
        self.assertIsNone(cached.file_link)
        settings = at.AtSettings(mode="live", max_requests=100, max_items=50)
        transport = at.Transport(Batch(observed=T0), settings, client=object(), cache={page.url: (T0, cached)},
                                 now=NOW)
        self.assertIsNone(transport.cached(page.url))  # public file shown: read again
        # Without budget, the cached item is used as it is rather than kept waiting.
        spent = at.Transport(Batch(observed=T0), at.AtSettings(mode="live", max_requests=100, max_items=0),
                             client=object(), cache={page.url: (T0, cached)}, now=NOW)
        self.assertIs(spent.item(page.url), cached)
        restricted = at.item(ITEMS["/gegenstand/XXVIII/EU/100"], at.ITEM.format(gp="XXVIII", inr=100))
        restricted.file_link_checked = False
        transport.cache[restricted.url] = (T0, restricted)
        self.assertIs(transport.cached(restricted.url), restricted)  # nothing public: no new request

    def test_processed_case_document_cached_before_file_links_is_read_again_in_the_next_run(self):
        """3 December 2026 (CM 5224/2026): a case document processed before file links were parsed kept
        the link to the item page, because a processed row was only read again after the item revisit
        interval (90 days). It now returns to the queue once, and its file link is recorded."""
        self.run_at()
        url = at.ITEM.format(gp="XXVIII", inr=200)
        queue = at.load_queue(self.store.db)
        fetched, page = queue.cache[url]
        old = json.loads(at.dump_item(page))
        for key in ("file_link", "file_link_checked"):
            old.pop(key)
        for c in old["copies"]:
            c.pop("file_link")
        queue.cache[url] = (fetched, at.load_item(json.dumps(old)))
        queue.dirty_cache.add(url)
        with self.store.db:
            at.save_queue(self.store.db, queue)
        get = at.ROOT + "/gegenstand/XXVIII/EU/200?json=TRUE"
        batch, outcome, _, client = self.run_at(historical=False)
        self.assertIn(get, [c[1] for c in client.calls if c[0] == "GET"])
        self.assertEqual(outcome.queue.pending[CASE, url].state, "processed")
        links = {key: data.get("at_file_link") for kind, key, _, data in batch.facts if kind == "language"}
        self.assertEqual(links["ST 12345/2026 INIT@en"], at.ROOT + "/dokument/XXVIII/EU/200/imfname_2.pdf")
        # Once read with its links, the item is not read again before the revisit interval.
        _, _, _, client = self.run_at(historical=False)
        self.assertNotIn(get, [c[1] for c in client.calls if c[0] == "GET"])

    MULTILINGUAL_TITLE = ("Proposal for a REGULATION on synthetic markets and fictional services [doc. 12345/26 - "
                          "COM (2026) 901 final] - Opinion on the application of the Principles of Subsidiarity and "
                          "Proportionality")

    def multilingual_items(self, marking="PUBLIC", file=True):
        """An official Council document in several languages (cover note and a national parliament's
        opinion), shaped like ST 16880/26 on 7 December 2026. Synthetic number and title."""
        items = dict(ITEMS)
        items["/gegenstand/XXVIII/EU/600"] = page(600, "12399/26", self.MULTILINGUAL_TITLE, procedures=(CASE,),
                                                  marking=marking, file=file, doktyp="EUST", group=False,
                                                  language="mehrsprachig")
        rows = ROWS + [row(600, "12399/26 ", self.MULTILINGUAL_TITLE, "EUST")]
        return items, searches(rows)

    def test_public_multilingual_copy_keeps_its_file_link_on_the_version(self):
        """7 December 2026: a public multilingual document linked only to its item page, because file
        links were kept for English copies only. The address is now kept on the version, marked "mul"."""
        items, found = self.multilingual_items()
        batch, _, _, client = self.run_at(items=items, found=found)
        view = self.store.view()
        version = view["version"]["ST 12399/2026 INIT"]
        pdf = at.ROOT + "/dokument/XXVIII/EU/600/imfname_2.pdf"
        self.assertEqual((version["access"], version["at_file_link"], version["at_file_language"]),
                         ("public", pdf, "mul"))
        # The fact's evidence is the item page; the file is only a link and never a release.
        facts = [(ev.url, data) for kind, key, ev, data in batch.facts
                 if kind == "version" and key == "ST 12399/2026 INIT"]
        self.assertEqual([url for url, _ in facts], [at.ITEM.format(gp="XXVIII", inr=600)])
        self.assertEqual(facts[0][1]["at_file_link"], pdf)
        # No language is invented for it: no language fact (so no edition and no "new language" event),
        # and nothing for the indexer to download.
        self.assertFalse([k for k in view["language"] if k.startswith("ST 12399/2026 ")])
        self.assertFalse([k for k in files(view) if k.startswith("ST 12399/2026 ")])
        self.assertFalse([c for c in client.calls if "/dokument/" in c[1]])
        # English, German and restricted copies keep their version facts without a file link.
        for key in ("ST 12345/2026 INIT", "WK 900/2026 INIT"):
            self.assertNotIn("at_file_link", view["version"][key])
            self.assertNotIn("at_file_language", view["version"][key])
        self.assertEqual(view["language"]["ST 12345/2026 INIT@en"]["at_file_link"],
                         at.ROOT + "/dokument/XXVIII/EU/200/imfname_2.pdf")

    def test_restricted_multilingual_copy_gets_no_file_link(self):
        for marking, file in (("LIMITE", True), ("PUBLIC", False), (None, True)):
            with self.subTest(marking=marking, file=file):
                self.tearDown()
                self.setUp()
                items, found = self.multilingual_items(marking, file)
                self.run_at(items=items, found=found)
                version = self.store.view()["version"]["ST 12399/2026 INIT"]
                self.assertNotEqual(version["access"], "public")
                self.assertNotIn("at_file_link", version)
                self.assertNotIn("at_file_language", version)

    @staticmethod
    def without_language_check(page):
        """The item as it was cached before multilingual copies were recognised."""
        old = json.loads(at.dump_item(page))
        for key in ("multilingual", "languages_checked"):
            old.pop(key)
        for c in old["copies"]:
            c.pop("multilingual")
        return at.load_item(json.dumps(old))

    def test_item_cached_before_multilingual_copies_is_read_once_more(self):
        items, _ = self.multilingual_items()
        page = at.item(items["/gegenstand/XXVIII/EU/600"], at.ITEM.format(gp="XXVIII", inr=600))
        self.assertTrue(page.multilingual and page.languages_checked)
        cached = self.without_language_check(page)  # an entry written before 7 December 2026 still loads
        self.assertFalse(cached.multilingual or cached.languages_checked)
        settings = at.AtSettings(mode="live", max_requests=100, max_items=50)
        transport = at.Transport(Batch(observed=T0), settings, client=object(), cache={page.url: (T0, cached)},
                                 now=NOW)
        self.assertIsNone(transport.cached(page.url))  # a public file in no known language: read again
        # Items whose public copies all have a known language, or that show nothing public, are not.
        for inr in (200, 100):
            known = self.without_language_check(at.item(ITEMS[f"/gegenstand/XXVIII/EU/{inr}"],
                                                         at.ITEM.format(gp="XXVIII", inr=inr)))
            transport.cache[known.url] = (T0, known)
            self.assertIs(transport.cached(known.url), known)
        # Without budget, the cached item is used as it is rather than kept waiting.
        spent = at.Transport(Batch(observed=T0), at.AtSettings(mode="live", max_requests=100, max_items=0),
                             client=object(), cache={page.url: (T0, cached)}, now=NOW)
        self.assertIs(spent.item(page.url), cached)

    def test_processed_multilingual_case_document_is_read_again_once_in_the_next_run(self):
        items, found = self.multilingual_items()
        self.run_at(items=items, found=found)
        url = at.ITEM.format(gp="XXVIII", inr=600)
        queue = at.load_queue(self.store.db)
        fetched, page = queue.cache[url]
        queue.cache[url] = (fetched, self.without_language_check(page))
        queue.dirty_cache.add(url)
        with self.store.db:
            at.save_queue(self.store.db, queue)
        get = at.ROOT + "/gegenstand/XXVIII/EU/600?json=TRUE"
        batch, outcome, _, client = self.run_at(historical=False, items=items, found=found)
        self.assertEqual([c[1] for c in client.calls if c[0] == "GET"].count(get), 1)
        self.assertEqual(outcome.queue.pending[CASE, url].state, "processed")
        links = {key: data.get("at_file_link") for kind, key, _, data in batch.facts if kind == "version"}
        self.assertEqual(links["ST 12399/2026 INIT"], at.ROOT + "/dokument/XXVIII/EU/600/imfname_2.pdf")
        _, _, _, client = self.run_at(historical=False, items=items, found=found)
        self.assertNotIn(get, [c[1] for c in client.calls if c[0] == "GET"])


class Queue(AtCase):
    """Phase 6E: the persistent queue under small budgets, interruptions and source failures."""

    def until_done(self, studies, titles, client_for, settings, limit=40):
        runs = []
        for _ in range(limit):
            batch = Batch(observed=T0)
            client = client_for(batch)
            outcome = at.collect(batch, self.store, studies, {}, settings, titles=titles, client=client, now=NOW)
            self.store.apply(batch, hook=lambda db: at.save_queue(db, outcome.queue))
            runs.append(outcome)
            # A search is never complete while one of its rows is unprocessed.
            for (case, key), task in outcome.queue.tasks.items():
                if task.state in ("complete", "items_done"):
                    for url in task.items:
                        entry = outcome.queue.pending.get((case, url))
                        self.assertNotIn(entry.state if entry else "processed", ("pending", "failed"), key)
            if all(p["historical_complete"] for p in outcome.progress.values()) and outcome.status == "parsed":
                break
        return runs

    def test_tiny_budget_two_cases_is_fair_and_loses_nothing(self):
        other = Study(None, ["Synthetic Market Act"], [], None)
        studies = {CASE: STUDY, OTHER: other}
        titles = {CASE: TITLE, OTHER: "Proposal for a REGULATION OF THE EUROPEAN PARLIAMENT AND OF THE COUNCIL on synthetic markets in another way"}
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=3, max_items=3)
        runs = self.until_done(studies, titles, lambda b: Scripted(b, searches(), ITEMS), settings)
        first = runs[0].summary()["requests_by_case"]
        # Both cases received requests in the first run although the budget is tiny.
        self.assertEqual(set(first), {CASE, OTHER})
        self.assertTrue(runs[-1].progress[CASE]["historical_complete"])
        links = {r["right"]: r["confidence"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertEqual(links["WK 900/2026 INIT"], "confirmed")
        self.assertEqual(links["ST 12345/2026 INIT"], "confirmed")
        # The ST item also lists the other dossier: many-to-many survives the shared cache.
        self.assertEqual({r["right"] for r in report.relations(self.store.view(), "case_document", OTHER)} >= {"ST 12345/2026 INIT"}, True)

    def test_interrupted_run_resumes_without_loss(self):
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=4, max_items=4)
        batch = Batch(observed=T0)
        outcome = at.collect(batch, self.store, {CASE: STUDY}, {}, settings, titles={CASE: TITLE},
                             client=Scripted(batch, searches(), ITEMS), now=NOW)
        self.assertTrue(outcome.queue.tasks)
        # The process stops before the transaction: nothing of this run is stored.
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM parlament_at_pending").fetchone()[0], 0)
        runs = self.until_done({CASE: STUDY}, {CASE: TITLE}, lambda b: Scripted(b, searches(), ITEMS), settings)
        self.assertTrue(runs[-1].progress[CASE]["historical_complete"])
        links = {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertTrue({"WK 900/2026 INIT", "ST 12345/2026 INIT"} <= links)

    def test_failure_on_second_page_keeps_first_page_rows(self):
        found = {("2026", "on synthetic markets and fictional services"): result(ROWS[:2], count=4, pages=2),
                 ("2026", "on synthetic markets and fictional services", 2): result(ROWS[2:4], count=4, pages=2)}
        settings = at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=50)
        batch = Batch(observed=T0)
        client = Scripted(batch, found, ITEMS, fail={"search": (500, ("2026", "on synthetic markets and fictional services", 2))})
        _, outcome, _, _ = self.run_at(client=client, batch=batch, found=found)
        task = outcome.queue.tasks[CASE, "term:2026:on synthetic markets and fictional services"]
        self.assertEqual((task.state, task.next_page), ("partial", 2))
        # Rows of page 1 were kept and processed although page 2 failed.
        links = {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertIn("WK 900/2026 INIT", links)
        batch = Batch(observed=T0)
        _, outcome, _, _ = self.run_at(client=Scripted(batch, found, ITEMS), batch=batch, found=found, historical=False)
        task = outcome.queue.tasks[CASE, "term:2026:on synthetic markets and fictional services"]
        self.assertIn(task.state, ("items_pending", "items_done"))
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)})

    def test_incomplete_pagination_is_never_complete(self):
        found = {("2026", "on synthetic markets and fictional services"): result(ROWS[:2], count=5)}
        _, outcome, _, _ = self.run_at(found=found)
        task = outcome.queue.tasks[CASE, "term:2026:on synthetic markets and fictional services"]
        self.assertEqual(task.state, "results_incomplete")
        self.assertIn("5", task.last_error)
        self.assertIn("WK 900/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", CASE)})

    def test_new_case_uses_cached_item_and_gets_its_own_relation(self):
        self.run_at()
        other = Study(None, [], [], None)
        later = {("2026", "2025/0777"): result([ROWS[2]])}
        batch = Batch(observed=T0)
        client = Scripted(batch, later, ITEMS)
        outcome = at.collect(batch, self.store, {OTHER: other}, {}, at.AtSettings(mode="live", max_requests=100),
                             titles={OTHER: ""}, client=client, now=NOW)
        self.store.apply(batch, hook=lambda db: at.save_queue(db, outcome.queue))
        self.assertFalse([c for c in client.calls if c[0] == "GET" and "/gegenstand/" in c[1]])
        self.assertIn("ST 12345/2026 INIT", {r["right"] for r in report.relations(self.store.view(), "case_document", OTHER)})

    def test_agenda_confirms_case_and_session_and_opens_held_rows(self):
        st = "/gegenstand/XXVIII/EU/200"
        agenda = page(600, "CM 4000/26", "Working Party on Synthetic Markets Date: 24 November 2026 Time: 10:00",
                      doktyp="EUTO", marking="PUBLIC", sessions=("24.11.2026",), agenda=[("12345/26", 200)])
        flash = page(601, "WK 990/26", "Presidency Flash for the Working Party meeting on 24 November 2026",
                     sessions=("24.11.2026",), samesession=[("CM 4000/26", 600, "EUTO")])
        unrelated = page(602, "WK 991/26", "Another file", sessions=("25.11.2026",))
        items = {**ITEMS, "/gegenstand/XXVIII/EU/600": agenda, "/gegenstand/XXVIII/EU/601": flash,
                 "/gegenstand/XXVIII/EU/602": unrelated,
                 "/gegenstand/XXVIII/EU/100": page(100, "WK 900/26", WK_TITLE, procedures=(CASE,),
                                                   sessions=("24.11.2026",))}
        found = {**searches(),
                 ("202611", "EUST:WPSYN"): sessions_result([
                     session_row(600, "CM 4000/26 ", "Working Party on Synthetic Markets Date: 24 November", "24.11.2026", "EUTO"),
                     session_row(601, "WK 990/26 <BR>LIMITE", "Presidency Flash", "24.11.2026"),
                     session_row(602, "WK 991/26 <BR>LIMITE", "Another file", "25.11.2026")])}
        batch, outcome, _, client = self.run_at(items=items, found=found)
        view = self.store.view()
        links = {r["right"]: r["confidence"] for r in report.relations(view, "case_document", CASE)}
        self.assertEqual(links["CM 4000/2026 INIT"], "confirmed")
        # Distribution for the session alone is not evidence (acceptance review 2 December 2026).
        self.assertNotIn("WK 990/2026 INIT", links)
        self.assertNotIn("WK 991/2026 INIT", links)
        meetings = {r["right"]: r["confidence"] for r in report.relations(view, "case_meeting", CASE)}
        self.assertEqual(meetings["at:WPSYN:2026-11-24"], "confirmed")
        self.assertEqual(view["meeting"]["at:WPSYN:2026-11-24"]["body"], "Working Party on Synthetic Markets")
        held = {u: p.state for (c, u), p in outcome.queue.pending.items()}
        self.assertEqual(held[at.ITEM.format(gp="XXVIII", inr=602)], "held")
        self.assertIn(("POST", "202611", "EUST:WPSYN"), client.calls)
        self.assertNotIn(at.ROOT + "/gegenstand/XXVIII/EU/602?json=TRUE", [c[1] for c in client.calls if c[0] == "GET"])

    def test_session_search_with_report_rows_and_repeated_documents_is_complete(self):
        """WFP_031 counts rows: Austrian session reports (EUSV, not Council documents) and a document
        listed for two sessions of the month. Observed live 2 December 2026 (40 of 64 session lists)."""
        report_row = ["XXVIII", "EUBTG", "05730", None, "20261124", "24.11.2026", '<span title="x">EUSV</span>',
                      "Sitzung Gruppe Synthetische Märkte am 24. November 2026", None, "/gegenstand/XXVIII/EUBTG/5730",
                      'Gruppe "Synthetische Märkte"', "Sitzung", "", "/gegenstand/XXVIII/EUBTG/5730"]
        rows = [session_row(600, "CM 4000/26 ", "Working Party on Synthetic Markets Date: 24 November", "24.11.2026", "EUTO"),
                session_row(601, "WK 990/26 <BR>LIMITE", "Presidency Flash", "24.11.2026"),
                session_row(601, "WK 990/26 <BR>LIMITE", "Presidency Flash", "26.11.2026"),
                report_row]
        agenda = page(600, "CM 4000/26", "Working Party on Synthetic Markets Date: 24 November 2026 Time: 10:00",
                      doktyp="EUTO", marking="PUBLIC", sessions=("24.11.2026",), agenda=[("12345/26", 200)])
        items = {**ITEMS, "/gegenstand/XXVIII/EU/600": agenda,
                 "/gegenstand/XXVIII/EU/601": page(601, "WK 990/26", "Presidency Flash", sessions=("24.11.2026",)),
                 "/gegenstand/XXVIII/EU/100": page(100, "WK 900/26", WK_TITLE, procedures=(CASE,),
                                                   sessions=("24.11.2026",))}
        found = {**searches(), ("202611", "EUST:WPSYN"): sessions_result(rows)}
        self.assertEqual(found["202611", "EUST:WPSYN"]["count"], 4)
        _, outcome, _, _ = self.run_at(items=items, found=found)
        task = outcome.queue.tasks[CASE, "session:WPSYN:202611"]
        self.assertEqual(task.rows_read, 4)
        self.assertEqual(len(set(task.items)), 2)
        self.assertNotEqual(task.state, "results_incomplete")
        self.assertIsNotNone(task.results_complete)
        # A list with fewer rows than the count is still incomplete.
        found = {**searches(), ("202611", "EUST:WPSYN"): dict(sessions_result(rows[:3]), count=4)}
        self.tearDown()
        self.setUp()
        _, outcome, _, _ = self.run_at(items=items, found=found)
        self.assertEqual(outcome.queue.tasks[CASE, "session:WPSYN:202611"].state, "results_incomplete")

    def test_rows_read_column_is_added_to_an_older_checkpoint(self):
        db = sqlite3.connect(":memory:")
        db.execute(at.QUEUE[0].replace(", rows_read INTEGER NOT NULL DEFAULT 0", ""))
        db.execute("INSERT INTO parlament_at_tasks(case_id,task,kind,params,reason,state,created,updated) "
                   "VALUES ('c','t','term','{}','historical','planned','x','x')")
        queue = at.load_queue(db)
        self.assertEqual(queue.tasks["c", "t"].rows_read, 0)
        at.save_queue(db, queue)

    def test_links_of_another_version_and_from_before_the_proposal_are_not_the_cases(self):
        """Observed in the acceptance run 2 December 2026: WK 283/2026 REV 5 was confirmed (CELLAR, Law
        Tracker), and the pages of its January versions were followed, so pre-proposal flashes, agendas
        and Council conclusions became "possible" via "the confirmed agenda CM 1133/2026"."""
        def link(n, i):
            return {"entries": [{"text": f"RAT: {n}", "link": f'<a href="/gegenstand/XXVIII/EU/{i}">x</a>'}]}

        old = page(700, "WK 283/26", "Table of sector-specific files: state of play in January 2026",
                   sessions=("21.01.2026",), samemat=[copy(705, "WK 283/26 REV  5", "Table: state of play in November 2026")],
                   samesession=[("CM 1133/26", 701, "EUTO")])
        old["content"]["date"] = "15.01.2026"
        old["content"]["reference"] = link("CM 1133/26", 701)
        agenda = page(701, "CM 1133/26", "Working Party on Synthetic Markets Date: 21 January 2026", doktyp="EUTO",
                      marking="PUBLIC", sessions=("21.01.2026",), agenda=[("283/26", 700)])
        agenda["content"]["date"] = "12.01.2026"
        conclusions = page(702, "5187/26", "Council conclusions on market coherence", marking="PUBLIC")
        conclusions["content"]["date"] = "10.01.2026"
        case_doc = json.loads(json.dumps(ITEMS["/gegenstand/XXVIII/EU/100"]))
        case_doc["content"]["reference"] = link("5187/26", 702)
        items = {**ITEMS, "/gegenstand/XXVIII/EU/100": case_doc, "/gegenstand/XXVIII/EU/700": old,
                 "/gegenstand/XXVIII/EU/701": agenda, "/gegenstand/XXVIII/EU/702": conclusions}
        found = searches(ROWS + [row(700, "WK 283/26 <BR>LIMITE", "Table of sector-specific files")])
        batch = Batch(observed=T0)
        client = Scripted(batch, found, items)
        outcome = at.collect(batch, self.store, {CASE: STUDY}, {CASE: {"WK 283/2026 REV 5"}},
                             at.AtSettings(mode="live", interval=3.0, max_requests=100, max_items=50),
                             titles={CASE: TITLE}, client=client, now=NOW, starts={CASE: "2026-09-01"})
        self.store.apply(batch, hook=lambda db: at.save_queue(db, outcome.queue))
        links = {r["right"]: r["confidence"] for r in report.relations(self.store.view(), "case_document", CASE)}
        self.assertEqual(links["WK 283/2026 REV 5"], "confirmed")
        for key in ("WK 283/2026 INIT", "CM 1133/2026 INIT", "ST 5187/2026 INIT"):
            self.assertNotIn(key, links)
        entry = outcome.queue.pending[CASE, at.ITEM.format(gp="XXVIII", inr=700)]
        self.assertEqual((entry.result, entry.info["own"]), ("confirmed", None))
        # The January page's links are not followed; its own version is not "known" in the next run.
        self.assertNotIn(at.ROOT + "/gegenstand/XXVIII/EU/701?json=TRUE", [c[1] for c in client.calls])
        run = at.CaseRun(CASE, STUDY, TITLE, set(), NOW, outcome.queue)
        self.assertNotIn("WK 283/2026 INIT", run.known)
        self.assertIn("WK 900/2026 INIT", run.known)

    def test_sessions_only_for_a_recorded_own_version(self):
        """A page whose own version is not relevant, but whose later version is, links no session to the
        unrecorded version (PostgreSQL would reject a relation to an unknown version)."""
        items = dict(ITEMS)
        items["/gegenstand/XXVIII/EU/100"] = page(
            100, "WK 900/26", "Unrelated first draft", sessions=("17.11.2026",),
            samemat=[copy(101, "WK 900/26 REV  1", WK_TITLE + " revised")])
        self.run_at(items=items)
        view = self.store.view()
        for rel in report.relations(view, "meeting_document") + report.relations(view, "case_document"):
            self.assertIn(rel["right"], view["version"], rel)
        self.assertNotIn("WK 900/2026 INIT", {r["right"] for r in report.relations(view, "meeting_document")})

    def test_changed_row_is_read_again(self):
        self.run_at()
        rows = [row(200, "12345/26 COR1", "Proposal for a REGULATION on synthetic markets and fictional services", "EUST")
                if r[-1].endswith("/200") else r for r in ROWS]
        batch = Batch(observed=T0)
        client = Scripted(batch, searches(rows), ITEMS)
        self.run_at(client=client, batch=batch, found=searches(rows), historical=False)
        self.assertIn(at.ROOT + "/gegenstand/XXVIII/EU/200?json=TRUE", [c[1] for c in client.calls if c[0] == "GET"])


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


class Publication(unittest.TestCase):
    def test_relations_to_unknown_endpoints_are_dropped_not_fatal(self):
        from scripts.monitor.measurement import drop_dangling
        from scripts.monitor.model import Evidence, reference

        ev = Evidence("parlament_at", "https://www.parlament.gv.at/gegenstand/XXVIII/EU/1", "x", "basis")
        batch = Batch(observed=T0)
        known = reference("WK 1 2026 INIT", document_feed=True)
        batch.document(known, ev, title="Known")
        batch.relate("case_document", CASE, known.key, ev)
        batch.relate("meeting_document", "at:X:2026-11-17", known.key, ev)  # unknown meeting
        batch.relate("case_document", CASE, "WK 2/2026 INIT", ev)  # unknown version
        batch.fact_times[2] = "2026-11-30T06:00:00+00:00"
        empty = {k: {} for k in ("version", "meeting", "event")}
        dropped = drop_dangling(batch, empty)
        self.assertEqual(len(dropped), 2)
        self.assertEqual([f[0] for f in batch.facts], ["version", "relation"])
        self.assertEqual(batch.fact_times, {})
        self.assertEqual(sum(c["status"] == "failed" for c in batch.checks), 2)
