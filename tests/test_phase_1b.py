import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from test_monitor import CASE, OTHER, PDF, PROOF, REF, Reply, seed, small_pdf

from scripts import checkpoint
from scripts.monitor import feeds, measurement, pdf, report
from scripts.monitor.model import Batch, Evidence, reference
from scripts.monitor.sources import cellar, meetings, register, rss, tracker
from scripts.monitor.store import Store

DAYS = [f"2026-11-{d:02d}T10:00:00+00:00" for d in range(1, 10)]
RSS = Evidence("rss", rss.ROOT + rss.FEEDS["public"], "g", "Exact PDF listing in published feed")


def stored(store, word):
    """Stored document headers (file key, page) that contain a word."""
    return [
        (r["key"], r["page"])
        for r in store.db.execute("SELECT key,page,text FROM pages ORDER BY key,page")
        if word in r["text"]
    ]


class Download:
    def __init__(self, batch, data):
        self.batch, self.data, self.urls = batch, data, []

    def get(self, source, url, accept, limit):
        self.urls.append(url)
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")
        self.addCleanup(self.s.db.close)

    def listing(self, day, access, ev=PROOF, partial=False, url=PDF):
        b = Batch(observed=DAYS[day])
        b.document(REF, ev, access=access, listed_pdf=True)
        b.language(REF, "en", ev, access, url=url, published_partial=partial)
        b.relate("case_document", CASE, REF.key, ev)
        self.s.apply(b)
        return b

    @property
    def lang(self):
        return self.s.view()["language"][REF.key + "@en"]

    def test_dated_replay_conflict_and_unknown(self):
        self.listing(2, "not_public")
        self.listing(3, "public", RSS)
        self.listing(0, "not_public")
        self.listing(4, "unknown")
        self.assertEqual(self.lang["url"], PDF)
        self.assertEqual(self.lang["access_evidence"]["source"], "rss")
        self.assertEqual(
            {r["access"] for r in self.lang["access_observations"]}, {"public", "not_public"}
        )
        self.assertEqual(
            len(self.s.db.execute("SELECT * FROM access_log WHERE kind='version'").fetchall()), 3
        )

    def test_explicit_version_and_matching_translation_share_publication_evidence(self):
        self.listing(0, "not_public")
        b = Batch(observed=DAYS[1])
        b.document(REF, RSS, access="public")
        b.language(REF, "en", RSS, access="public", url=PDF)
        self.s.apply(b)
        self.assertEqual(self.s.view()["version"][REF.key]["access"], "public")
        self.assertEqual(self.lang["url"], PDF)

    def test_unchanged_feed_cannot_reopen_withdrawal(self):
        self.listing(1, "public", RSS)
        self.listing(2, "not_public")
        self.listing(3, "public", RSS)
        self.assertEqual(self.lang["access"], "not_public")
        self.assertNotIn("url", self.lang)

    def test_redaction_purges_header_even_at_same_url(self):
        b = self.listing(0, "public")
        pdf.index(self.s, Download(b, small_pdf(["PrivateOld"])), [REF.key])
        self.assertTrue(stored(self.s, "PrivateOld"))
        self.listing(1, "partial")
        self.assertFalse(stored(self.s, "PrivateOld"))
        self.assertNotIn("url", self.lang)
        b = self.listing(2, "partial", partial=True)
        pdf.auto_index(self.s, Download(b, small_pdf(["PublishedSlice", "NextPage"])), [CASE], 2)
        # Only the published slice's first page (its header) is kept.
        self.assertEqual(stored(self.s, "PublishedSlice"), [(REF.key + "@en", 1)])
        self.assertFalse(stored(self.s, "NextPage"))
        self.assertFalse(stored(self.s, "PrivateOld"))
        self.assertEqual(self.lang["access"], "partial")

    def test_old_file_does_not_return_after_withdrawal(self):
        self.listing(1, "public")
        self.s.apply(seed(Batch(observed=DAYS[2]), "not_public"))
        self.s.apply(seed(Batch(observed=DAYS[3]), "public"))
        self.assertNotIn("url", self.lang)
        b = self.listing(4, "public")
        self.assertEqual(pdf.auto_index(self.s, Download(b, small_pdf(["Restored"])), [CASE]), 1)
        self.assertEqual(stored(self.s, "Restored"), [(REF.key + "@en", 1)])

    def test_mismatched_language_link_and_technical_failures(self):
        self.listing(1, "public", url=PDF.replace("/en/", "/da/"))
        self.assertNotIn("url", self.lang)
        b = self.listing(2, "public")
        failure = Download(b, ValueError("HTTP 503"))
        self.assertEqual(pdf.auto_index(self.s, failure, [CASE]), 1)
        self.assertEqual(pdf.auto_index(self.s, failure, [CASE]), 0)
        self.assertEqual(self.lang["access"], "public")
        b.observed = DAYS[3]
        self.assertEqual(pdf.auto_index(self.s, Download(b, small_pdf(["Good"])), [CASE]), 1)

    def test_pending_revision_precedes_a_cooled_down_failure(self):
        batch = self.listing(0, "public")
        pdf.auto_index(self.s, Download(batch, ValueError("HTTP 406")), [CASE], limit=1)
        rev = reference("ST 78 2026 REV 2")
        batch = seed(Batch(observed=DAYS[2]), ref=rev)
        url = PDF.replace("REV-1", "REV-2")
        batch.language(rev, "en", PROOF, "public", url=url)
        self.s.apply(batch)
        client = Download(batch, small_pdf(["SecondRevision"]))
        pdf.auto_index(self.s, client, [CASE], limit=1)
        self.assertEqual(client.urls, [url])

    def test_register_published_extract_only(self):
        html = b"""<html><span class="results">1</span><li class="gsc-public-register__result-item">
        <header><strong>ST 78 2026 REV 1 - NOTE</strong></header><div><p>Procurement</p></div>
        <small>Partially accessible</small><a href="https://data.consilium.europa.eu/doc/document/ST-78-2026-REV-1-EXT-1/en/pdf">Public version</a>
        </li></html>"""
        b = Batch(observed=DAYS[0])
        register.search(b, Reply(html), CASE, "DocumentNumber", "78/26", {REF.key}, [], 1)
        self.s.apply(b)
        c = Download(b, small_pdf(["PublishedExtract"]))
        self.assertEqual(pdf.auto_index(self.s, c, [CASE]), 1)
        self.assertTrue(c.urls[0].endswith("-EXT-1/en/pdf"))
        self.assertEqual(stored(self.s, "PublishedExtract"), [(REF.key + " EXT 1@en", 1)])

    def test_review_survives_import_and_preserves_candidates(self):
        b = seed(Batch(observed=DAYS[0]))
        b.add("meeting", "m", PROOF, date="2026-11-07", title="Coreper")
        b.relate("case_meeting", CASE, "m", PROOF, "possible")
        self.s.apply(b)
        key = json.dumps(["case_meeting", CASE, "m"], separators=(",", ":"))
        self.s.review(key, "approved", "reviewer", "Agenda names the file", DAYS[1])
        self.s.apply(b)
        self.assertEqual(report.relations(self.s.view(), "case_meeting")[0]["confidence"], "confirmed")
        self.s.review(key, "rejected", "reviewer", "Different meeting", DAYS[2])
        self.assertEqual(report.relations(self.s.view(), "case_meeting"), [])
        self.assertEqual(report.coverage(self.s.view(), CASE)["no_meeting_bases"], 1)
        self.s.review(key, "reset", "reviewer", "Review reopened", DAYS[3])
        self.assertEqual(report.relations(self.s.view(), "case_meeting")[0]["confidence"], "possible")

    def test_multipart_and_overlapping_case_batch(self):
        manifest = (
            "http://publications.europa.eu/resource/cellar/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.0001.02"
        )
        rows = [
            {
                "alias": cellar.RESOURCE + "comnat/COM_2023_0258_FIN",
                "lang": cellar.RESOURCE + "authority/language/ENG",
                "manifest": manifest,
                "item": manifest + "/DOC_" + str(i),
            }
            for i in (2, 1)
        ]
        b = Batch(observed=DAYS[0])
        for case in (CASE, OTHER):
            cellar.read_items(b, rows, case)
        self.s.apply(b)
        c = Download(b, small_pdf(["ComponentWord"]))
        self.assertEqual(pdf.auto_index(self.s, c, [CASE, OTHER], limit=1), 1)
        self.assertEqual(pdf.auto_index(self.s, c, [CASE, OTHER], limit=4), 1)
        self.assertEqual(pdf.auto_index(self.s, c, [CASE, OTHER], limit=4), 0)
        self.assertEqual(
            {(key.partition("#")[2] or "DOC_1", page) for key, page in stored(self.s, "ComponentWord")},
            {("DOC_1", 1), ("DOC_2", 1)},
        )
        self.assertEqual(len(set(c.urls)), 2)

    def test_legacy_index_migrates_without_redownload(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "state.sqlite"
            old = Store(db)
            b = seed(Batch(observed=DAYS[1]))
            b.language(REF, "en", PROOF, "public", url=PDF)
            old.apply(b)
            pdf.index(old, Download(b, small_pdf(["Migrated"])), [REF.key])
            old.db.execute("DROP TABLE access_log")
            old.db.execute("PRAGMA user_version=0")
            old.db.commit()
            old.db.close()
            migrated = Store(db)
            self.addCleanup(migrated.db.close)
            self.assertEqual(stored(migrated, "Migrated"), [(REF.key + "@en", 1)])
            self.assertEqual(pdf.auto_index(migrated, Download(b, ValueError("network")), [CASE]), 0)


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")
        self.addCleanup(self.s.db.close)
        feeds.schema(self.s.db)

    def record(self, n, rows):
        with self.s.db:
            return feeds.record(self.s.db, "documents", DAYS[n], rows)

    def test_unrelated_guid_turnover_access_and_source_clock(self):
        a = ("g1", "ST 1/2025", "ST 1/2025 INIT", "not_public", "2033-01-01")
        b = ("g2", "ST 2/2026", "ST 2/2026 INIT", "unknown", "")
        c = ("g3", "ST 1/2025", "ST 1/2025 ADD 1", "public", "2025-02-03")
        self.assertIsNone(self.record(0, [a, b])["overlap"])
        w = self.record(1, [(*a[:3], "public", a[4]), c])
        self.assertEqual((w["overlap"], w["new_bases"], w["new_versions"]), (1, [], [c[2]]))
        self.assertEqual(w["access_changes"], [(a[2], "not_public", "public")])
        self.assertEqual(w["members"][0]["source_updated"], "2033-01-01")
        self.assertEqual(w["guid_observations"]["g1"], [feeds.instant(DAYS[0]), feeds.instant(DAYS[1])])
        self.assertEqual(self.record(1, [a, b]), w)
        self.assertIn("no_overlap", self.record(2, [b])["issues"])

    def test_cross_feed_transition_and_simultaneous_conflict(self):
        db = self.s.db

        def sample(run, ld, lpd):
            ws = [
                feeds.record(db, feed, DAYS[run], [(guid, "ST 1/2025", version, access, "")])
                for feed, (guid, version, access) in (("documents", ld), ("public", lpd))
            ]
            return feeds.across_feeds(db, run, ws)

        key = "ST 1/2025 INIT"
        other = "ST 8/2026 INIT"
        sample(1, ("g1", key, "not_public"), ("x", other, "public"))
        changed = sample(2, ("x", other, "unknown"), ("new", key, "public"))
        self.assertEqual(changed["changes"], [(key, "not_public", "public")])
        conflict = sample(3, ("g1", key, "not_public"), ("new", key, "public"))
        self.assertEqual(conflict["conflicts"], {key: ["not_public", "public"]})
        self.assertEqual(conflict["changes"], [])

    def test_invalid_window_is_logged_but_not_baseline(self):
        a = ("a", "", "", "unknown", "")
        self.record(0, [a])
        self.assertIn("missing_or_duplicate_guid", self.record(1, [a, a])["issues"])
        self.assertIn("empty_feed", self.record(2, [])["issues"])
        self.assertEqual(self.record(3, [a])["previous"], feeds.instant(DAYS[0]))

    def test_other_dossier_and_keywords_do_not_confirm_customs(self):
        from scripts.monitor.studies import CUSTOMS, STUDIES

        xml = b"<rss><channel><item><guid>unrelated</guid><title>ST 9 2025 INIT</title><description>Customs reform 2023/0157(COD)</description></item></channel></rss>"
        b = Batch()
        _, terms, bodies = STUDIES[CUSTOMS]
        rss.feed(b, Reply(xml), "documents", CUSTOMS, terms, bodies, set(), {}, date(2026, 11, 1))
        self.assertFalse(b.facts)
        self.assertEqual(len(rss.members(rss.read(Reply(xml), "documents"))), 1)


class HistoryTests(unittest.TestCase):
    def test_pagination_marker_and_repeated_page(self):
        class Paged:
            def __init__(self):
                self.urls = []

            def json(self, source, url, accept):
                self.urls.append(url)
                return {
                    "results": {
                        "bindings": [
                            {"alias": {"value": cellar.RESOURCE + "consil/ST_" + str(i)}}
                            for i in range(3)
                        ]
                    }
                }

        b, client = Batch(), Paged()
        with patch.dict(cellar.QUERIES, {"identifiers": "?node owl:sameAs ?alias"}, clear=True):
            cellar.collect(b, client, CASE, page_size=2, max_pages=2)
        self.assertEqual(b.checks[-1]["status"], "failed")
        self.assertIn("OFFSET+2", client.urls[1])
        with patch.dict(cellar.QUERIES, {"identifiers": "?node owl:sameAs ?alias"}, clear=True):
            cellar.collect(b, client, CASE, page_size=2, max_pages=1)
        self.assertEqual(b.checks[-1]["status"], "partial")

    def test_xml_scopes_top_level_and_preserves_untyped_events(self):
        ref = "2026_1234"
        doc = cellar.RESOURCE + "procedure/" + ref
        xml = f"""<NOTICE><DOSSIER><REFERENCE_PROCEDURE><VALUE>2026/1234/COD</VALUE></REFERENCE_PROCEDURE></DOSSIER>
        <EVENT><SAMEAS><URI><TYPE>procedure-event</TYPE><IDENTIFIER>{ref}.work</IDENTIFIER></URI></SAMEAS>
        <EVENT_LEGAL_DATE><VALUE>2026-01-01</VALUE></EVENT_LEGAL_DATE>
        <EVENT_LEGAL_PART_OF_DOSSIER><SAMEAS><URI><VALUE>{doc}</VALUE></URI></SAMEAS></EVENT_LEGAL_PART_OF_DOSSIER>
        <EMBEDDED_NOTICE><EVENT_LEGAL_DOCUMENT_REFERENCE><VALUE>ST 1 2026 INIT</VALUE></EVENT_LEGAL_DOCUMENT_REFERENCE></EMBEDDED_NOTICE>
        </EVENT></NOTICE>"""
        b = Batch()
        tracker.xml_identifiers(b, Reply(xml.encode()), CASE)
        self.assertEqual([(k, d["event_type"]) for k, _, _, d in b.facts], [("event", "unknown")])
        self.assertEqual(b.checks[-1]["untyped"], 1)
        with self.assertRaises(ValueError):
            tracker.xml_identifiers(Batch(), Reply(xml.encode()), OTHER)

    def test_meeting_links_only_for_the_recorded_event(self):
        b = seed(Batch())
        extra = reference("ST 9 2026 COR 1")
        b.document(extra, PROOF)
        b.relate("case_document", CASE, extra.key, PROOF)
        for anchor, typ in (("m", "DELIB_COREPER_byCONSIL"), ("decision", "PUB_OJ")):
            b.add("event", anchor, PROOF, case=CASE, date="2026-05-10", event_type=typ)
        b.relate("event_document", "m", REF.key, PROOF)
        b.relate("event_document", "decision", extra.key, PROOF)
        meetings.from_events(b, CASE)
        s = Store(":memory:")
        self.addCleanup(s.db.close)
        s.apply(b)
        self.assertEqual({r["right"] for r in report.relations(s.view(), "meeting_document")}, {REF.key})
        self.assertEqual(report.coverage(s.view(), CASE)["no_meeting_bases"], 1)

    def test_checkpoint_rejects_deleted_or_corrupt_history(self):
        run = {
            "id": 11,
            "head_branch": "main",
            "head_repository": {"full_name": "o/r"},
            "workflow_id": 5,
            "event": "schedule",
        }

        def listing(path, field):
            if field == "artifacts":
                return []
            return [run]

        with (
            patch.object(checkpoint, "api", return_value={"id": 5}),
            patch.object(checkpoint, "pages", side_effect=listing),
            self.assertRaisesRegex(ValueError, "missing"),
        ):
            checkpoint.restore("o/r", "main", Path("."))
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "monitor.sqlite"
            db.write_bytes(b"incomplete")
            with self.assertRaises(sqlite3.DatabaseError):
                checkpoint.verify(db)

    def test_checkpoint_validates_workflow_and_lineage(self):
        good = {
            "id": 12,
            "head_branch": "main",
            "head_repository": {"full_name": "o/r"},
            "workflow_id": 5,
            "event": "schedule",
        }
        foreign = {**good, "id": 13, "event": "pull_request"}

        def api(path):
            return {"id": 5} if "workflows" in path else foreign if path.endswith("/13") else good

        def listing(path, field):
            if field == "workflow_runs":
                return [good]
            return [
                {
                    "name": f"phase-1b-state-{i}-1",
                    "expired": False,
                    "workflow_run": {
                        "id": i,
                        "head_branch": "main",
                        "repository_id": 7,
                        "head_repository_id": 7,
                    },
                }
                for i in (13, 12)
            ]

        with (
            patch.object(checkpoint, "api", side_effect=api),
            patch.object(checkpoint, "pages", side_effect=listing),
            patch.object(checkpoint.subprocess, "run") as download,
            patch.object(checkpoint, "verify", return_value={"12"}),
        ):
            checkpoint.restore("o/r", "main", Path("."))
            self.assertIn("phase-1b-state-12-1", download.call_args.args[0])
            with (
                patch.object(checkpoint, "verify", return_value=set()),
                self.assertRaisesRegex(ValueError, "omits"),
            ):
                checkpoint.restore("o/r", "main", Path("."))

    def test_dates_not_credited_twice_and_failures_visible(self):
        with tempfile.TemporaryDirectory() as t:
            s = Store(Path(t) / "state.sqlite")
            self.addCleanup(s.db.close)
            with patch.object(measurement.Client, "get", side_effect=ValueError("offline")):
                one = measurement.collect(s, Path(t) / "one", 0)
                two = measurement.collect(s, Path(t) / "two", 0)
            self.assertFalse(one["complete"])
            self.assertEqual(two["complete_weekdays"], [])
            self.assertLessEqual(len(two["observed_weekdays"]), 1)
            self.assertIn("missing_document_feed", two["gaps"])
            self.assertEqual(len(two["history"]), 2)
            self.assertGreater(len(two["problems"]), 1)
            self.assertTrue((Path(t) / "two/report.md").is_file())


class Files:
    """Answers each URL with its own response; records the requested URLs."""

    def __init__(self, batch, answers):
        self.batch, self.answers, self.urls = batch, answers, []

    def get(self, source, url, accept, limit):
        self.urls.append(url)
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


DA_PDF = PDF.replace("/en/", "/da/")
HEADER = "\n".join(["From: General Secretariat of the Council", "To: Delegations",
                     "Subject: Synthetic procurement rules"])


class HeaderProcessingTests(unittest.TestCase):
    """Only the first page is kept, and a Danish copy is read only when the English one gives no header."""

    def setUp(self):
        self.s = Store(":memory:")
        self.addCleanup(self.s.db.close)

    def publish(self, day, en="public"):
        b = Batch(observed=DAYS[day])
        b.document(REF, PROOF, access="public", listed_pdf=True)
        if en:
            b.language(REF, "en", PROOF, en, url=PDF)
        b.language(REF, "da", PROOF, "public", url=DA_PDF)
        b.relate("case_document", CASE, REF.key, PROOF)
        self.s.apply(b)
        return b

    def status(self, lang):
        row = self.s.db.execute("SELECT status,detail FROM indexed WHERE key=?", (f"{REF.key}@{lang}",)).fetchone()
        return tuple(row) if row else None

    def test_danish_copy_not_downloaded_when_english_gives_the_header(self):
        b = self.publish(0)
        client = Files(b, {PDF: small_pdf([HEADER, "Second page text"])})
        self.assertEqual(pdf.auto_index(self.s, client, [CASE]), 1)
        self.assertEqual(client.urls, [PDF])
        self.assertEqual(self.status("da")[0], pdf.NOT_NEEDED)
        self.assertEqual(stored(self.s, "Synthetic procurement"), [(REF.key + "@en", 1)])
        self.assertFalse(stored(self.s, "Second page"))
        skipped = [c for c in b.checks if c["status"] == pdf.NOT_NEEDED]
        self.assertEqual([c["copies"] for c in skipped], [1])
        # Later batches neither download the Danish copy nor record it again.
        later = Files(b, {})
        self.assertEqual(pdf.auto_index(self.s, later, [CASE]), 0)
        self.assertEqual(later.urls, [])
        self.assertEqual(len([c for c in b.checks if c["status"] == pdf.NOT_NEEDED]), 1)

    def test_danish_copy_read_in_the_same_batch_when_english_has_no_subject(self):
        b = self.publish(0)
        client = Files(b, {PDF: small_pdf(["Annex table"]), DA_PDF: small_pdf(["Bilag"])})
        self.assertEqual(pdf.auto_index(self.s, client, [CASE]), 2)
        self.assertEqual(client.urls, [PDF, DA_PDF])
        self.assertEqual(self.status("da")[0], "indexed")

    def test_danish_copy_read_when_english_download_fails(self):
        b = self.publish(0)
        client = Files(b, {PDF: ValueError("HTTP 503"), DA_PDF: small_pdf([HEADER])})
        self.assertEqual(pdf.auto_index(self.s, client, [CASE]), 2)
        self.assertEqual(self.status("en")[0], "download_error")
        self.assertEqual(self.status("da")[0], "indexed")

    def test_batch_limit_defers_the_danish_decision(self):
        b = self.publish(0)
        client = Files(b, {PDF: small_pdf(["No labelled heading"]), DA_PDF: small_pdf([HEADER])})
        self.assertEqual(pdf.auto_index(self.s, client, [CASE], limit=1), 1)
        self.assertEqual((client.urls, self.status("da")), ([PDF], None))
        self.assertEqual(pdf.auto_index(self.s, client, [CASE], limit=1), 1)
        self.assertEqual(client.urls, [PDF, DA_PDF])

    def test_withdrawn_english_copy_brings_back_the_danish_copy(self):
        b = self.publish(0)
        pdf.auto_index(self.s, Files(b, {PDF: small_pdf([HEADER])}), [CASE])
        self.assertEqual(self.status("da")[0], pdf.NOT_NEEDED)
        b = self.publish(1, en="not_public")
        # The English header it relied on is gone, and so is the decision about the Danish copy.
        self.assertIsNone(self.status("en"))
        self.assertIsNone(self.status("da"))
        client = Files(b, {DA_PDF: small_pdf(["Dansk"])})
        self.assertEqual(pdf.auto_index(self.s, client, [CASE]), 1)
        self.assertEqual(client.urls, [DA_PDF])
        self.assertEqual(self.status("da")[0], "indexed")

    def test_stored_danish_header_is_kept(self):
        b = self.publish(0, en=None)
        pdf.auto_index(self.s, Files(b, {DA_PDF: small_pdf(["Dansk hoved"])}), [CASE])
        self.assertEqual(self.status("da")[0], "indexed")
        b = self.publish(1)
        client = Files(b, {PDF: small_pdf([HEADER])})
        pdf.auto_index(self.s, client, [CASE])
        self.assertEqual(client.urls, [PDF])
        self.assertEqual(self.status("da")[0], "indexed")
        self.assertTrue(stored(self.s, "Dansk hoved"))

    def test_header_subject_matches_the_web_parser(self):
        self.assertEqual(pdf.header_subject(HEADER), "Synthetic procurement rules")
        wrapped = "Subject:   Proposal for a Regulation\n          on synthetic procurement\n\nBody"
        self.assertEqual(pdf.header_subject(wrapped), "Proposal for a Regulation on synthetic procurement")
        self.assertEqual(pdf.header_subject("Vedr.: Forslag til forordning"), "Forslag til forordning")
        self.assertIsNone(pdf.header_subject("No heading at all"))
        self.assertEqual(pdf.english_copy("ST 1 2026 INIT@da#DOC_2"), "ST 1 2026 INIT@en#DOC_2")
        self.assertIsNone(pdf.english_copy("ST 1 2026 INIT@en"))

