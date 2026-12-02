import re
from datetime import datetime
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from lxml import html

from ..model import Evidence, compact, link_ref, pdf_ref

CALENDAR = "https://www.consilium.europa.eu/en/meetings/calendar/"


def meeting_url(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != "www.consilium.europa.eu":
        raise ValueError("Unexpected Council meeting host")
    path = "/" + p.path.lstrip("/")
    if not path.startswith("/en/meetings/"):
        raise ValueError("Not a Council meeting URL")
    return urlunsplit((p.scheme, p.netloc, path, "", ""))


def meeting_id(url, aliases, guid=None):
    url = meeting_url(url)
    mpo = re.search(r"\((\d+)\)/?$", url)
    key = (
        ("mpo:" + mpo[1])
        if mpo
        else aliases.get(guid) or aliases.get(url) or ("council:" + guid if guid else url)
    )
    aliases[url] = key
    if guid:
        aliases[guid] = key
    return key


def matches(text, terms):
    return any(term.casefold() in text.casefold() for term in terms if term)


def calendar(batch, client, case, bodies, aliases):
    root = html.fromstring(client.get("calendar", CALENDAR, "text/html"))
    nodes = root.xpath('//li[contains(@class,"gsc-excerpt-list__item")][h3]')
    if not nodes:
        raise ValueError("Calendar list missing")
    for row in nodes:
        day = datetime.strptime(row.xpath("normalize-space(h3)"), "%d %B %Y").date().isoformat()
        for a in row.xpath('.//a[contains(@class,"excerpt-item__link")]'):
            title = compact(a.text_content())
            if matches(title, bodies):
                url = meeting_url(urljoin(CALENDAR, a.get("href")))
                key = meeting_id(url, aliases)
                ev = Evidence("calendar", CALENDAR, url, "Published calendar entry for monitored body")
                batch.add("meeting", key, ev, title=title, date=day, url=url)
                batch.relate("case_meeting", case, key, ev, "possible")
    batch.check("calendar", CALENDAR, "parsed", scope="one published calendar page", days=len(nodes))


def page(batch, client, case, url, terms, bodies, known, aliases):
    url = meeting_url(url)
    main = html.fromstring(client.get("meeting", url, "text/html")).xpath("//main")[0]
    heading = main.xpath("normalize-space(.//h1)")
    cancelled = bool(re.search(r"\bcancell?ed\b", heading, re.IGNORECASE))
    date_heading = re.sub(r"\s*[(–-]?\s*cancell?ed\)?\s*$", "", heading, flags=re.IGNORECASE)
    match = re.search(r",\s*(\d{1,2}(?:[-–]\d{1,2})? \w+ \d{4})\s*$", date_heading)
    if not match:
        raise ValueError(f"Unrecognised meeting heading: {heading}")
    date_text = re.sub(r"^(\d+)[–-]\d+", r"\1", match[1])
    day = datetime.strptime(date_text, "%d %B %Y").date().isoformat()
    # A meeting over several days keeps its actual interval ("12-13 March 2026").
    span = re.match(r"^(\d+)[–-](\d+) (\w+ \d{4})$", match[1])
    end = datetime.strptime(f"{span[2]} {span[3]}", "%d %B %Y").date().isoformat() if span else None
    key = meeting_id(url, aliases)
    number = re.search(r"Meeting n[°º]\s*(\d+)", compact(main.text_content()))
    topics = [compact(h.text_content()) for h in main.xpath(".//h3") if h.text_content().strip()]
    ev = Evidence("meeting", url, heading, "Meeting page heading and practical information")
    related, exact = [], []
    for a in main.xpath(".//a[@href]"):
        href, label = urljoin(url, a.get("href")), compact(a.text_content())
        pdf = pdf_ref(href)
        if pdf:
            exact.append((pdf, label, href))
        number_query = parse_qs(urlsplit(href).query).get("DocumentNumber")
        if number_query and urlsplit(href).hostname == "www.consilium.europa.eu":
            related.append({"number": number_query[0], "label": label, "url": href})
    case_terms = [case, *terms[:1]]
    on_agenda = any(matches(text, case_terms) for text in topics)
    supporting = any(matches(row["label"], case_terms) for row in related)
    supporting = supporting or any(
        p[0].key in known or matches(label, case_terms) for p, label, _ in exact
    )
    status = "cancelled" if cancelled else None
    batch.add(
        "meeting",
        key,
        ev,
        title=heading[: match.start()],
        date=day,
        url=url,
        number=number[1] if number else None,
        end_date=end,
        agenda=topics,
        register_references=related,
        status=status,
    )
    if on_agenda or supporting or matches(heading, bodies):
        level, basis = "possible", "Meeting of monitored body; agenda unconfirmed"
        if supporting:
            level, basis = "probable", "Case-specific paper listed among related meeting documents"
        if on_agenda:
            level, basis = "confirmed", "Case named in an agenda heading on the meeting page"
        batch.relate("case_meeting", case, key, Evidence("meeting", url, heading, basis), level)
    for (doc, lang), label, href in exact:
        # A Council agenda covers multiple files. Only import a version relevant to this case.
        agenda = "agenda" in label.lower() and on_agenda
        if doc.key not in known and not matches(label, case_terms) and not agenda:
            continue
        proof = Evidence(
            "meeting", url, href, f"Direct versioned document link on meeting page: {label}"
        )
        batch.document(doc, proof, access="public", source_label=label)
        batch.language(doc, lang, proof, "public", url=href)
        batch.relate("meeting_document", key, doc.key, proof)
        batch.relate("case_document", case, doc.key, proof, "probable" if agenda else "confirmed")
    batch.check("meeting", url, "parsed", meeting=key, numbered_links=len(related), pdf_links=len(exact))


def connect_events(batch, case):
    """Two independent identifiers: the meeting page's agenda number and dated timeline."""
    events = {
        key: data
        for kind, key, _, data in batch.facts
        if kind == "event" and data["case"] == case and data.get("links")
    }
    for kind, meeting, source, info in list(batch.facts):
        if kind != "meeting" or source.source != "meeting":
            continue
        numbers = {r["number"] for r in info["register_references"]}
        for anchor, event in events.items():
            if info["date"] != event["date"] or "CONSIL" not in event["event_type"]:
                continue
            refs = [
                (link_ref(link.get("url") or "", link.get("label") or ""), link.get("label") or "")
                for link in event["links"]
            ]
            agendas = [
                ref
                for ref, label in refs
                if ref
                and "agenda" in label.casefold()
                and f"{ref.number}/{ref.year % 100:02d}" in numbers
            ]
            if not agendas:
                continue
            tracker = next(
                ev.url
                for k, eid, ev, _ in batch.facts
                if k == "event" and eid == anchor and ev.source == "tracker"
            )
            basis = (
                f"Meeting page lists agenda number {agendas[0].number}/{agendas[0].year % 100:02d}; "
                f"same Council event date and versioned agenda in {tracker} (anchor {anchor})"
            )
            proof = Evidence("meeting", source.url, anchor, basis)
            batch.relate("case_meeting", case, meeting, proof, "probable")
            for ref, _ in refs:
                if ref:
                    batch.relate("meeting_document", meeting, ref.key, proof, "probable")


def body_name(text):
    name = " ".join(text.casefold().replace("(", " ").replace(")", " ").split())
    if re.search(r"coreper (?:part )?(?:ii|2)\b|permanent representatives committee .*part 2", name):
        return "Coreper II"
    if re.search(r"coreper (?:part )?(?:i|1)\b|permanent representatives committee .*part 1", name):
        return "Coreper I"
    if "economic and financial affairs" in name or "ecofin" in name:
        return "ECOFIN"
    if "working party on customs union" in name or "working party on the customs union" in name:
        return "Working Party on Customs Union"
    if "wp on competitiveness and growth" in name and "public procurement" in name:
        return "WP on Competitiveness and Growth (Public Procurement)"
    if "working party on public procurement" in name:
        return "Working Party on Public Procurement"
    if "competitiveness council" in name:
        return "Competitiveness Council"
    return ""


def from_events(batch, case):
    """Represent case-scoped Council sittings. Exact event references survive absent meeting numbers."""
    events, docs, titles = {}, {}, {}
    for kind, key, ev, data in batch.facts:
        if kind == "event" and data["case"] == case:
            events.setdefault(key, []).append((ev, data))
        if kind == "relation" and data["relation"] == "event_document":
            docs.setdefault(data["left"], {}).setdefault(data["right"], set()).add(ev)
        if kind in ("language", "version") and data.get("title"):
            titles.setdefault(data.get("document", key), []).append(data["title"])
    for anchor, observations in events.items():
        is_meeting = False
        for ev, event in observations:
            typ = event.get("event_type", "").rsplit("/", 1)[-1]
            level = {
                "DELIB_WP_byCONSIL": "Working party",
                "DELIB_COREPER_byCONSIL": "Coreper",
                "DELIB_byCONSIL": "Council",
            }.get(typ)
            if not level and typ in ("ADP_PARNEGM_byCOREPER", "ENDORSE_AGRPROV_COREPER_byCONSIL"):
                level = "Coreper"
            if not level or not event.get("date"):
                continue
            is_meeting = True
            refs = docs.get(anchor, {})
            agendas = set()
            for link in event.get("links") or []:
                doc = link_ref(link.get("url") or "", link.get("label") or "")
                if doc and "agenda" in (link.get("label") or "").casefold():
                    agendas.add(doc.key)
            for doc in refs:
                if any(
                    "agenda" in t.casefold() or "convocation" in t.casefold()
                    for t in titles.get(doc, [])
                ):
                    agendas.add(doc)
            explicit = [str(event.get(k) or "") for k in ("coreper", "council")]
            names = {body_name(t) for t in explicit + [t for d in agendas for t in titles.get(d, [])]}
            names.discard("")
            names = {
                n
                for n in names
                if (level == "Coreper" and n.startswith("Coreper"))
                or (level == "Working party" and n.startswith("Working Party"))
                or (level == "Council" and n in ("ECOFIN", "Competitiveness Council"))
            }
            body = names.pop() if len(names) == 1 else level
            key = "event:" + anchor
            proof = Evidence(ev.source, ev.url, anchor, "Case-scoped Council sitting: " + typ)
            batch.add(
                "meeting",
                key,
                proof,
                date=event["date"],
                title=body,
                body=body,
                event=anchor,
                agenda_versions=sorted(agendas),
            )
            batch.relate("case_meeting", case, key, proof)
        if is_meeting:
            for doc, sources in docs.get(anchor, {}).items():
                for source in sources:
                    proof = Evidence(
                        source.source,
                        source.url,
                        anchor,
                        "Exact document version listed for this Council sitting",
                    )
                    batch.relate("meeting_document", "event:" + anchor, doc, proof)
