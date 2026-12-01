from unittest import TestCase

from scripts.monitor.model import Batch
from scripts.monitor.sources import document_feeds as rss
from scripts.monitor.store import Store
from scripts.monitor.targets import Study


CASE = "2023/0156(COD)"
STUDY = Study("52023PC0258", ["customs reform"], ["Working Party on Customs Union"], "COM(2023) 258")


def item(subject="", version="INIT", access="", link=""):
    xml = f"""<rss xmlns:a="http://www.w3.org/2005/Atom"><channel><item><guid>G</guid>
              <title>ST 42 2023 {version}</title><description>{subject}</description>
              <link>{link}</link><a:content>{access}</a:content><a:updated>2023-06-01</a:updated>
              </item></channel></rss>"""
    return rss.parse(xml.encode())[0]


class DocumentFeeds(TestCase):
    def setUp(self):
        self.matcher = rss.Matcher.build(CASE, STUDY, {"ST 42/2023 REV 2"}, "Revision of the Union Customs Code")

    def test_explicit_and_versioned_evidence(self):
        self.assertEqual(self.matcher.match(item(CASE))[0], "confirmed")
        self.assertEqual(self.matcher.match(item(version="REV 2"))[0], "confirmed")
        self.assertEqual(self.matcher.match(item(version="REV 3"))[0], "probable")
        self.assertIsNone(self.matcher.match(item("2023/0999(COD) customs reform")))

    def test_words_proposal_bodies_and_codes(self):
        matcher = rss.Matcher.build(CASE, STUDY, set(), codes=["UD"])
        self.assertEqual(matcher.match(item("KOM (2023) 0258"))[0], "probable")
        self.assertEqual(matcher.match(item("customs reform"))[0], "possible")
        self.assertIsNone(matcher.match(item("KOM(2023) 2581")))
        row = item("Working Party on Customs Union")
        self.assertIsNone(matcher.match(row))
        row["fields"]["category"] = ["UD"]
        self.assertEqual(matcher.match(row)[0], "possible")

    def test_disclosure_requires_evidence(self):
        self.assertEqual(item()["access"], "unknown")
        self.assertEqual(item(access="Indholdet er ikke tilgængeligt")["access"], "not_public")
        self.assertEqual(item(access="Partially accessible")["access"], "partial")
        self.assertEqual(item(link="https://data.consilium.europa.eu/doc/document/ST-99-2023-INIT/en/pdf")["access"], "unknown")
        with self.assertRaises(ValueError):
            rss.parse(b"<html/>")

    def test_dated_historical_series_and_declassification(self):
        for label in ("AD 96 2026 INIT", "XT 21057 2019 ADD 1", "ST 14221 2011 DCL 1"):
            xml = f"<rss><channel><item><title>{label}</title></item></channel></rss>"
            self.assertTrue(rss.parse(xml.encode())[0]["version"])

    def test_history_keeps_capture_time_and_withdrawal(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        batch = Batch(observed="2026-12-01T10:00:00+00:00")
        url = "https://data.consilium.europa.eu/doc/document/ST-42-2023-INIT/en/pdf"
        for when, row in [("2026-11-25T10:00:00+00:00", item(CASE, link=url)),
                          ("2026-11-26T10:00:00+00:00", item(CASE, access="Not public"))]:
            rss.project(batch, "en/LD", when, row, {CASE: self.matcher.match(row)})
        # A slower subject feed starts carrying the same old publication after withdrawal.
        mirror = item(CASE, link=url)
        rss.project(batch, "en/THMCOM", "2026-11-27T10:00:00+00:00", mirror, {CASE: self.matcher.match(mirror)})
        store.apply(batch)
        store.apply(batch)
        self.assertEqual(store.view()["version"]["ST 42/2023 INIT"]["access"], "not_public")
        self.assertNotIn("url", store.view()["language"]["ST 42/2023 INIT@en"])
        stamps = store.db.execute("SELECT DISTINCT substr(observed,1,10) FROM access_log ORDER BY 1").fetchall()
        self.assertEqual([r[0] for r in stamps], ["2026-11-25", "2026-11-26", "2026-11-27"])
