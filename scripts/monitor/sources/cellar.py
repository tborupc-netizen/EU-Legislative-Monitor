"""Queries start from an exact procedure alias, including reverse dossier relations."""

from urllib.parse import unquote, urlencode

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
    "events": """?event cdm:event_legal_part_of_dossier ?d ; owl:sameAs ?alias ;
 cdm:event_legal_date ?date ; cdm:event_legal_type ?type .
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


def collect(batch, client, case):
    for name, pattern in QUERIES.items():
        alias = RESOURCE + "procedure/" + api_ref(case)
        pattern = pattern.replace("$PROCEDURE", f"<{alias}>")
        query = (
            PREFIX
            + "SELECT DISTINCT * WHERE { ?d owl:sameAs <"
            + alias
            + "> .\n"
            + pattern
            + "\n} ORDER BY ?alias LIMIT 601"
        )
        url = ENDPOINT + "?" + urlencode({"query": query, "format": "application/sparql-results+json"})
        try:
            result = client.json("cellar", url, "application/sparql-results+json")
            rows = [{k: v["value"] for k, v in b.items()} for b in result["results"]["bindings"]]
            read_rows(batch, name, rows[:600], case)
            details = {"query": name, "rows": len(rows[:600])}
            if name == "identifiers":
                details["aliases"] = {
                    t: len({r["alias"] for r in rows[:600] if r["alias"].startswith(RESOURCE + t + "/")})
                    for t in TYPES
                }
            batch.check(
                "cellar",
                url,
                "partial" if len(rows) > 600 or (not rows and name == "identity") else "parsed",
                **details,
            )
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            batch.check("cellar", url, "failed", query=name, error=str(error))


def commission_ref(uri):
    code = uri.rsplit("/", 1)[-1]
    return reference(code.replace("_", "/").removesuffix("/FIN") + "/FINAL")


def read_rows(batch, name, rows, case):
    if not rows or name == "identifiers":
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
            ev = Evidence(
                "cellar", url, code, "event_legal_part_of_dossier / event_legal_document_reference"
            )
            batch.add("event", code, ev, case=case, event_type=row["type"], date=row["date"])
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
