from datetime import datetime
from io import BytesIO
from urllib.parse import urlencode

from ..model import Batch, Evidence, api_ref, link_ref, procedure, reference


def timeline(batch, client, case):
    url = "https://law-tracker.europa.eu/notice/timeline?" + urlencode(
        {"reference": api_ref(case), "version": "null", "lang": "en"}
    )
    data = client.json("tracker", url)
    header = data["noticeHeader"]
    if procedure(header["reference"]) != case:
        raise ValueError("The timeline returned a different procedure")
    ev = Evidence("tracker", url, "noticeHeader", "noticeHeader.reference")
    batch.add(
        "case",
        case,
        ev,
        title=header["title"],
        short_title=header.get("titleShort"),
        stages=header.get("stages"),
        institutions=data.get("responsibleInstitutions"),
    )
    skipped = []
    for item in data["events"]:
        key = item["anchor"]
        if not key.startswith(api_ref(case) + "."):
            skipped.append(key)
            continue
        source = Evidence("tracker", url, key, "events[].anchor and documentLinks")
        batch.add(
            "event",
            key,
            source,
            case=case,
            date=datetime.strptime(item["date"], "%d/%m/%Y").date().isoformat(),
            title=item["type"],
            event_type=item["typeIdentifier"],
            stage=item.get("stage"),
            links=item.get("documentLinks") or [],
            council=item.get("responsibleCouncilConf"),
            coreper=item.get("responsibleCoreper"),
        )
        for link in item.get("documentLinks") or []:
            doc = link_ref(link.get("url") or "", link.get("label") or "")
            if doc:
                batch.document(doc, source, source_label=link.get("label"))
                batch.relate("event_document", key, doc.key, source)
                batch.relate("case_document", case, doc.key, source)
    batch.check(
        "tracker",
        url,
        "partial" if skipped else "parsed",
        events=len(data["events"]) - len(skipped),
        received_events=len(data["events"]),
        foreign_anchors=skipped,
    )


def xml_identifiers(batch, client, case):
    """The XML embeds neighbouring dossiers too. Count aliases without asserting case links."""
    from lxml import etree

    from .cellar import ENDPOINT, RESOURCE, TYPES

    url = "https://law-tracker.europa.eu/notice/export?" + urlencode(
        {"reference": api_ref(case), "lang": "en"}
    )
    data = client.get("tracker_xml", url, "application/xml,text/xml", 64 * 1024**2)
    found = {t: set() for t in TYPES}
    scoped = Batch(observed=batch.observed)
    valid = False
    total = events = untyped = 0
    for _, node in etree.iterparse(
        BytesIO(data), events=("end",), resolve_entities=False, no_network=True, load_dtd=False
    ):
        parent = node.getparent()
        if node.tag == "URI":
            kind, value = node.findtext("TYPE"), node.findtext("VALUE") or ""
            if kind in found and value.startswith(RESOURCE + kind + "/"):
                found[kind].add(value)
        if node.tag == "EMBEDDED_NOTICE":
            node.clear()
        if parent is None:
            if node.tag != "NOTICE":
                raise ValueError("Expected a NOTICE tree")
            continue
        if parent.tag != "NOTICE" or parent.getparent() is not None:
            continue
        if node.tag == "DOSSIER":
            valid = node.findtext("REFERENCE_PROCEDURE/VALUE") == case.replace("(", "/").rstrip(")")
        if node.tag == "EVENT":
            total += 1
            aliases = node.findall("SAMEAS/URI")
            anchor = next(
                (u.findtext("IDENTIFIER") for u in aliases if u.findtext("TYPE") == "procedure-event"),
                "",
            )
            parents = node.findall("EVENT_LEGAL_PART_OF_DOSSIER/SAMEAS/URI/VALUE")
            day, typ = node.findtext("EVENT_LEGAL_DATE/VALUE"), node.findtext("EVENT_LEGAL_TYPE/VALUE")
            if (
                anchor.startswith(api_ref(case) + ".")
                and day
                and any(u.text == RESOURCE + "procedure/" + api_ref(case) for u in parents)
            ):
                events += 1
                untyped += int(not typ)
                ev = Evidence(
                    "tracker_xml", url, anchor, "Top-level EVENT with exact EVENT_LEGAL_PART_OF_DOSSIER"
                )
                scoped.add("event", anchor, ev, case=case, date=day, event_type=typ or "unknown")
                for field in node.findall("EVENT_LEGAL_DOCUMENT_REFERENCE/VALUE"):
                    try:
                        doc = reference(field.text or "")
                    except ValueError:
                        continue
                    scoped.document(doc, ev)
                    scoped.relate("event_document", anchor, doc.key, ev)
                    scoped.relate("case_document", case, doc.key, ev)
        node.clear()
        while node.getprevious() is not None:
            del parent[0]
    if not valid:
        raise ValueError("XML dossier reference differs from the requested case")
    batch.facts.extend(scoped.facts)
    batch.check(
        "tracker_xml",
        url,
        "parsed" if total == events else "partial",
        case=case,
        bytes=len(data),
        top_level_events=total,
        scoped_events=events,
        untyped=untyped,
        aliases={k: len(v) for k, v in found.items()},
    )
    # Test actual identifier URIs discovered in this tree, without fabricating an identifier.
    probes = [min(found[t]) for t in ("intconsil", "intproc", "intproc-event") if found[t]]
    if probes:
        import re

        if not all(
            re.fullmatch(r"http://publications\.europa\.eu/resource/[\w./%()-]+", u) for u in probes
        ):
            raise ValueError("Unexpected CELLAR alias form in XML")
        values = " ".join("<" + u + ">" for u in probes)
        query = (
            "SELECT ?alias ?node WHERE { VALUES ?alias { "
            + values
            + " } ?node <http://www.w3.org/2002/07/owl#sameAs> ?alias } LIMIT 12"
        )
        lookup = (
            ENDPOINT + "?" + urlencode({"query": query, "format": "application/sparql-results+json"})
        )
        rows = client.json("cellar", lookup, "application/sparql-results+json")["results"]["bindings"]
        batch.check(
            "cellar",
            lookup,
            "parsed",
            query="nested_identifiers",
            tested=probes,
            resolved={r["alias"]["value"]: r["node"]["value"] for r in rows},
        )
