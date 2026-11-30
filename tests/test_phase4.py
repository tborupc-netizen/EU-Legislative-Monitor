"""Synthetic phase 4 tests without network or database: identifiers, identity, mail and timing."""

import io
import json
import unittest
from datetime import UTC, date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

try:
    import psycopg  # noqa: F401
except ImportError:  # The phase 1B regression job installs only requirements.txt.
    raise unittest.SkipTest("Phase 4 tests require requirements-postgres.txt") from None

from scripts.backend.identifiers import InvalidIdentifier, com_alias, normalize
from scripts.backend.mail import MailSettings, MemoryTransport, Message, ResendTransport
from scripts.backend.notifications import Lookup, describe, render_digest
from scripts.backend.production import COPENHAGEN, EARLIEST_LOCAL_HOUR, signatures
from scripts.backend.resolver import TechnicalFailure, Unidentified, identify
from scripts.monitor.http import SourceError
from scripts.monitor.model import Batch

VALID = {
    "2023/0156(COD)": ("procedure", "2023/0156(COD)"),
    " 2023/156 (cod) ": ("procedure", "2023/0156(COD)"),
    "COD/2023/0156": ("procedure", "2023/0156(COD)"),
    "COD 2023/156": ("procedure", "2023/0156(COD)"),
    "2023/0156/COD": ("procedure", "2023/0156(COD)"),
    "2023_156": ("procedure_ref", "2023_156"),
    "2023_0156": ("procedure_ref", "2023_156"),
    "COM(2023) 258 final": ("COM", "COM 258/2023 FINAL"),
    "COM(2023)258": ("COM", "COM 258/2023 FINAL"),
    "KOM(2023) 258 endelig": ("COM", "COM 258/2023 FINAL"),
    "kom (2026) 590": ("COM", "COM 590/2026 FINAL"),
    "COM/2023/0258/FINAL": ("COM", "COM 258/2023 FINAL"),
    "COM 40/2031 FINAL": ("COM", "COM 40/2031 FINAL"),
    "52023PC0258": ("CELEX", "52023PC0258"),
    "CELEX:52023PC0258": ("CELEX", "52023PC0258"),
    "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52023PC0258": ("CELEX", "52023PC0258"),
    "https://eur-lex.europa.eu/legal-content/DA/ALL/?uri=CELEX%3A52021PC0206": ("CELEX", "52021PC0206"),
    "https://eur-lex.europa.eu/legal-content/EN/HIS/?uri=COM:2023:258:FIN": ("COM", "COM 258/2023 FINAL"),
    "https://eur-lex.europa.eu/procedure/EN/2023_156": ("procedure_ref", "2023_156"),
    "https://law-tracker.europa.eu/procedure/2026_265?lang=en": ("procedure_ref", "2026_265"),
}
INVALID = [
    "",
    "x" * 401,
    "hello",
    "COM/2023",
    "https://example.org/?uri=CELEX:52023PC0258",
    "http://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52023PC0258",
    "https://eur-lex.europa.eu.evil.example/legal-content/EN/TXT/?uri=CELEX:52023PC0258",
    "https://user@eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52023PC0258",
    "https://eur-lex.europa.eu/search.html?text=x",
    "javascript:alert(1)",
    "2023/0156(COD); DROP TABLE x",
    "XYZ/2023/0156",
]


class Identifiers(unittest.TestCase):
    def test_supported_formats(self):
        for raw, expected in VALID.items():
            with self.subTest(raw=raw):
                got = normalize(raw)
                self.assertEqual((got.scheme, got.value), expected)

    def test_rejects_untrusted_input(self):
        for raw in INVALID:
            with self.subTest(raw=raw), self.assertRaises(InvalidIdentifier):
                normalize(raw)

    def test_cellar_alias_is_zero_padded(self):
        self.assertEqual(com_alias("COM 258/2023 FINAL"), "comnat/COM_2023_0258_FIN")


