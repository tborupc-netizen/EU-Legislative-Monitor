import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from lxml import html

from ..model import PROCEDURE, Evidence, compact, pdf_ref, procedure, reference

SEARCH = "https://www.consilium.europa.eu/en/documents/public-register/public-register-search/"
# Row labels normalised to stable metadata names. "Interinstitutional file" and "Date of meeting" were
# observed in the dated lookups of 29 November 2026. The other spellings are accepted as variants but
# not verified; every raw label and value is kept in `fields` either way.
LABELS = {
    "interinstitutional file": "procedures",
    "interinstitutional files": "procedures",
    "date of meeting": "meeting_date",
    "meeting date": "meeting_date",
    "subject codes": "subject_codes",
    "subject code": "subject_codes",
    "subject matter codes": "subject_codes",
    "author": "sender",
    "from": "sender",
    "sender": "sender",
    "recipient": "recipient",
    "to": "recipient",
    "addressee": "recipient",
}


def day(value):
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def metadata(fields):
    """Structured register metadata. A meeting date is descriptive and never creates a meeting link."""
    out = {}
    for label, value in fields.items():
        name = LABELS.get(compact(label).rstrip(":").lower())
        if not name or not value:
            continue
        if name == "procedures":
            out[name] = sorted({procedure(m[0]) for m in PROCEDURE.finditer(value)})
        elif name == "subject_codes":
            out[name] = sorted({compact(v) for v in re.split(r"[,;]", value) if compact(v)})
        elif name == "meeting_date":
            out[name] = day(value) or value
        else:
            out[name] = compact(value)
    return out


@dataclass
class Entry:
    ref: object
    title: str
    date: str
    category: str
    fields: dict
    files: list
    links: dict
    access: str
    notice: str
    markings: list
    partial_links: set = field(default_factory=set)
    extracts: list = field(default_factory=list)


def read_page(data):
    page = html.fromstring(data)
    count = page.xpath('normalize-space(//span[@class="results"])')
    m = re.search(r"[\d,.]+", count)
    if not m:
        if "no results" in compact(" ".join(page.xpath("//main//text()"))).lower():
            return 0, [], None, []
        raise ValueError("Register result count missing")
    total = int(m[0].replace(",", "").replace(".", ""))
    entries, unparsed = [], []
    for row in page.xpath('//li[contains(@class,"gsc-public-register__result-item")]'):
        label = row.xpath("normalize-space(./header/strong)")
        identifier, _, category = label.partition(" - ")
        try:
            ref = reference(identifier)
        except ValueError:
            unparsed.append(label)
            continue
        title = row.xpath('normalize-space(./div/a[contains(@class,"link-pdf")][1])')
        title = title or row.xpath("normalize-space(./div/p[1])")
        fields = {
            tr.xpath("normalize-space(td[1])").rstrip(":"): tr.xpath("normalize-space(td[2])")
            for tr in row.xpath(".//tr[td[2]]")
        }
        files = [procedure(m[0]) for m in PROCEDURE.finditer(fields.get("Interinstitutional file", ""))]
        links = {}
        partial_links, extracts = set(), []
        for anchor in row.xpath(".//a[@href]"):
            href = anchor.get("href")
            candidate = pdf_ref(href)
            if not candidate:
                continue
            linked, lang = candidate
            label = " ".join(
                [anchor.text_content(), anchor.get("title", ""), anchor.get("aria-label", "")]
            ).lower()
            if linked == ref:
                links[lang] = href
                if "EXT " in ref.version or any(
                    word in label for word in ("partial", "public version", "redacted")
                ):
                    partial_links.add(lang)
            elif linked.base == ref.base and linked.version.startswith(
                ("" if ref.version == "INIT" else ref.version + " ") + "EXT "
            ):
                extracts.append((linked, lang, href))
        notice = compact(" ".join(row.xpath(".//small//text()")))
        access = "unknown"
        if extracts or "partially" in notice.lower() or "partially accessible" in title.lower():
            access = "partial"
        elif "not accessible" in notice.lower():
            access = "not_public"
        elif links:
            access = "public"
        markings = ["LIMITE"] if row.xpath('.//*[normalize-space(text())="LIMITE"]') else []
        date = row.xpath("normalize-space(./header/span)")
        entries.append(
            Entry(
                ref,
                title,
                datetime.strptime(date, "%d/%m/%Y").date().isoformat() if date else "",
                category,
                fields,
                files,
                links,
                access,
                notice,
                markings,
                partial_links,
                extracts,
            )
        )
    next_links = page.xpath(
        '//nav[@aria-label="Select a page"]//a[contains(., "Go to the next page")]/@href'
    )
    return total, entries, next_links[0] if next_links else None, unparsed


