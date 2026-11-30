"""Verify a requested identifier against official sources before any collection is configured.

Only canonical tokens from identifiers.normalize() reach this module. They are interpolated into
fixed Law Tracker and CELLAR endpoints with urlencode, and the existing Client refuses every host
outside the official allowlist. A request can therefore never choose a host, path or query shape.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urlencode

from scripts.monitor.http import Client, SourceError
from scripts.monitor.model import Batch, procedure

from .identifiers import Identifier, com_alias

TRACKER = "https://law-tracker.europa.eu/notice/timeline"
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
RESOURCE = "http://publications.europa.eu/resource/"
PREFIX = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""
COUNCIL = "Council of the European Union"


class Unidentified(ValueError):
    """The official sources answered, but did not establish exactly one procedure."""


class TechnicalFailure(RuntimeError):
    """A source could not be read. The request may be retried later."""


@dataclass
class Identity:
    case: str
    title: str | None = None
    short_title: str | None = None
    celex: str | None = None
    com: str | None = None
    status: str | None = None
    bodies: list = field(default_factory=list)
    evidence: list = field(default_factory=list)

    def as_detail(self):
        return {
            "case": self.case,
            "title": self.title,
            "short_title": self.short_title,
            "celex": self.celex,
            "com": self.com,
            "status": self.status,
            "bodies": self.bodies,
            "evidence": self.evidence,
        }


def _sparql(client, query):
    url = SPARQL + "?" + urlencode({"query": PREFIX + query, "format": "application/sparql-results+json"})
    data = client.json("cellar", url, "application/sparql-results+json")
    return url, [{k: v["value"] for k, v in row.items()} for row in data["results"]["bindings"]]


def _proc(code):
    """CELLAR writes 2023/0156/COD. Convert without accepting anything else."""
    m = re.fullmatch(r"([0-9]{4})/([0-9]{4})/([A-Z]{2,5})", code or "")
    if not m:
        raise Unidentified(f"Unexpected procedure code {code!r}")
    return f"{m[1]}/{m[2]}({m[3]})"


def _api_ref(case):
    year, number = re.fullmatch(r"([0-9]{4})/([0-9]{4})\([A-Z]{2,5}\)", case).groups()
    return f"{year}_{int(number)}"


def _last_http(batch):
    for check in reversed(batch.checks):
        if "http" in check:
            return check.get("http")
    return None


def procedures_for_alias(client, batch, alias):
    """Procedures linked to an exact CELLAR alias, either as initiating proposal or as dossier part."""
    query = f"""SELECT DISTINCT ?procedure ?relation WHERE {{
 ?work owl:sameAs <{RESOURCE}{alias}> .
 {{ ?d cdm:dossier_initiated_by_act_preparatory ?work . BIND("initiated" AS ?relation) }}
 UNION {{ ?work cdm:work_part_of_dossier ?d . BIND("part_of" AS ?relation) }}
 ?d cdm:procedure_code_interinstitutional_reference_procedure ?procedure }} ORDER BY ?procedure LIMIT 20"""
    try:
        url, rows = _sparql(client, query)
    except (SourceError, OSError, KeyError, ValueError) as error:
        raise TechnicalFailure(f"CELLAR kunne ikke læses: {error}") from error
    found = {}
    for row in rows:
        found.setdefault(_proc(row["procedure"]), set()).add(row["relation"])
    initiated = [p for p, kinds in found.items() if "initiated" in kinds]
    candidates = initiated if len(initiated) == 1 else sorted(found)
    batch.check("identity", url, "parsed", alias=alias, procedures=sorted(found))
    if not candidates:
        raise Unidentified("Identifikatoren findes ikke i CELLAR som del af en lovgivningsprocedure")
    if len(candidates) > 1:
        raise Unidentified("Identifikatoren knytter sig til flere procedurer: " + ", ".join(candidates))
    return candidates[0], {"source": "cellar", "url": url, "basis": "owl:sameAs " + alias}


def cellar_identity(client, case):
    query = f"""SELECT DISTINCT ?procedure ?alias ?status WHERE {{
 ?d owl:sameAs <{RESOURCE}procedure/{_api_ref(case)}> ;
    cdm:procedure_code_interinstitutional_reference_procedure ?procedure .
 OPTIONAL {{ ?d cdm:dossier_initiated_by_act_preparatory ?work . ?work owl:sameAs ?alias }}
 OPTIONAL {{ ?d cdm:procedure_code_interinstitutional_has_status_file-status ?status }}
}} ORDER BY ?alias LIMIT 200"""
    url, rows = _sparql(client, query)
    if not rows:
        return url, None
    if {_proc(r["procedure"]) for r in rows} != {case}:
        raise Unidentified("CELLAR returnerede en anden procedure")
    aliases = [r.get("alias", "") for r in rows]
    celex = next((a.rsplit("/", 1)[-1] for a in aliases if "/celex/" in a), None)
    com = None
    for a in aliases:
        if m := re.search(r"/comnat/COM_([0-9]{4})_([0-9]{1,6})_FIN$", a):
            com = f"COM {int(m[2])}/{m[1]} FINAL"
    status = next((r["status"].rsplit("/", 1)[-1] for r in rows if r.get("status")), None)
    return url, {"celex": celex, "com": com, "status": status}


def tracker_identity(client, batch, ref):
    url = TRACKER + "?" + urlencode({"reference": ref, "version": "null", "lang": "en"})
    try:
        data = client.json("tracker", url)
    except SourceError as error:
        if _last_http(batch) in (400, 404):
            return url, None
        raise TechnicalFailure(f"EU Law Tracker kunne ikke læses: {error}") from error
    except (OSError, ValueError) as error:
        raise TechnicalFailure(f"EU Law Tracker kunne ikke læses: {error}") from error
    header = data.get("noticeHeader") or {}
    try:
        case = procedure(header.get("reference") or "")
    except ValueError:
        return url, None
    bodies = []
    for item in data.get("responsibleInstitutions") or []:
        if item.get("header") == COUNCIL:
            bodies.extend(p.get("value") for p in item.get("properties") or [] if p.get("value"))
    return url, {
        "case": case,
        "title": header.get("title"),
        "short_title": header.get("titleShort"),
        "bodies": list(dict.fromkeys(bodies)),
    }


def identify(identifier: Identifier, client: Client | None = None, batch: Batch | None = None) -> Identity:
    """Return a verified identity or raise Unidentified / TechnicalFailure."""
    batch = batch or Batch()
    client = client or Client(batch)
    evidence = []
    if identifier.scheme in ("CELEX", "COM"):
        alias = "celex/" + identifier.value if identifier.scheme == "CELEX" else com_alias(identifier.value)
        case, ev = procedures_for_alias(client, batch, alias)
        evidence.append(ev)
        ref = _api_ref(case)
    elif identifier.scheme == "procedure":
        case, ref = identifier.value, _api_ref(identifier.value)
    elif identifier.scheme == "procedure_ref":
        case, ref = None, identifier.value
    else:
        raise Unidentified("Ukendt identifikatortype")
    tracker_url, tracked = tracker_identity(client, batch, ref)
    if tracked:
        if case and tracked["case"] != case:
            raise Unidentified("EU Law Tracker angiver en anden procedure end CELLAR")
        case = tracked["case"]
        evidence.append({"source": "tracker", "url": tracker_url, "basis": "noticeHeader.reference"})
    if not case:
        raise Unidentified("Proceduren findes ikke i EU Law Tracker")
    try:
        cellar_url, cellar = cellar_identity(client, case)
    except (SourceError, OSError, KeyError) as error:
        if not tracked:
            raise TechnicalFailure(f"CELLAR kunne ikke læses: {error}") from error
        cellar_url, cellar = None, None
    if cellar:
        evidence.append({"source": "cellar", "url": cellar_url, "basis": "procedure alias and initiating work"})
    if not tracked and not cellar:
        raise Unidentified("Proceduren kunne ikke bekræftes i EU Law Tracker eller CELLAR")
    if identifier.scheme == "CELEX" and cellar and cellar["celex"] and identifier.value != cellar["celex"]:
        evidence.append({"source": "cellar", "basis": "CELEX belongs to the dossier, not the proposal"})
    return Identity(
        case=case,
        title=(tracked or {}).get("title"),
        short_title=(tracked or {}).get("short_title"),
        celex=(cellar or {}).get("celex"),
        com=(cellar or {}).get("com"),
        status=(cellar or {}).get("status"),
        bodies=(tracked or {}).get("bodies", []),
        evidence=evidence,
    )
