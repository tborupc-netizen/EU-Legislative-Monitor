"""The eu.dk status sheet address from Folketingets åbne data (ODA). Synthetic payloads in the shape
observed on 3 December 2026 (docs/data-sources.md); no network."""

import unittest

from scripts.monitor.model import Batch
from scripts.monitor.sources import ft_oda

CASE = "2099/0001(COD)"


def payload(*rows, title=None):
    return {"odata.metadata": "https://oda.ft.dk/api/$metadata#Sag",
            "value": [{"Periode": {"kode": kode}, "id": i, "nummer": nummer, "titelkort": title}
                      for i, (nummer, kode) in enumerate(rows)]}


class Client:
    def __init__(self, data=None, error=None):
        self.data, self.error, self.urls = data, error, []

    def json(self, source, url, accept="application/json"):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.data


class FtOda(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(ft_oda.ft_number("COM 590/2026 FINAL"), ("KOM (2026) 0590", 2026, 590))
        self.assertEqual(ft_oda.ft_number("COM 7/2099 FINAL"), ("KOM (2099) 0007", 2099, 7))
        for other in ("JOIN 5/2026 FINAL", "SWD 590/2026 FINAL", "COM(2026) 590", "", None):
            self.assertIsNone(ft_oda.ft_number(other), other)

    def test_one_case_gives_the_status_sheet_address(self):
        batch, client = Batch(), Client(payload(("KOM (2099) 0001", "20991")))
        link = ft_oda.collect(batch, client, CASE, "COM 1/2099 FINAL")
        self.assertEqual(link, "https://www.eu.dk/samling/20991/kommissionsforslag/kom(2099)0001/index.htm")
        self.assertEqual(client.urls, [ft_oda.ROOT + "?$format=json&$filter=typeid%20eq%207%20and%20nummer%20eq%20"
                                       "'KOM%20(2099)%200001'&$expand=Periode&$select=id,nummer,titelkort,Periode/kode"])
        kind, key, ev, data = batch.facts[0]
        self.assertEqual((kind, key), ("case", CASE))
        self.assertEqual(data, {"ft_case_number": "KOM (2099) 0001", "ft_session": "20991", "eu_dk_status_url": link})
        self.assertEqual(ev.source, "ft_oda")
        self.assertEqual(batch.checks[-1]["status"], "parsed")

    def test_the_status_sheet_title_is_kept_as_written(self):
        # ODA's titelkort has trailing blanks and line breaks (observed 4 December 2026).
        batch = Batch()
        data = payload(("KOM (2099) 0001", "20991"),
                       title="Forslag til forordning om bekæmpelse af seksuelt misbrug af børn (CSA-forordningen)\n\n")
        ft_oda.collect(batch, Client(data), CASE, "COM 1/2099 FINAL")
        self.assertEqual(batch.facts[0][3]["ft_title"],
                         "Forslag til forordning om bekæmpelse af seksuelt misbrug af børn (CSA-forordningen)")
        batch = Batch()
        ft_oda.collect(batch, Client(payload(("KOM (2099) 0001", "20991"), title="Forslag til FORORDNING om  digitale\nnet ")),
                       CASE, "COM 1/2099 FINAL")
        self.assertEqual(batch.facts[0][3]["ft_title"], "Forslag til FORORDNING om digitale net")
        for empty in (None, "", "  \n"):
            self.assertIsNone(ft_oda.short_title(empty))
        self.assertEqual(len(ft_oda.short_title("x" * 1000)), ft_oda.MAX_TITLE)

    def test_no_case_several_cases_or_an_odd_session_give_no_address(self):
        for data, status in ((payload(), "not_found"),
                             (payload(("KOM (2099) 0001", "20991"), ("KOM (2099) 0001", "20992")), "ambiguous"),
                             (payload(("KOM (2099) 0010", "20991")), "not_found"),  # another number
                             (payload(("KOM (2099) 0001", "2099-1")), "failed"),
                             (payload(("KOM (2099) 0001", None)), "failed")):
            batch = Batch()
            self.assertIsNone(ft_oda.collect(batch, Client(data), CASE, "COM 1/2099 FINAL"), data)
            self.assertEqual(batch.facts, [], data)
            self.assertEqual(batch.checks[-1]["status"], status, data)

    def test_a_case_without_a_commission_number_makes_no_request(self):
        client = Client(payload())
        self.assertIsNone(ft_oda.collect(Batch(), client, CASE, None))
        self.assertIsNone(ft_oda.collect(Batch(), client, CASE, "JOIN 1/2099 FINAL"))
        self.assertEqual(client.urls, [])

    def test_switch(self):
        self.assertTrue(ft_oda.enabled({}))
        self.assertFalse(ft_oda.enabled({"MONITOR_FT_MODE": "off"}))


if __name__ == "__main__":
    unittest.main()