def match(entry, case, known, terms):
    if case in entry.files:
        return "confirmed", "Interinstitutional file in the register row"
    if entry.ref.key in known:
        return "confirmed", "Exact version independently linked to the procedure"
    if entry.files or entry.ref.year < int(case[:4]):
        return None
    for i, term in enumerate(terms):
        if term and term.casefold() in entry.title.casefold():
            return ("probable" if i == 0 else "possible"), f"Literal subject phrase: {term}"
    return None


def record(batch, entry, url, case, confidence, basis):
    """Write one register row as facts: version, languages, published extracts and case links."""
    ev = Evidence("register", url, entry.ref.key, basis)
    batch.document(
        entry.ref,
        ev,
        title=entry.title,
        date=entry.date,
        category=entry.category,
        fields=entry.fields,
        access=entry.access,
        access_notice=entry.notice,
        markings=entry.markings,
        **{"register_" + k: v for k, v in metadata(entry.fields).items()},
    )
    for lang, link in entry.links.items():
        batch.language(
            entry.ref,
            lang,
            ev,
            entry.access,
            url=link,
            published_partial=lang in entry.partial_links,
        )
    for extract, lang, link in entry.extracts:
        batch.document(extract, ev, access="partial", title=entry.title)
        batch.language(extract, lang, ev, "partial", url=link, published_partial=True)
        batch.relate("published_extract_of", extract.key, entry.ref.key, ev)
        for file in set(entry.files) | {case}:
            batch.relate(
                "case_document",
                file,
                extract.key,
                ev,
                confidence if file == case else "confirmed",
            )
    for file in set(entry.files) | {case}:
        batch.relate("case_document", file, entry.ref.key, ev, confidence if file == case else "confirmed")
    return ev


def search(batch, client, case, field, value, known, terms, max_pages):
    url = (
        SEARCH
        + "?"
        + urlencode({field: value, "DocumentLanguage": "EN", "OnlyPublicDocuments": "false"})
    )
    seen_pages, seen_refs = set(), set()
    first_url = url
    read = kept = 0
    for _ in range(max_pages):
        if url in seen_pages:
            raise ValueError("Cyclic register pagination")
        seen_pages.add(url)
        total, entries, next_link, unknown = read_page(client.get("register", url, "text/html"))
        read += len(entries) + len(unknown)
        for entry in entries:
            seen_refs.add(entry.ref.key)
            result = match(entry, case, known, terms)
            if (
                not result
                and field == "DocumentNumber"
                and not entry.files
                and any(key.startswith(entry.ref.base + " ") for key in known)
            ):
                result = "probable", "Earlier/sibling version of the same sourced Council document"
            if not result:
                continue
            confidence, basis = result
            kept += 1
            record(batch, entry, url, case, confidence, basis)
        if unknown:
            batch.check("register", url, "partial", unparsed=unknown)
        if not next_link:
            break
        url = urljoin(SEARCH, next_link)
        query = parse_qs(urlsplit(url).query)
        if url.split("?")[0] != SEARCH or query.get(field) != [value]:
            raise ValueError("Next page changed register query")
    complete = not next_link and len(seen_refs) == total
    batch.check(
        "register",
        first_url,
        "parsed" if complete else "partial",
        field=field,
        value=value,
        total=total,
        pages=len(seen_pages),
        rows=read,
        kept=kept,
        records=sorted(seen_refs),
    )
