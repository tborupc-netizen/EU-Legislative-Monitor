"""Council register adapter. Synthetic pages in the structure of the dated lookups of 29 November 2026.

No network: captures are local files and the live transport uses scripted clients.
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from scripts.monitor import report
from scripts.monitor.http import SourceError
from scripts.monitor.model import Batch, reference
from scripts.monitor.sources import council_register as cr
from scripts.monitor.sources import register
from scripts.monitor.store import Store
from scripts.monitor.targets import Study

CASE = "2026/0901(COD)"
OTHER = "2025/0777(COD)"
STUDY = Study("52026PC0901", ["Synthetic Market Act"], [], "COM 901/2026 FINAL")
PDF = "https://data.consilium.europa.eu/doc/document/{}/{}/pdf"
T0 = "2026-12-01T06:00:00+00:00"


def pdf(key, lang):
    return PDF.format(key.replace(" ", "-").replace("/", "-"), lang)


def row(key, category="NOTE", title="Synthetic Market Act", day="10/05/2026", langs=("en",),
        files=(CASE,), notice="", limite=False, extra=None):
    ref = reference(key)
    label = f"{ref.series} {ref.number} {ref.year} {ref.version} - {category}"
    links = "".join(f'<p><a href="{pdf(ref.key, lang)}">{lang.upper()}</a></p>' for lang in langs[1:])
    first = f'<a class="link-pdf" href="{pdf(ref.key, langs[0])}">{title}</a>' if langs else f"<p>{title}</p>"
    fields = {"Interinstitutional file:": ", ".join(files)} if files else {}
    fields.update(extra or {})
    table = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in fields.items())
    return (
        f'<li class="gsc-public-register__result-item"><header><strong>{label}</strong><span>{day}</span>'
        f"</header><div>{first}{links}<table>{table}</table></div>"
        + (f"<small>{notice}</small>" if notice else "")
        + ("<span>LIMITE</span>" if limite else "")
        + "</li>"
    )


def page(total, rows, next_query=None):
    nav = (
        f'<nav aria-label="Select a page"><a href="?{urlencode(next_query)}">Go to the next page</a></nav>'
        if next_query
        else ""
    )
    return f'<main><span class="results">{total} results</span><ul>{"".join(rows)}</ul>{nav}</main>'.encode()


def query_url(field, value, page_no=None):
    params = {field: value, "DocumentLanguage": "EN", "OnlyPublicDocuments": "false"}
    if page_no:
        params["page"] = page_no
    return register.SEARCH + "?" + urlencode(params)


CLOSED = "The content of this document is not accessible."
PAGE1 = [
    row("ST 100 2026 INIT", "PROPOSAL", langs=("en", "da"), extra={
        "Subject codes:": "MI 12, CODEC 34", "Author:": "General Secretariat of the Council",
        "Recipient:": "Delegations", "Date of meeting": "12/05/2026"}),
    row("ST 100 2026 REV 1", langs=(), notice=CLOSED, limite=True),
    row("ST 100 2026 REV 1 ADD 1", langs=("en",)),
    row("ST 100 2026 REV 1 COR 1", langs=("en",), files=(CASE, OTHER)),
]
PAGE2 = [
    row("WK 200 2026 INIT", "WORK DOCUMENT", langs=(), notice=CLOSED),
    row("CM 300 2026 INIT", "AGENDA", langs=("en",)),
]


class Captures:
    """A manifest with dated, saved lookups, as an owner would save them in a browser."""

    def __init__(self, pages, observed="2026-12-01T05:00:00+00:00"):
        self.dir = tempfile.TemporaryDirectory()
        rows = []
        for i, (url, body) in enumerate(pages.items()):
            name = f"p{i}.html"
            Path(self.dir.name, name).write_bytes(body)
            rows.append({"file": name, "url": url, "observed": observed})
        self.manifest = Path(self.dir.name, "manifest.json")
        self.manifest.write_text(json.dumps(rows))

    def settings(self, **kw):
        return cr.RegisterSettings(mode="captures", captures=str(self.manifest), **kw)


def procedure_pages(first=PAGE1, second=PAGE2, total=6, others=False):
    nxt = {"InterinstitutionalFiles": CASE, "DocumentLanguage": "EN", "OnlyPublicDocuments": "false", "page": 2}
    pages = {
        query_url("InterinstitutionalFiles", CASE): page(total, first, nxt),
        query_url("InterinstitutionalFiles", CASE, 2): page(total, second),
    }
    if others:
        pages[query_url("WordsInSubject", "COM(2026) 901")] = page(0, [])
        pages[query_url("WordsInSubject", "Synthetic Market Act")] = page(0, [])
    return pages


class Scripted:
    """A live client replacement that answers known URLs and records every request."""

    def __init__(self, batch, answers):
        self.batch = batch
        self.answers = answers
        self.urls = []

    def get(self, source, url, accept):
        self.urls.append(url)
        answer = self.answers.get(url, self.answers.get("*"))
        if isinstance(answer, int):
            self.batch.check(source, url, "failed", http=answer, error=f"HTTP Error {answer}")
            raise SourceError(f"HTTP Error {answer}")
        if answer is None:
            raise SourceError("unexpected URL " + url)
        return answer


def run(store, settings, *, batch=None, priority=(CASE,), client=None, studies=None, known=None):
    batch = batch or Batch(observed=T0)
    studies = studies or {CASE: STUDY}
    outcome = cr.collect(
        batch, store, studies, known or {}, settings, view=store.view(), priority_cases=priority, client=client
    )
    run_id, changes = store.apply(batch)
    if outcome.state:
        cr.save_state(store.db, outcome.state)
    return batch, outcome, changes


class SettingsTests(unittest.TestCase):
    def test_disabled_by_default_and_validated(self):
        s = cr.RegisterSettings.from_env({})
        self.assertEqual(s.mode, "off")
        self.assertIn("deaktiveret", s.blocker())
        self.assertIn("godkendelse", cr.RegisterSettings(mode="live").blocker())
        self.assertIsNone(cr.RegisterSettings(mode="live", approval="Rådets e-mail af 1. marts").blocker())
        with self.assertRaises(ValueError):
            cr.RegisterSettings.from_env({"MONITOR_REGISTER_MODE": "crawl"})
        with self.assertRaises(ValueError):
            cr.RegisterSettings.from_env({"MONITOR_REGISTER_MODE": "live", "MONITOR_REGISTER_INTERVAL": "1"})
        self.assertNotIn("approval", json.dumps(cr.RegisterSettings(approval="secret ref").public()).replace("approval_recorded", ""))

    def test_disabled_run_records_status_without_requests(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        client = Scripted(Batch(), {})
        batch, outcome, _ = run(store, cr.RegisterSettings(), client=client)
        self.assertEqual(outcome.status, "disabled")
        self.assertEqual(client.urls, [])
        check = batch.checks[-1]
        self.assertEqual((check["source"], check["status"], check.get("case")), ("register", "disabled", None))

    def test_query_forms(self):
        self.assertEqual(cr.com_display("COM 258/2023 FINAL"), "COM(2023) 258")
        self.assertEqual(cr.number_value(reference("ST 12969 2026 INIT")), "12969/26")
        self.assertEqual(
            cr.Query("number", "12969/26", "x").url(),
            query_url("DocumentNumber", "12969/26"),
        )


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)

    def test_historical_collection_metadata_versions_and_cases(self):
        cap = Captures(procedure_pages())
        self.addCleanup(cap.dir.cleanup)
        batch, outcome, _ = run(self.store, cap.settings())
        view = self.store.view()
        versions = report.case_versions(view, CASE)
        self.assertEqual(
            sorted(versions),
            sorted(["CM 300/2026 INIT", "ST 100/2026 INIT", "ST 100/2026 REV 1", "ST 100/2026 REV 1 ADD 1",
                    "ST 100/2026 REV 1 COR 1", "WK 200/2026 INIT"]),
        )
        self.assertEqual({d["base"] for d in versions.values()}, {"ST 100/2026", "WK 200/2026", "CM 300/2026"})
        init = view["version"]["ST 100/2026 INIT"]
        self.assertEqual(init["register_subject_codes"], ["CODEC 34", "MI 12"])
        self.assertEqual(init["register_sender"], "General Secretariat of the Council")
        self.assertEqual(init["register_recipient"], "Delegations")
        self.assertEqual(init["register_meeting_date"], "2026-05-12")
        self.assertEqual(init["date"], "2026-05-10")
        self.assertEqual(init["title"], "Synthetic Market Act")
        # Actual language links only; the closed versions have none and stay non-public.
        self.assertEqual(sorted(k for k in view["language"] if k.startswith("ST 100/2026 INIT@")),
                         ["ST 100/2026 INIT@da", "ST 100/2026 INIT@en"])
        self.assertEqual(view["version"]["ST 100/2026 REV 1"]["access"], "not_public")
        self.assertEqual(view["version"]["ST 100/2026 REV 1"]["markings"], ["LIMITE"])
        self.assertEqual(view["version"]["WK 200/2026 INIT"]["access"], "not_public")
        self.assertEqual(view["version"]["ST 100/2026 REV 1 ADD 1"]["access"], "public")
        # A document of two procedures is linked to both. A meeting date creates no meeting.
        self.assertIn("ST 100/2026 REV 1 COR 1", report.case_versions(view, OTHER))
        self.assertFalse(view["meeting"])
        checks = [c for c in batch.checks if c.get("query") == "procedure"]
        self.assertEqual((checks[0]["status"], checks[0]["total"], checks[0]["pages"]), ("parsed", 6, 2))
        # The historical plan also asked for the COM reference and the title words.
        self.assertEqual(outcome.queries.get("historical"), 3)
        failed = {c["query"] for c in batch.checks if c["status"] == "failed"}
        self.assertEqual(failed, {"com", "words"})  # not captured: recorded, nothing guessed

    def test_incremental_probe_skips_unchanged_history_and_refreshes(self):
        cap = Captures(procedure_pages(others=True))
        self.addCleanup(cap.dir.cleanup)
        run(self.store, cap.settings())
        batch, outcome, changes = run(self.store, cap.settings(), batch=Batch(observed="2026-12-02T06:00:00+00:00"), priority=())
        probe = [c for c in batch.checks if c.get("query") == "procedure"][0]
        self.assertEqual((probe["status"], probe["pages"], probe["reason"]), ("unchanged", 1, "probe"))
        self.assertFalse([c for c in batch.checks if c.get("query") in ("words", "com")])
        self.assertEqual(changes, [])
        later = Batch(observed="2026-12-09T06:00:00+00:00")
        batch, outcome, _ = run(self.store, cap.settings(), batch=later, priority=())
        refresh = [c for c in batch.checks if c.get("query") == "procedure"][0]
        self.assertEqual((refresh["status"], refresh["pages"], refresh["reason"]), ("parsed", 2, "refresh"))

    def test_changes_new_revision_access_and_metadata(self):
        cap = Captures(procedure_pages())
        self.addCleanup(cap.dir.cleanup)
        run(self.store, cap.settings())
        opened = row("ST 100 2026 REV 1", langs=("en",), title="Synthetic Market Act, revised")
        newer = row("ST 100 2026 REV 2", langs=("en", "da"))
        first = [PAGE1[0], opened, *PAGE1[2:]]
        cap2 = Captures(procedure_pages(first=first, second=[*PAGE2, newer], total=7), "2026-12-02T05:00:00+00:00")
        self.addCleanup(cap2.dir.cleanup)
        batch, outcome, changes = run(
            self.store, cap2.settings(), batch=Batch(observed="2026-12-02T06:00:00+00:00"), priority=()
        )
        kinds = {(c[0], c[1]) for c in changes}
        self.assertIn(("new_revision", "ST 100/2026 REV 2"), kinds)
        self.assertIn(("access_changed", "ST 100/2026 REV 1"), kinds)
        self.assertIn(("new_language", "ST 100/2026 REV 1@en"), kinds)
        probe = [c for c in batch.checks if c.get("query") == "procedure"][0]
        self.assertEqual((probe["status"], probe["pages"]), ("parsed", 2))
        self.assertIn("ST 100/2026 REV 1:title", probe["updated_metadata"])
        self.assertIn("ST 100/2026 REV 1:access", probe["updated_metadata"])

    def test_truncated_pagination_is_partial_and_retried(self):
        cap = Captures(procedure_pages())
        self.addCleanup(cap.dir.cleanup)
        batch, outcome, _ = run(self.store, cap.settings(max_pages=1))
        probe = [c for c in batch.checks if c.get("query") == "procedure"][0]
        self.assertEqual(probe["status"], "partial")
        state = cr.load_state(self.store.db)[(CASE, "procedure:" + CASE)]
        self.assertFalse(state["complete"])
        self.assertIsNone(state["last_full"])

    def test_pagination_that_changes_query_is_rejected(self):
        bad = {"InterinstitutionalFiles": OTHER, "page": 2}
        cap = Captures({query_url("InterinstitutionalFiles", CASE): page(6, PAGE1, bad)})
        self.addCleanup(cap.dir.cleanup)
        batch, outcome, _ = run(self.store, cap.settings())
        failed = [c for c in batch.checks if c["status"] == "failed" and c.get("query") == "procedure"]
        self.assertIn("changed register query", failed[0]["error"])
        self.assertEqual(outcome.status, "partial")


class PlanTests(unittest.TestCase):
    def test_number_lookup_uses_real_document_window_shape(self):
        batch = Batch()
        batch.feed_windows.append(("documents", T0, [("guid", "ST 100/2026", "ST 100/2026 INIT", "public", T0)]))
        self.assertEqual(cr.signals_from_feeds(batch, {"ST 100/2026"}), {"ST 100/2026"})

    def test_com_words_numbers_and_signals(self):
        now = datetime.fromisoformat(T0)
        settings = cr.RegisterSettings(mode="captures", captures="x", number_lookups=1)
        versions = {
            "ST 500/2026 INIT": {"institution": "Council", "number": 500, "year": 2026, "base": "ST 500/2026"},
            "ST 600/2026 INIT": {"institution": "Council", "number": 600, "year": 2026, "base": "ST 600/2026"},
            "COM 901/2026 FINAL": {"institution": "Commission", "number": 901, "year": 2026, "base": "COM 901/2026"},
        }
        queries = cr.plan(CASE, STUDY, {}, versions, {"ST 500/2026 INIT"}, {"ST 100/2026"}, now, settings, True)
        self.assertEqual(
            [(q.kind, q.value, q.reason) for q in queries],
            [
                ("procedure", CASE, "historical"),
                ("com", "COM(2026) 901", "historical"),
                ("number", "100/26", "signal"),
                ("words", "Synthetic Market Act", "historical"),
                ("number", "600/26", "known_document"),
            ],
        )
        state = {(CASE, "procedure:" + CASE): {"complete": 1, "last_full": T0, "total": 6, "first_page": "x"},
                 (CASE, "com:COM(2026) 901"): {"complete": 1, "last_full": T0},
                 (CASE, "number:600/26"): {"complete": 1, "last_full": T0}}
        daily = cr.plan(CASE, STUDY, state, versions, {"ST 500/2026 INIT"}, set(), now + timedelta(days=1), settings, False)
        self.assertEqual([(q.kind, q.reason, q.full) for q in daily], [("procedure", "probe", False)])

    def test_com_relevance_and_foreign_files(self):
        q = cr.Query("com", "COM(2026) 901", "historical")
        own = register.read_page(page(1, [row("ST 700 2026 INIT", title="Proposal COM(2026) 901 final", files=())]))[1][0]
        foreign = register.read_page(page(1, [row("ST 701 2026 INIT", title="COM(2026) 901", files=(OTHER,))]))[1][0]
        self.assertEqual(cr.relevance(own, q, CASE, set(), [])[0], "probable")
        self.assertIsNone(cr.relevance(foreign, q, CASE, set(), []))


class LiveTests(unittest.TestCase):
    ROBOTS_OK = b"User-agent: *\nAllow: /\n"

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.settings = cr.RegisterSettings(mode="live", approval="Testgodkendelse", max_requests=10)

    def live(self, answers, settings=None):
        batch = Batch(observed=T0)
        client = Scripted(batch, answers)
        _, outcome, _ = run(self.store, settings or self.settings, batch=batch, client=client)
        return batch, outcome, client

    def test_robots_disallow_or_challenge_blocks_before_any_search(self):
        for robots in (b"User-agent: *\nDisallow: /\n", b"<html><title>Browser check - Consilium</title>", 403):
            batch, outcome, client = self.live({cr.ROBOTS: robots})
            self.assertEqual(client.urls, [cr.ROBOTS])
            self.assertEqual(outcome.status, "blocked")
            self.assertEqual([c["status"] for c in batch.checks if c["source"] == "register"][-1], "blocked")

    def test_live_without_approval_sends_nothing(self):
        batch, outcome, client = self.live({"*": b""}, cr.RegisterSettings(mode="live"))
        self.assertEqual((client.urls, outcome.status), ([], "disabled"))

    def test_rate_limit_or_challenge_stops_the_run(self):
        pages = procedure_pages()
        first = query_url("InterinstitutionalFiles", CASE)
        for answer in (429, b"<html>Browser check</html>"):
            store = Store(":memory:")
            self.store = store
            batch, outcome, client = self.live({cr.ROBOTS: self.ROBOTS_OK, first: answer, "*": pages[first]})
            self.assertEqual(client.urls, [cr.ROBOTS, first])
            self.assertEqual(outcome.status, "blocked")
            store.db.close()

    def test_budget_and_serial_cache(self):
        pages = procedure_pages()
        batch, outcome, client = self.live(
            {cr.ROBOTS: self.ROBOTS_OK, **pages, "*": page(0, [])},
            cr.RegisterSettings(mode="live", approval="Test", max_requests=2),
        )
        self.assertEqual(outcome.status, "budget")
        self.assertEqual(len([u for u in client.urls if u != cr.ROBOTS]), 2)
        self.assertEqual(len(client.urls), len(set(client.urls)))


if __name__ == "__main__":
    unittest.main()


class QualityTests(unittest.TestCase):
    def test_comparison_categories_and_no_unique_lists_without_complete_register(self):
        from scripts.monitor import register_quality
        from scripts.monitor.model import Evidence

        store = Store(":memory:")
        self.addCleanup(store.db.close)
        b = Batch(observed="2026-11-30T06:00:00+00:00")
        ev = Evidence("cellar", "https://publications.europa.eu/webapi/rdf/sparql", "x", "Dossier relation")
        for key in ("ST 100 2026 INIT", "ST 900 2026 INIT"):
            b.document(reference(key), ev, access="unknown")
            b.relate("case_document", CASE, reference(key).key, ev)
        store.apply(b)
        before = register_quality.compare(store, store.view(), CASE)
        self.assertIsNone(before["only_register"])
        self.assertFalse(before["register"]["observed"])
        cap = Captures(procedure_pages(others=True))
        self.addCleanup(cap.dir.cleanup)
        run(store, cap.settings())
        r = register_quality.compare(store, store.view(), CASE)
        self.assertTrue(r["register"]["complete"])
        self.assertEqual(r["only_supplementary"]["bases"], ["ST 900/2026"])
        self.assertEqual(r["only_register"]["bases"], ["CM 300/2026", "WK 200/2026"])
        self.assertEqual(r["series_bases"]["register"], {"ST": 1, "WK": 1, "CM": 1})
        self.assertEqual(r["access"]["register"]["not_public"], 2)
        self.assertEqual(r["register_rows_with_other_cases"], {"ST 100/2026 REV 1 COR 1": [OTHER]})
        self.assertEqual(r["meetings"]["versions_with_register_meeting_date"], 1)
        self.assertEqual(r["pdf_links"]["register"], {"en": 4, "da": 1})
        self.assertIn("COMBINED", r["components"]["register"])
        self.assertNotIn("%", register_quality.markdown([r], T0))

    def test_cli_reads_captures_for_cases_in_a_checkpoint(self):
        import argparse
        import contextlib
        import io

        from scripts.monitor.__main__ import register_captures
        from scripts.monitor.model import Evidence

        store = Store(":memory:")
        self.addCleanup(store.db.close)
        b = Batch(observed="2026-11-30T06:00:00+00:00")
        b.add("case", CASE, Evidence("cellar", "https://publications.europa.eu/webapi/rdf/sparql", "c", "Dossier"),
              commission_reference="COM 901/2026 FINAL")
        store.apply(b)
        cap = Captures(procedure_pages(others=True))
        self.addCleanup(cap.dir.cleanup)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = register_captures(store, argparse.Namespace(captures=str(cap.manifest), historical=True))
        result = json.loads(out.getvalue())
        self.assertEqual((code, result["register"]["status"]), (0, "parsed"))
        self.assertEqual(len(report.case_versions(store.view(), CASE)), 6)
