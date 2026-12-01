"""Document channels explicitly linked in the Council's English and Danish RSS catalogues."""

import hashlib
import json
import re
from dataclasses import dataclass

from lxml import etree

from ..model import PROCEDURE, RSS_DOCUMENT_BASIS, Evidence, compact, pdf_ref, reference

CODES = (
    "LD LPD AGNDCONS AGNDCRP1 AGNDCRP2 AGNDCSA AGNDCATS AGNDTXCM ACT MINLA MING "
    "THMGA THMER THMEFA THMJHA THMESPHCA THMCOM THMTTE THMAF THMENV THMEYC THMENL"
).split()
CHANNELS = {
    f"{lang}/{code}": f"https://www.consilium.europa.eu/{lang}/register/rss/{code}.xml"
    for lang in ("en", "da") for code in CODES if (lang, code) != ("da", "LPD")
}
COM = re.compile(r"\b(?:COM|KOM)\s*\(\s*(\d{4})\s*\)\s*0*(\d+)\b", re.I)
MIME = "text/xml,application/rss+xml,application/xml"


def access_block(checks):
    if not checks:
        return False
    last = checks[-1]
    return (last.get("http") in (401, 403, 407, 429) or last.get("retry_after")
            or last.get("mime") == "text/html" or "Council HTML redirect" in last.get("error", ""))


def digest(data):
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def parse(xml):
    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Expected an RSS channel")
    records = []
    for item in root.findall("channel/item"):
        fields = {}
        for element in item:
            if isinstance(element.tag, str):
                name = etree.QName(element).localname
                fields.setdefault(name, []).append(compact(" ".join(element.itertext())))
        def first(key):
            return next(iter(fields.get(key, ())), "")

        title, link = first("title"), first("link")
        pdf = pdf_ref(link, document_feed=True)
        try:
            ref = reference(title, document_feed=True)
        except ValueError:
            ref = pdf[0] if pdf else None
        content = first("content").casefold()
        linked = bool(pdf and pdf[0] == ref)
        if any(s in content for s in ("partially", "redacted", "delvis", "delvist")):
            access = "partial"
        elif any(s in content for s in ("not accessible", "not public", "ikke tilgængelig", "ikke offentligt", "ikke er tilgængelig")):
            access = "not_public"
        elif linked:
            access = "partial" if "EXT " in ref.version else "public"
        else:
            access = "unknown"
        fallback = ref.key if ref else [title, link] if title or link else fields
        guid = first("guid") or "derived:" + digest(fallback)
        records.append(dict(guid=guid, base=ref.base if ref else "", version=ref.key if ref else "",
                            access=access, source_time=first("updated") or first("pubDate"),
                            fields=fields))
    return records


def norm(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def phrase(text, needle):
    return bool(needle and " " + needle + " " in " " + text + " ")


@dataclass
class Matcher:
    case: str
    versions: set
    bases: set
    com: tuple | None
    celex: str
    titles: set
    terms: set
    bodies: set
    codes: set

    @classmethod
    def build(cls, case, study, known, title="", codes=()):
        com = reference(study.com) if study.com else None
        # The SQLite controls carry the proposal CELEX even where no COM is configured.
        proposal = re.fullmatch(r"5(\d{4})PC(\d{4})", study.celex or "")
        pair = (com.year, com.number) if com else (int(proposal[1]), int(proposal[2])) if proposal else None
        terms = {norm(t) for t in study.terms if t not in (case, study.celex, study.com) and not COM.search(t)}
        return cls(case, set(known), {" ".join(k.split()[:2]) for k in known}, pair, norm(study.celex or ""),
                   {norm(title)} if len(norm(title).split()) >= 4 else set(), terms,
                   {norm(b) for b in study.bodies}, {norm(c) for c in codes})

    def match(self, row):
        if not row["version"]:
            return None
        f = row["fields"]
        subject = " ".join(s for k in ("description", "title", "subject", "category", "content")
                           for s in f.get(k, ()))
        cases = {re.sub(r"\s+", "", m[0]) for m in PROCEDURE.finditer(subject.upper())
                 if m.start() == 0 or not subject[m.start() - 1].isalnum()}
        if self.case in cases:
            return "confirmed", "Exact interinstitutional procedure in RSS metadata"
        if row["version"] in self.versions:
            return "confirmed", "Exact version already linked to procedure"
        if cases:
            return None
        if row["base"] in self.bases:
            return "probable", "Another version of an independently evidenced base document"
        if int(row["base"].rsplit("/", 1)[1]) < int(self.case[:4]):
            return None
        words = norm(subject)
        if self.com and self.com in {(int(y), int(n)) for y, n in COM.findall(subject)}:
            return "probable", "Exact Commission proposal reference"
        if phrase(words, self.celex):
            return "probable", "Exact proposal CELEX reference"
        if any(phrase(words, t) for t in self.titles):
            return "probable", "Complete original procedure title"
        if any(phrase(words, t) for t in self.terms):
            return "possible", "Configured subject words in RSS metadata"
        categories = {norm(v) for v in f.get("category", []) + f.get("subject", [])}
        if self.codes & categories and any(phrase(words, b) for b in self.bodies):
            return "possible", "Observed subject code and configured Council body"
        return None


def project(batch, channel, when, row, matches):
    ref = reference(row["version"], document_feed=True)
    fields = row["fields"]
    first_fact = len(batch.facts)
    url = CHANNELS[channel]
    evidence = Evidence("rss", url, row["guid"], RSS_DOCUMENT_BASIS)
    details = dict(rss_channel=channel, guid=row["guid"], feed_updated=row["source_time"],
                   title=next(iter(fields.get("description", [])), ""),
                   rss_categories=fields.get("category", []))
    link = next(iter(fields.get("link", [])), "")
    pdf = pdf_ref(link, document_feed=True)
    linked = bool(pdf and pdf[0] == ref)
    batch.document(ref, evidence, access=row["access"], listed_pdf=linked, **details)
    if linked and pdf[1] in ("da", "en") and row["access"] in ("partial", "public"):
        notice = " ".join(fields.get("content", [])).casefold()
        extract = "EXT " in ref.version or any(label in notice for label in (
            "redacted version", "partially accessible version", "delvist offentlig udgave"))
        batch.language(ref, pdf[1], evidence, row["access"], url=link,
                       published_partial=extract, rss_channel=channel,
                       title=details["title"] if channel.startswith(pdf[1] + "/") else None)
    for case, (confidence, basis) in matches.items():
        proof = Evidence("rss", url, row["guid"], basis)
        batch.relate("case_document", case, ref.key, proof, confidence)
    for index in range(first_fact, len(batch.facts)):
        batch.fact_times[index] = when
