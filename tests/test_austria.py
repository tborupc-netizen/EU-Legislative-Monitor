import io
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock
from urllib.error import HTTPError

from scripts.monitor import wk_list
from scripts.monitor.austria_audit import summary
from scripts.monitor.model import Batch
from scripts.monitor.sources import austria
from scripts.monitor.store import Store

CASE = "2023/0156(COD)"
PATH = "/gegenstand/XXVII/EU/321"
URL = austria.ROOT + PATH + "?json=TRUE"


def record(label="RAT: WK 123/23", **fields):
    return {"document": {"text": label}, "classification": "LIMITE", "language": "englisch",
            "title": "A document", "date": "15.02.2023", "intranet": "N", "zitation": "321/EU",
            "interinst": {"entries": [{"text": "2023/0156 COD"}]}, **fields}


class AustriaTests(unittest.TestCase):
    def test_exact_export_and_truncation(self):
        client = object.__new__(austria.Catalogue)
        client.read = Mock(return_value=b'{"header":[{"label":"link"}],"rows":[["/gegenstand/XXVII/EU/321"]],"count":1}')
        self.assertEqual(client.search(CASE), [PATH])
        self.assertIn(b'"FZAHL": ["0156"]', client.read.call_args.args[2])
        for rows, count in (([[PATH]], 2), ([["/dokument/XXVII/EU/1/a.pdf"]], 1)):
            with self.assertRaises(ValueError):
                austria.list_paths({"header": [{"label": "link"}], "rows": rows, "count": count})

    def test_redirect_cannot_leave_metadata_or_enter_a_file(self):
        client = object.__new__(austria.Catalogue)
        for dest in ("https://example.org", "/dokument/XXVII/EU/1/a.pdf", PATH):
            client.read = Mock(side_effect=HTTPError(URL, 303, "See Other", {"Location": dest}, io.BytesIO()))
            with self.assertRaises(ValueError):
                client.detail(PATH)
            client.read.assert_called_once()
        with self.assertRaises(ValueError):
            austria.Catalogue.read(client, austria.ROOT + "/dokument/XXVII/EU/1/a.pdf", "application/pdf")

    def test_canonical_identity_and_robots(self):
        client = object.__new__(austria.Catalogue)
        client.rules = Mock()
        client.rules.can_fetch.return_value = False
        with self.assertRaises(austria.Blocked):
            client.read(URL, "application/json")
        client.read = Mock(return_value=b'{"pagetype":"eugeschichtsseite","content":{"gp_code":"XXVII","inr":322}}')
        with self.assertRaises(ValueError):
            client.detail(PATH)

    def test_classification_local_access_and_file_listing(self):
        value = record()
        self.assertEqual(austria.availability(value), "no_verified_file")
        data = {"tooltip": "Dieses Dokument ist nicht öffentlich zugänglich.", "links": [
            {"documents": [{"type": "PDF", "link": "/dokument/XXVII/EU/321/a.pdf"}]}]}
        value["document"]["list"] = {"data": data}
        self.assertEqual(austria.availability(value), "locally_restricted")
        data.pop("tooltip")
        self.assertEqual(austria.availability(value), "no_verified_file")
        value["classification"] = "PUBLIC"
        self.assertEqual(austria.availability(value), "public_pdf_listed")

    def test_relation_scope_provenance_and_replay(self):
        batch = Batch()
        main = record(samemat=[record("RAT: WK 123/23 REV 1", zitation="323/EU"), record("RAT: 14/23")],
                      sessions=[{"date": "15.02.2023"}], samesession=[{"nr": "RAT: 223/23",
                      "link": '<a href="/gegenstand/XXVII/EU/222">Item</a>'}])
        austria.project(batch, CASE, URL, main)
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        for _ in range(2):
            store.apply(batch)
        view = store.view()
        self.assertEqual(set(view["version"]), {"WK 123/2023 INIT", "WK 123/2023 REV 1"})
        version = view["version"]["WK 123/2023 INIT"]
        self.assertEqual((version["access"], version["date"]), ("unknown", "2023-02-15"))
        self.assertEqual(version["austria_classification"], "LIMITE")
        self.assertEqual(version["evidence"][0]["url"], URL)
        self.assertEqual(version["austria_links"][0]["kind"], "samesession")
        self.assertEqual(len(view["language"]), 2)
        self.assertFalse(view["meeting"])
        self.assertEqual({r["right"]: r["confidence"] for r in view["relation"].values()},
                         {"WK 123/2023 INIT": "confirmed", "WK 123/2023 REV 1": "probable"})
        self.assertEqual(summary(batch, CASE, set())["bases"], {"WK": 1})
        for case, content, expected in ((CASE, record(interinst={"entries": []}), "probable"),
                                        ("2026/0265(COD)", main, None), (CASE, record(intranet="Y"), None)):
            observation = Batch()
            austria.project(observation, case, URL, content)
            self.assertEqual([v["confidence"] for k, _, _, v in observation.facts if k == "relation"],
                             [expected] if expected else [])

    def test_bounded_rotation_and_source_failure(self):
        batch = Batch()
        p2 = PATH + "2"
        client = Mock()
        client.search.return_value = [PATH, p2]
        client.detail.side_effect = ValueError("Malformed detail")
        austria.collect(batch, [CASE], client=client, limit=1)
        self.assertEqual(batch.checks[-1]["deferred"], 1)
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        store.apply(batch)
        history = austria.recent_reads(store.db, batch.observed)
        self.assertEqual(history[PATH, CASE][1], "partial")
        next_batch = Batch(observed=(datetime.fromisoformat(batch.observed) + timedelta(days=1)).isoformat())
        client.detail.side_effect = None
        client.detail.return_value = URL, record()
        austria.collect(next_batch, [CASE], client=client, history=history, limit=1)
        self.assertEqual(client.detail.call_args.args, (p2,))
        client.search.side_effect = austria.Blocked("rate limit")
        stopped = Batch()
        austria.collect(stopped, [CASE], client=client)
        self.assertEqual(stopped.checks[-1]["status"], "blocked")

    def test_wk_rows_keep_page_date_and_readable_continuation(self):
        text = ("Subject: List of working papers (WK) distributed in the Working Party on Things in the period 2023\n\n"
                "WK 42 2023 INIT   01/01/2023   A title\n                               continued\n"
                "\fWK 42 2023 REV 1   02/01/2023   A revision\nWK 43 2023 unreadable\n\f")
        result = wk_list.extract(text)
        self.assertEqual(result["body"], "Working Party on Things")
        self.assertEqual([r["page"] for r in result["entries"]], [1, 2])
        self.assertEqual(result["entries"][0]["title"], "A title continued")
        self.assertEqual(result["entries"][1]["date"], "2023-01-02")
        self.assertEqual(result["unparsed"][0]["page"], 2)