class FakeClient:
    """Canned official responses keyed by endpoint. Records every URL."""

    def __init__(self, batch, tracker=None, alias_rows=(), identity_rows=(), fail=None):
        self.batch = batch
        self.urls = []
        self.tracker = tracker
        self.alias_rows = list(alias_rows)
        self.identity_rows = list(identity_rows)
        self.fail = fail

    def json(self, source, url, accept="application/json"):
        self.urls.append(url)
        parts = urlsplit(url)
        assert parts.scheme == "https" and parts.hostname in (
            "law-tracker.europa.eu",
            "publications.europa.eu",
        )
        if self.fail == source:
            self.batch.check(source, url, "failed", http=503, error="HTTP Error 503")
            raise SourceError("HTTP Error 503")
        if source == "tracker":
            if self.tracker is None:
                self.batch.check(source, url, "failed", http=400, error="HTTP Error 400")
                raise SourceError("HTTP Error 400")
            return self.tracker
        query = parse_qs(parts.query)["query"][0]
        rows = self.alias_rows if "?relation" in query else self.identity_rows
        return {"results": {"bindings": [{k: {"value": v} for k, v in r.items()} for r in rows]}}


TRACKED = {
    "noticeHeader": {"reference": "2023/0156(COD)", "title": "Union Customs Code", "titleShort": "Toldreform"},
    "responsibleInstitutions": [
        {"header": "Council of the European Union", "properties": [{"value": "Working Party on Customs Union"}]}
    ],
}
IDENTITY = [
    {"procedure": "2023/0156/COD", "alias": "http://publications.europa.eu/resource/celex/52023PC0258",
     "status": "http://x/PROP_ADOPTED"},
    {"procedure": "2023/0156/COD", "alias": "http://publications.europa.eu/resource/comnat/COM_2023_0258_FIN"},
]


class Resolver(unittest.TestCase):
    def resolve(self, raw, **kw):
        batch = Batch()
        client = FakeClient(batch, **kw)
        return identify(normalize(raw), client, batch), client

    def test_formats_converge_on_one_procedure(self):
        alias = [{"procedure": "2023/0156/COD", "relation": "initiated"}]
        for raw in ("COM(2023) 258", "CELEX:52023PC0258", "COD/2023/0156", "2023_156"):
            with self.subTest(raw=raw):
                found, client = self.resolve(raw, tracker=TRACKED, alias_rows=alias, identity_rows=IDENTITY)
                self.assertEqual(
                    (found.case, found.celex, found.com, found.status),
                    ("2023/0156(COD)", "52023PC0258", "COM 258/2023 FINAL", "PROP_ADOPTED"),
                )
                self.assertEqual(found.bodies, ["Working Party on Customs Union"])
                self.assertTrue(all("2023_156" in u or "COM_2023_0258" in u or "52023PC0258" in u
                                    for u in client.urls))

    def test_unidentified_and_ambiguous(self):
        with self.assertRaisesRegex(Unidentified, "findes ikke"):
            self.resolve("COM(2099) 1")
        rows = [{"procedure": "2023/0156/COD", "relation": "part_of"},
                {"procedure": "2023/0157/COD", "relation": "part_of"}]
        with self.assertRaisesRegex(Unidentified, "flere procedurer"):
            self.resolve("CELEX:32099R0001", alias_rows=rows)
        with self.assertRaises(Unidentified):
            self.resolve("2099/9999(COD)")

    def test_conflicting_sources_are_not_accepted(self):
        other = {**TRACKED, "noticeHeader": {"reference": "2024/0001(COD)"}}
        with self.assertRaisesRegex(Unidentified, "anden procedure"):
            self.resolve("COD/2023/0156", tracker=other, identity_rows=IDENTITY)

    def test_transport_failure_is_technical(self):
        with self.assertRaises(TechnicalFailure):
            self.resolve("COD/2023/0156", fail="tracker")
        with self.assertRaises(TechnicalFailure):
            self.resolve("COM(2023) 258", fail="cellar")


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Opener:
    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        if isinstance(self.outcome, tuple):
            code, name = self.outcome
            raise HTTPError(request.full_url, code, name, {}, io.BytesIO(json.dumps({"name": name}).encode()))
        return FakeResponse(json.dumps({"id": self.outcome}).encode())


