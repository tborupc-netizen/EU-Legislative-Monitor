"""Queries start from an exact procedure alias, including reverse dossier relations."""

from collections import defaultdict
from urllib.parse import unquote, urlencode

from ..access import CELLAR_ITEM
from ..model import Evidence, api_ref, reference

ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
RESOURCE = "http://publications.europa.eu/resource/"
TYPES = ("consil", "intconsil", "procedure", "procedure-event", "intproc", "intproc-event")
PREFIX = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""
QUERIES = {
    "identity": """?d cdm:dossier_initiated_by_act_preparatory ?work ;
 cdm:procedure_code_interinstitutional_reference_procedure ?procedure .
 ?work owl:sameAs ?alias .
 OPTIONAL { ?d cdm:procedure_code_interinstitutional_has_status_file-status ?status }""",
    "documents": """?work cdm:work_part_of_dossier ?d ; owl:sameAs ?alias .
 FILTER(REGEX(STR(?alias), "/(consil|intconsil)/"))
 OPTIONAL { ?work cdm:work_date_document ?date }
 OPTIONAL { ?expr cdm:expression_belongs_to_work ?work ; cdm:expression_uses_language ?lang .
 FILTER(?lang IN (<http://publications.europa.eu/resource/authority/language/DAN>,
                   <http://publications.europa.eu/resource/authority/language/ENG>))
 OPTIONAL { ?expr cdm:expression_title ?title } }""",
    "events": """?event cdm:event_legal_part_of_dossier ?d ; owl:sameAs ?alias .
 FILTER(STRSTARTS(STR(?alias),"http://publications.europa.eu/resource/procedure-event/"))
 OPTIONAL { ?event cdm:event_legal_date ?date } OPTIONAL { ?event cdm:event_legal_type ?type }
 OPTIONAL { ?event cdm:event_legal_document_reference ?ref }""",
    "amendments": """?d cdm:dossier_initiated_by_act_preparatory ?work .
 ?work owl:sameAs ?origin ; cdm:resource_legal_proposes_to_amend_resource_legal ?target .
 ?target owl:sameAs ?alias .
 FILTER(STRSTARTS(STR(?origin),"http://publications.europa.eu/resource/comnat/COM_"))
 FILTER(STRSTARTS(STR(?alias),"http://publications.europa.eu/resource/celex/"))""",
    "identifiers": """{ ?node owl:sameAs $PROCEDURE } UNION { ?node cdm:work_part_of_dossier ?d }
 UNION { ?node cdm:event_legal_part_of_dossier ?d }
 ?node owl:sameAs ?alias .
 FILTER(REGEX(STR(?alias), "/(consil|intconsil|procedure|procedure-event|intproc|intproc-event)/"))""",
}


QUERIES["pdf_items"] = """{ ?work cdm:work_part_of_dossier ?d ; owl:sameAs ?alias .
 FILTER(REGEX(STR(?alias), "/consil/")) } UNION { ?d cdm:dossier_initiated_by_act_preparatory ?work .
 ?work owl:sameAs ?alias . FILTER(REGEX(STR(?alias),"/comnat/COM_[0-9]+_[0-9]+_FIN$")) }
 ?expr cdm:expression_belongs_to_work ?work ; cdm:expression_uses_language ?lang .
 FILTER(?lang IN (<http://publications.europa.eu/resource/authority/language/DAN>,
                  <http://publications.europa.eu/resource/authority/language/ENG>))
 ?manifest cdm:manifestation_manifests_expression ?expr ; cdm:manifestation_type ?format .
 FILTER(LCASE(STR(?format)) IN ("pdf","pdfa1a","pdfa2a"))
 ?item cdm:item_belongs_to_manifestation ?manifest ."""

FIELDS = {
    "identity": "d procedure work alias status",
    "documents": "alias date lang title",
    "events": "alias date type ref",
    "amendments": "work origin alias",
    "identifiers": "alias",
    "pdf_items": "alias lang manifest item",
}


def collect(batch, client, case, page_size=150, max_pages=16):
    for name, pattern in QUERIES.items():
        alias = RESOURCE + "procedure/" + api_ref(case)
        pattern = pattern.replace("$PROCEDURE", f"<{alias}>")
        fields = " ".join("?" + f for f in FIELDS[name].split())
        query = (
            PREFIX
            + f"SELECT DISTINCT {fields} WHERE {{ ?d owl:sameAs <{alias}> .\n"
            + pattern
            + f"\n}} ORDER BY {fields}"
        )
        rows, seen = [], set()
        url = ENDPOINT
        partial = False
        try:
            for page in range(max_pages):
                paged = query + f" LIMIT {page_size + 1} OFFSET {len(rows)}"
                url = (
                    ENDPOINT
                    + "?"
                    + urlencode({"query": paged, "format": "application/sparql-results+json"})
                )
                result = client.json("cellar", url, "application/sparql-results+json")
                block = [{k: v["value"] for k, v in b.items()} for b in result["results"]["bindings"]]
                keys = [tuple(sorted(r.items())) for r in block[:page_size]]
                if any(k in seen for k in keys) or len(set(keys)) != len(keys):
                    raise ValueError("Overlapping or repeated SPARQL page")
                rows.extend(block[:page_size])
                seen.update(keys)
                if len(block) <= page_size:
                    break
            else:
                partial = True
            details = {
                "query": name,
                "case": case,
                "rows": len(rows),
                "pages": page + 1,
                "page_size": page_size,
                "max_pages": max_pages,
            }
            if name == "identifiers":
                details["aliases"] = {
                    t: sum(r["alias"].startswith(RESOURCE + t + "/") for r in rows) for t in TYPES
                }
            read_rows(batch, name, rows, case)
            batch.check(
                "cellar",
                url,
                "partial" if partial or (not rows and name == "identity") else "parsed",
                **details,
            )
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            batch.check(
                "cellar", url, "failed", case=case, query=name, complete_rows=len(rows), error=str(error)
            )


