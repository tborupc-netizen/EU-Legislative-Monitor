import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.monitor import pdf, report
from scripts.monitor.http import Client, Redirects, SourceError, official
from scripts.monitor.model import Batch, Evidence, api_ref, pdf_ref, reference
from scripts.monitor.sources import cellar, meetings, register, rss, tracker
from scripts.monitor.store import Store

CASE = "2026/1234(COD)"
OTHER = "2025/0123(COD)"
URL = "https://www.consilium.europa.eu/en/example"
REF = reference("ST_78_2026_REV_1")
PROOF = Evidence("register", URL, "synthetic", "Explicit synthetic register file number")
PDF = "https://data.consilium.europa.eu/doc/document/ST-78-2026-REV-1/en/pdf"


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def get(self, *args):
        return self.payload

    def json(self, *args):
        return self.payload


def small_pdf(lines):
    # A generated text-only PDF for the real Poppler offline test.
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for text in lines:
        page = len(objects) + 1
        kids.append(f"{page} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents {page + 1} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        # Several lines when the text has line breaks (a dense page for the header limit).
        rows = text.split("\n")
        if len(rows) == 1:
            content = f"BT /F1 12 Tf 20 150 Td ({text}) Tj ET".encode()
        else:
            shown = " ".join(f"({row}) Tj T*" for row in rows)
            content = f"BT /F1 2 Tf 2.4 TL 5 290 Td {shown} ET".encode()
        objects.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    buf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(len(buf))
        buf.extend(f"{n} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(buf)
    buf.extend(f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        buf.extend(f"{offset:010d} 00000 n \n".encode())
    buf.extend(
        f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return bytes(buf)


def seed(batch, access="public", ref=REF):
    batch.document(ref, PROOF, title="Synthetic procurement", access=access)
    batch.relate("case_document", CASE, ref.key, PROOF)
    return batch


class IdentityTests(unittest.TestCase):
    def test_ref_shapes(self):
        refs = {"ST_0078_2026_REV_1", "ST-78-2026-REV-1", "ST 78/2026 REV 1"}
        self.assertEqual({reference(r) for r in refs}, {REF})
        self.assertEqual(reference("PE-CONS 3 2026 ADD 1 REV 2").version, "ADD 1 REV 2")
        self.assertEqual(reference("WK-3-2026-REV-1-ADD-2-COR-1").version, "REV 1 ADD 2 COR 1")
        commission = reference("COM/2026/78/FINAL")
        self.assertNotEqual(commission.base, REF.base)
        self.assertEqual(reference("COM(2026) 78 final"), commission)
        self.assertEqual(reference(commission.key), commission)
        self.assertEqual(api_ref("2026/0001 (COD)"), "2026_1")

    def test_bare_number_is_ambiguous(self):
        for value in ("12969/26", "ST 78/2026", "ST 1/2026 INC 4"):
            with self.assertRaises(ValueError):
                reference(value)

    def test_links_and_redirects(self):
        self.assertEqual(pdf_ref(PDF), (REF, "en"))
        for url in (
            PDF.replace("https", "http"),
            PDF.replace(".eu/", ".eu.example/"),
            PDF.replace("data.", "a@data."),
            "https://127.0.0.1/",
        ):
            with self.assertRaises(ValueError):
                official(url)
            self.assertIsNone(pdf_ref(url))
        with self.assertRaises(ValueError):
            Redirects().redirect_request(None, None, 302, "", {}, "http://127.0.0.1/")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.db.close)

    def test_baseline_replay_then_changes(self):
        a = seed(Batch())
        a.add("meeting", "m1", PROOF, date="2026-09-10")
        a.language(REF, "en", PROOF, "public", url=PDF)
        self.assertEqual(self.store.apply(a)[1], [])
        self.assertEqual(self.store.apply(a)[1], [])
        b = seed(Batch(), "not_public")
        for suffix in ("REV 2", "REV 2 ADD 1", "REV 2 ADD 1 COR 1"):
            seed(b, ref=reference("ST 78 2026 " + suffix))
        seed(b, ref=reference("CM-2-2026-INIT"))
        b.language(REF, "da", PROOF)
        b.add("meeting", "m1", PROOF, date="2026-09-11", status="cancelled")
        b.add("meeting", "m2", PROOF, date="2026-10-01")
        b.relate("meeting_document", "m1", REF.key, PROOF)
        change_types = {c[0] for c in self.store.apply(b)[1]}
        self.assertEqual(
            change_types,
            {
                "new_document",
                "new_revision",
                "new_addendum",
                "new_corrigendum",
                "new_language",
                "access_changed",
                "language_access_changed",
                "meeting_moved",
                "meeting_cancelled",
                "new_meeting",
                "meeting_document_link",
            },
        )
        self.assertFalse(self.store.apply(b)[1])

    def test_partial_and_failed_batch_retains_data(self):
        self.store.apply(seed(Batch(), "partial"))
        failed = Batch()
        failed.check("register", URL, "failed", http=503)
        self.assertFalse(self.store.apply(failed)[1])
        self.store.apply(seed(Batch(), "unknown"))
        self.assertEqual(self.store.view()["version"][REF.key]["access"], "partial")

    def test_priority_and_late_replay(self):
        restricted = seed(Batch(observed="2026-11-02T00:00:00+00:00"), "not_public")
        self.store.apply(restricted)
        self.store.apply(seed(Batch(observed="2026-11-01T00:00:00+00:00")))
        b = Batch()
        b.document(REF, Evidence("rss", URL, "guid", "PDF link"), access="public")
        self.store.apply(b)
        self.assertEqual(self.store.view()["version"][REF.key]["access"], "not_public")
        self.assertEqual(len(self.store.view()["version"][REF.key]["evidence"]), 2)

    def test_many_files_and_meetings_and_no_date_join(self):
        b = seed(Batch())
        second = reference("WK 12 2026 INIT")
        seed(b, ref=second)
        b.relate("case_document", OTHER, REF.key, PROOF)
        for k in ("m1", "m2"):
            b.add("meeting", k, PROOF, date="2026-05-01")
            b.relate("case_meeting", CASE, k, PROOF)
            b.relate("meeting_document", k, REF.key, PROOF)
        self.store.apply(b)
        v = self.store.view()
        self.assertEqual(len(report.case_versions(v, OTHER)), 1)
        self.assertEqual(report.coverage(v, CASE)["no_meeting_bases"], 1)
        self.assertEqual({r["left"] for r in report.relations(v, "meeting_document")}, {"m1", "m2"})

    def test_header_only_history_and_withdrawal(self):
        b = seed(Batch())
        b.language(REF, "en", PROOF, "public", url=PDF)
        seed(b, ref=reference("ST 78 2026 REV 2"))
        self.store.apply(b)
        # Discovery reads every page; ordinary processing keeps the first page only.
        self.assertEqual(len(pdf.extract(small_pdf(["Draft procurement", "Earlier provision"])).pages), 2)
        result = pdf.extract_header(small_pdf(["Draft procurement", "Earlier provision"]))
        self.assertEqual((result.status, len(result.pages)), ("indexed", 1))
        self.store.save_text(REF.key + "@en", PDF, result)
        pages = self.store.db.execute("SELECT key,page,text FROM pages").fetchall()
        self.assertEqual([(r["key"], r["page"]) for r in pages], [(REF.key + "@en", 1)])
        self.assertIn("Draft procurement", pages[0]["text"])
        self.assertNotIn("Earlier provision", pages[0]["text"])
        self.store.apply(seed(Batch(), "not_public"))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM pages").fetchone()[0], 0)

    def test_header_keeps_at_most_4000_characters(self):
        result = pdf.extract_header(small_pdf(["\n".join(f"Line {n:02d} " + "x" * 90 for n in range(60))]))
        self.assertEqual(result.status, "indexed")
        self.assertEqual(len(result.pages[0]), pdf.HEADER_CHARS)
        self.assertEqual(pdf.extract_header(small_pdf([""])).status, "no_text")
        self.assertEqual(pdf.extract_header(b"not a pdf").status, "extract_error")

    def test_pdf_failure_separate_from_access(self):
        b = seed(Batch())
        b.language(REF, "en", PROOF, "public", url=PDF)
        self.store.apply(b)
        with patch.object(Client, "get", side_effect=SourceError("HTTP 403")):
            pdf.index(self.store, Client(Batch()), [REF.key])
        self.assertEqual(
            self.store.db.execute("SELECT status FROM indexed").fetchone()[0], "download_error"
        )
        self.assertEqual(self.store.view()["language"][REF.key + "@en"]["access"], "public")
        self.assertEqual(pdf.extract(b"html").status, "extract_error")
        self.assertEqual(pdf.extract(b"<?xml version='1.0'?><error/>").status, "extract_error")
        # CELLAR serves PDF/A files only when the request also accepts a (low-priority) wildcard.
        with patch.object(Client, "get", return_value=small_pdf(["Words"])) as get:
            pdf.index(self.store, Client(Batch()), [REF.key], refresh=True)
        self.assertIn("*/*;q=0.1", get.call_args.args[2])
        self.assertEqual(pdf.extract(small_pdf([""])).status, "no_text")
        self.assertEqual(pdf.extract(small_pdf(["Words", ""])).status, "partial_text")

    def test_failed_transaction_rolls_back(self):
        b = seed(Batch())
        b.add("version", "bad", PROOF, bad=set())
        with self.assertRaises(TypeError):
            self.store.apply(b)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM facts").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM runs").fetchone()[0], 0)


class AdapterTests(unittest.TestCase):
    def register_row(self):
        return f"""<main><span class="results">1 results</span><ul>
          <li class="gsc-public-register__result-item"><header><strong>ST 78 2026 REV 1 - NOTE</strong>
          <span>10/05/2026</span></header><div><a class="link-pdf" href="{PDF}">Original title</a>
          <p><a href="{PDF.replace("/en/", "/da/")}">DA</a></p><table>
          <tr><td>Interinstitutional file:</td><td>{CASE}, {OTHER}</td></tr>
          <tr><td>Date of meeting</td><td>09/05/2026</td></tr></table></div></li></ul></main>""".encode()

    def test_register_keeps_languages_metadata_and_no_date_link(self):
        b = Batch()
        register.search(b, Reply(self.register_row()), CASE, "DocumentNumber", "78/26", set(), [], 3)
        s = Store(":memory:")
        self.addCleanup(s.db.close)
        s.apply(b)
        v = s.view()
        self.assertEqual(v["version"][REF.key]["fields"]["Date of meeting"], "09/05/2026")
        self.assertEqual(len(v["language"]), 2)
        self.assertEqual(set(report.case_versions(v, OTHER)), {REF.key})
        self.assertFalse(v["meeting"])
        self.assertEqual(b.checks[-1]["status"], "parsed")

    def test_register_detects_truncation_and_ambiguous_subject(self):
        b = Batch()
        nxt = b'<nav aria-label="Select a page"><a href="?WordsInSubject=market&amp;page=2">Go to the next page</a></nav>'
        data = self.register_row().replace(b"1 results", b"3 results") + nxt
        register.search(b, Reply(data), CASE, "WordsInSubject", "market", set(), ["market"], 1)
        self.assertEqual(b.checks[-1]["status"], "partial")
        _, entries, _, _ = register.read_page(data)
        self.assertIsNone(register.match(entries[0], "2020/1234(COD)", set(), ["title"]))

    def test_restricted_feed_entry_and_empty_link(self):
        feed = b"""<rss xmlns:a="http://www.w3.org/2005/Atom"><channel>
        <item><guid>one</guid><title>WK 2 2026 ADD 1</title><description>Procurement bill</description>
        <a:content>The content of this document is not accessible.</a:content></item>
        <item><guid>two</guid><title>WK 3 2026 INIT</title><description>Procurement bill</description></item>
        </channel></rss>"""
        b = Batch()
        rss.feed(
            b, Reply(feed), "documents", CASE, ["Procurement bill"], [], set(), {}, date(2026, 11, 1)
        )
        self.assertEqual(
            [v["access"] for k, _, _, v in b.facts if k == "version"], ["not_public", "unknown"]
        )
        self.assertFalse([f for f in b.facts if f[0] == "language"])

    def test_tracker_rejects_events_of_other_dossier(self):
        b = Batch()
        data = {
            "noticeHeader": {"reference": CASE, "title": "Fixture"},
            "events": [{"anchor": "2025_27.some-event"}],
        }
        tracker.timeline(b, Reply(data), CASE)
        self.assertEqual(b.checks[-1]["events"], 0)
        self.assertEqual(b.checks[-1]["status"], "partial")
        self.assertEqual([f[0] for f in b.facts], ["case"])
        with self.assertRaises(ValueError):
            tracker.timeline(b, Reply(data), OTHER)

    def test_cellar_identifies_initiating_act(self):
        b = Batch()
        base = {"procedure": "2026/1234/COD", "d": cellar.RESOURCE + "procedure/2026_1234"}
        cellar.read_rows(
            b,
            "identity",
            [
                {**base, "alias": cellar.RESOURCE + "comnat/COM_2026_0010_FIN"},
                {**base, "alias": cellar.RESOURCE + "celex/52026PC0010"},
            ],
            CASE,
        )
        self.assertEqual(b.facts[0][3]["celex"], "52026PC0010")
        self.assertEqual(b.facts[0][3]["commission_reference"], "COM 10/2026 FINAL")
        with self.assertRaises(ValueError):
            cellar.read_rows(b, "identity", [{**base, "alias": "x"}], OTHER)

    def test_meeting_id_survives_slug_or_date_change(self):
        aliases = {}
        url = "https://www.consilium.europa.eu/en/meetings/compet/2026/12/03/"
        one = meetings.meeting_id(url, aliases, "123")
        self.assertEqual(meetings.meeting_id(url.replace("03/", "04/"), aliases, "123"), one)
        self.assertEqual(meetings.meeting_id(url, aliases), one)
        self.assertEqual(
            meetings.meeting_id(
                "https://www.consilium.europa.eu//en/meetings/mpo/2026/1/a-(123)/", aliases
            ),
            "mpo:123",
        )

    def test_meeting_links_require_more_than_a_date(self):
        b = Batch()
        b.add(
            "meeting",
            "mpo:1",
            Evidence("meeting", URL, "m", "meeting page"),
            date="2026-01-02",
            register_references=[{"number": "79/26", "label": "Other"}],
        )
        e = Evidence("tracker", "https://law-tracker.europa.eu/notice/timeline", "anchor", "event")
        b.add(
            "event",
            "anchor",
            e,
            case=CASE,
            date="2026-01-02",
            event_type="DELIB_WP_byCONSIL",
            links=[{"url": PDF, "label": "ST_78_2026_REV_1 (Provisional agenda)"}],
        )
        meetings.connect_events(b, CASE)
        self.assertFalse([r for r in b.facts if r[0] == "relation"])
        b.facts[0][3]["register_references"][0]["number"] = "78/26"
        meetings.connect_events(b, CASE)
        r = [r[3] for r in b.facts if r[0] == "relation" and r[3]["relation"] == "meeting_document"]
        self.assertEqual((r[0]["right"], r[0]["confidence"]), (REF.key, "probable"))

    def test_html_rules_and_capture_timestamp(self):
        from scripts.monitor.sources.council_html import CouncilHTML

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "row.html").write_bytes(self.register_row())
            (p / "manifest.json").write_text(
                json.dumps([{"url": URL, "file": "row.html", "observed": "2026-11-01T10:00:00Z"}])
            )
            b = Batch()
            client = Client(b)
            with patch.object(client, "get", return_value=b"User-agent: *\nDisallow: /") as get:
                source = CouncilHTML(client, p / "manifest.json")
                self.assertEqual(source.get("register", URL, "text/html"), self.register_row())
                self.assertTrue(b.captured[URL].startswith("2026-11-01"))
                with self.assertRaises(SourceError):
                    source.get("calendar", meetings.CALENDAR, "text/html")
                self.assertEqual(get.call_count, 1)

    def test_transport_errors_have_bounded_retries(self):
        client = Client(Batch(), interval=0)
        e = HTTPError(URL, 503, "busy", {}, None)
        with (
            patch.object(client.opener, "open", side_effect=e) as call,
            patch("time.sleep"),
            self.assertRaises(SourceError),
        ):
            client.get("test", URL, "text/html")
        self.assertEqual(call.call_count, 2)
        with (
            patch.object(
                client.opener, "open", side_effect=HTTPError(URL, 403, "denied", {}, None)
            ) as call,
            self.assertRaises(SourceError),
        ):
            client.get("test", URL, "text/html")
        self.assertEqual(call.call_count, 1)

    def test_marking_does_not_set_access(self):
        data = self.register_row().replace(b"</table>", b"</table><span>LIMITE</span>")
        entry = register.read_page(data)[1][0]
        self.assertEqual(entry.markings, ["LIMITE"])
        self.assertEqual(entry.access, "public")

    def test_malformed_source_isolated(self):
        from scripts.monitor.__main__ import attempt

        b = Batch()
        url = rss.ROOT + rss.FEEDS["public"]
        attempt(
            b, "rss", url, rss.feed, b, Reply(b"<rss>"), "public", CASE, [], [], set(), {}, date.today()
        )
        self.assertEqual(b.checks[-1]["status"], "failed")
        register.search(b, Reply(self.register_row()), CASE, "DocumentNumber", "78/26", set(), [], 2)
        self.assertEqual(b.checks[-1]["status"], "parsed")

    def test_cancelled_meeting_heading_and_unconfirmed_body(self):
        url = meetings.CALENDAR.replace("calendar/", "mpo/2026/12/coreper-(100)/")
        content = b"<main><h1>Coreper II, 3 December 2026 (cancelled)</h1><strong>Meeting n&#176; 100</strong></main>"
        b = Batch()
        meetings.page(b, Reply(content), CASE, url, ["Synthetic act"], ["Coreper II"], set(), {})
        info, link = [f[3] for f in b.facts]
        self.assertEqual(
            (info["number"], info["date"], info["status"]), ("100", "2026-12-03", "cancelled")
        )
        self.assertEqual(link["confidence"], "possible")
        self.assertIsNone(info["end_date"])

    def test_meeting_over_two_days_keeps_its_interval(self):
        url = meetings.CALENDAR.replace("calendar/", "mpo/2026/12/compet-(101)/")
        content = b"<main><h1>Competitiveness Council, 9-10 December 2026</h1></main>"
        b = Batch()
        meetings.page(b, Reply(content), CASE, url, ["Synthetic act"], ["Competitiveness Council"], set(), {})
        info = b.facts[0][3]
        self.assertEqual((info["date"], info["end_date"]), ("2026-12-09", "2026-12-10"))