MESSAGE = Message("digest-u-2026-12-01", "Monitor <monitor@example.invalid>", "a@example.invalid",
                  "Emne", "<p>x</p>", "x")


class Resend(unittest.TestCase):
    def test_request_shape_and_idempotency_key(self):
        opener = Opener("re-id-1")
        result = ResendTransport("re_test_not_a_secret", opener).send(MESSAGE)
        self.assertEqual((result.status, result.provider_id), ("sent", "re-id-1"))
        request = opener.requests[0]
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        self.assertEqual(request.get_header("Idempotency-key"), MESSAGE.key)
        body = json.loads(request.data)
        self.assertEqual((body["to"], body["text"]), (["a@example.invalid"], "x"))

    def test_outcomes(self):
        cases = {
            ("concurrent", (409, "concurrent_idempotent_requests")): "ambiguous",
            ("payload", (409, "invalid_idempotent_request")): "failed",
            ("validation", (422, "validation_error")): "failed",
            ("rate", (429, "rate_limit_exceeded")): "retry",
            ("server", (500, "application_error")): "ambiguous",
            ("timeout", TimeoutError("timed out")): "ambiguous",
            ("network", URLError("reset")): "ambiguous",
        }
        for (name, outcome), expected in cases.items():
            with self.subTest(name):
                self.assertEqual(ResendTransport("re_x", Opener(outcome)).send(MESSAGE).status, expected)

    def test_memory_transport_deduplicates_keys(self):
        t = MemoryTransport()
        first, second = t.send(MESSAGE), t.send(MESSAGE)
        self.assertEqual(first.provider_id, second.provider_id)
        self.assertEqual(len(t.sent), 1)


class Settings(unittest.TestCase):
    def test_send_requires_explicit_production_switch(self):
        env = {"MONITOR_MAIL_MODE": "send", "MAIL_FROM": "m@example.invalid", "APP_BASE_URL": "https://a.example"}
        self.assertEqual(MailSettings.from_env(env=env).mode, "dry-run")
        enabled = {**env, "MONITOR_PRODUCTION_EMAILS": "enabled"}
        with self.assertRaisesRegex(ValueError, "RESEND_API_KEY"):
            MailSettings.from_env(env=enabled)
        self.assertEqual(MailSettings.from_env(env={**enabled, "RESEND_API_KEY": "re_dummy"}).mode, "send")
        self.assertEqual(MailSettings.from_env(env={}).mode, "dry-run")
        with self.assertRaises(ValueError):
            MailSettings.from_env(env={"APP_BASE_URL": "javascript:alert(1)"})
        with self.assertRaises(ValueError):
            MailSettings.from_env(env={**enabled, "RESEND_API_KEY": "re_dummy", "MAIL_FROM": ""})


class Timing(unittest.TestCase):
    def test_two_utc_triggers_cover_summer_and_winter_time(self):
        for when, hour in (
            (datetime(2026, 1, 15, 4, 23, tzinfo=UTC), 5),
            (datetime(2026, 1, 15, 5, 23, tzinfo=UTC), 6),
            (datetime(2026, 7, 15, 4, 23, tzinfo=UTC), 6),
            (datetime(2026, 7, 15, 5, 23, tzinfo=UTC), 7),
            (datetime(2026, 3, 29, 4, 23, tzinfo=UTC), 6),
            (datetime(2026, 10, 25, 4, 23, tzinfo=UTC), 5),
        ):
            self.assertEqual(when.astimezone(COPENHAGEN).hour, hour)
        self.assertEqual(EARLIEST_LOCAL_HOUR, 6)

    def test_alert_signatures_ignore_single_file_errors(self):
        report = {
            "problems": [
                {"source": "pdf", "status": "download_error"},
                {"source": "tracker", "status": "failed", "case": "2023/0156(COD)"},
            ],
            "gaps": ["documents: zero_overlap"],
        }
        found = signatures(report, {"processed": {"X": "failed"}})
        self.assertEqual(
            sorted(found),
            ["gap:documents: zero_overlap", "requests_failed", "tracker:failed:2023/0156(COD):"],
        )