def read_items(batch, rows, case):
    groups = defaultdict(lambda: defaultdict(set))
    for row in rows:
        doc = (
            commission_ref(row["alias"])
            if "/comnat/" in row["alias"]
            else reference(unquote(row["alias"].rsplit("/", 1)[-1]))
        )
        lang = {"ENG": "en", "DAN": "da"}[row["lang"].rsplit("/", 1)[-1]]
        item = row["item"].replace("http:", "https:", 1)
        if not CELLAR_ITEM.fullmatch(item) or item.rpartition("/")[0] != row["manifest"].replace(
            "http:", "https:", 1
        ):
            batch.check("cellar", item, "partial", query="pdf_item_uri", case=case)
            continue
        groups[doc, lang][row["manifest"]].add(item)
    for (doc, lang), manifests in groups.items():
        # PDF and PDF/A are alternate renderings. Select one whole manifestation.
        manifest, items = min(manifests.items())
        ev = Evidence(
            "cellar",
            manifest.replace("http:", "https:", 1),
            doc.key + "@" + lang,
            "work_part_of_dossier / expression language / PDF manifestation / published item",
        )
        batch.document(doc, ev, access="public")
        batch.relate("case_document", case, doc.key, ev)
        ordered = sorted(items, key=lambda u: int(u.rsplit("_", 1)[-1]))
        batch.language(doc, lang, ev, "public", url=ordered[0], manifestation=manifest)
        parent = doc.key + "@" + lang
        for url in ordered[1:]:
            part = url.rsplit("/", 1)[-1]
            batch.add(
                "component",
                parent + "#" + part,
                ev,
                parent=parent,
                part=part,
                url=url,
                document=doc.key,
                language=lang,
            )


def commission_ref(uri):
    code = uri.rsplit("/", 1)[-1]
    return reference(code.replace("_", "/").removesuffix("/FIN") + "/FINAL")


def read_rows(batch, name, rows, case):
    if not rows or name == "identifiers":
        return
    if name == "pdf_items":
        read_items(batch, rows, case)
        return
    if name == "identity":
        values = [r["alias"] for r in rows]
        proc = rows[0]["procedure"]
        if case.replace("(", "/").rstrip(")") != proc:
            raise ValueError(f"Conflicting CELLAR procedure {proc}")
        ev = Evidence(
            "cellar",
            rows[0]["d"].replace("http:", "https:"),
            "dossier_initiated_by_act_preparatory",
            "Initiating work and its owl:sameAs identifiers",
        )
        com = next(
            (commission_ref(v) for v in values if "/comnat/COM_" in v and v.endswith("_FIN")), None
        )
        celex = next((v.rsplit("/", 1)[-1] for v in values if "/celex/" in v), None)
        batch.add(
            "case",
            case,
            ev,
            aliases=sorted(values),
            cellar_status=rows[0].get("status"),
            celex=celex,
            commission_reference=com.key if com else None,
        )
        if com:
            batch.document(com, ev, celex=celex)
            batch.relate("case_document", case, com.key, ev)
        return
    if name == "amendments":
        for row in rows:
            doc = commission_ref(row["origin"])
            ev = Evidence(
                "cellar",
                row["work"].replace("http:", "https:"),
                row["alias"],
                "resource_legal_proposes_to_amend_resource_legal / owl:sameAs",
            )
            batch.relate("proposes_to_amend", doc.key, row["alias"], ev)
        return
    for row in rows:
        code = unquote(row["alias"].rsplit("/", 1)[-1])
        url = row["alias"].replace("http:", "https:", 1)
        if name == "events":
            if not code.startswith(api_ref(case) + "."):
                batch.check("cellar", url, "partial", case=case, query="foreign_event_alias")
                continue
            ev = Evidence(
                "cellar", url, code, "event_legal_part_of_dossier / event_legal_document_reference"
            )
            batch.add(
                "event", code, ev, case=case, event_type=row.get("type", "unknown"), date=row.get("date")
            )
            if "ref" not in row:
                continue
            try:
                doc = reference(row["ref"])
            except ValueError:
                continue
            batch.document(doc, ev)
            batch.relate("event_document", code, doc.key, ev)
        else:
            ev = Evidence("cellar", url, code, "work_part_of_dossier / owl:sameAs")
            try:
                doc = reference(code)
            except ValueError:
                batch.check("cellar", url, "partial", unparsed=code)
                continue
            lang = row.get("lang", "").rsplit("/", 1)[-1]
            batch.document(doc, ev, date=row.get("date"))
            if lang in ("ENG", "DAN"):
                batch.language(doc, {"ENG": "en", "DAN": "da"}[lang], ev, title=row.get("title"))
        batch.relate("case_document", case, doc.key, ev)