class StaticLookup(Lookup):
    def __init__(self):
        pass

    def case(self, case_id):
        return {"title": "Forslag <b>titel</b>", "short_title": "Toldreform", "terms": [case_id]}


class Rendering(unittest.TestCase):
    def test_html_is_escaped_and_text_has_the_same_facts(self):
        settings = MailSettings("dry-run", None, "https://monitor.example", None, None)
        version = {
            "version_id": "ST 1/2026 REV 1",
            "base_id": "ST 1/2026",
            "label": "REV 1",
            "access": "public",
            "source_url": None,
            "subject": "Provisional agenda",
            "title": "<script>alert(1)</script> Note",
            "files": [("da", "https://data.consilium.europa.eu/doc/document/ST-1-2026-REV-1/da/pdf", "main")],
            "editions": {"da": "public", "en": "not_public", "fr": "unknown"},
        }
        meeting = {"id": "m", "body": "Coreper II", "date": date(2026, 12, 3), "status": "cancelled",
                   "url": "https://www.consilium.europa.eu/en/meetings/mpo/2026/12/x/", "confidence": "confirmed"}
        items = {
            "2023/0156(COD)": [
                {"type": "new_revision", "label": "Ny revision", "category": "versions", "version": version, "row": 1},
                {"type": "meeting_cancelled", "label": "Mødet er aflyst", "category": "meetings",
                 "meeting": meeting, "old": None, "new": "cancelled", "row": 2},
            ]
        }
        subject, page, text = render_digest(items, StaticLookup(), settings, date(2026, 12, 1), ["Note"])
        self.assertIn("2 ændringer i 1 sag", subject)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        for needle in ("ST 1/2026 REV 1", "Provisional agenda", "Offentliggjorte PDF-udgaver: DA",
                       "Sprog i metadata: 3", "AFLYST", "Coreper II", "/sag/2023%2F0156%28COD%29?fane=dokumenter",
                       "https://data.consilium.europa.eu/doc/document/ST-1-2026-REV-1/da/pdf",
                       "DÆKNING OG BEGRÆNSNINGER", "robots.txt", "/indstillinger"):
            self.assertIn(needle, text, needle)
        self.assertIn('lang="da"', page)

    def test_lost_evidence_is_not_a_disclosure_change(self):
        self.assertIsNone(describe(None, "c", "access_changed", "ST 1/2026 INIT", "public", "unknown", ["da"]))
        self.assertIsNone(describe(None, "c", "unrelated_event", "x", None, None, ["da"]))


if __name__ == "__main__":
    unittest.main()


class ChangeDetection(unittest.TestCase):
    def test_agenda_items_and_new_case_links_are_events(self):
        from tempfile import TemporaryDirectory

        from scripts.monitor.model import Evidence, reference
        from scripts.monitor.store import Store

        ev = Evidence("tracker", "https://law-tracker.europa.eu/x", "a", "Synthetic")
        ref = reference("ST 5 2026 INIT")
        with TemporaryDirectory() as tmp:
            store = Store(tmp + "/s.sqlite")
            first = Batch(observed="2026-12-01T05:00:00+00:00")
            first.document(ref, ev, access="public")
            first.relate("case_document", "2023/0156(COD)", ref.key, ev, "probable")
            first.add("meeting", "event:x", ev, date="2026-12-03", agenda=["Item A"])
            store.apply(first)
            second = Batch(observed="2026-12-02T05:00:00+00:00")
            second.relate("case_document", "2023/0156(COD)", ref.key, ev, "confirmed")
            second.relate("case_document", "2026/0265(COD)", ref.key, ev, "confirmed")
            second.add("meeting", "event:x", ev, date="2026-12-03", agenda=["Item A", "Item B"],
                       agenda_versions=["CM 1/2026 INIT"])
            _, changes = store.apply(second)
            store.db.close()
        kinds = {(t, a, b) for t, _, a, b in changes}
        self.assertEqual(
            kinds,
            {
                ("case_document_link", None, "confirmed"),
                ("case_document_link", "probable", "confirmed"),
                ("new_agenda_item", "agenda", "Item B"),
                ("new_agenda_item", "agenda_versions", "CM 1/2026 INIT"),
            },
        )
