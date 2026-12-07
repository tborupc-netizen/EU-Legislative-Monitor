from collections import Counter
from datetime import date

from lxml import etree

from ..model import PROCEDURE, Evidence, compact, pdf_ref, reference, utcnow
from .meetings import matches, meeting_id, meeting_url

ROOT = "https://www.consilium.europa.eu/en/"
FEEDS = {
    "documents": "register/rss/LD.xml",
    "public": "register/rss/LPD.xml",
    "working_party": "rss/meetings.ashx?cat=wp-compet",
    "coreper": "rss/meetings.ashx?cat=coreper",
    "ministers": "rss/meetings.ashx?cat=compet",
    "ecofin": "rss/meetings.ashx?cat=ecofin",
    "customs_bodies": "rss/meetings.ashx?cat=wp-ecofin",
    "press": "rss/pressreleases.ashx",
}
ATOM = "{http://www.w3.org/2005/Atom}"


def read(client, name):
    url = ROOT + FEEDS[name]
    xml = etree.fromstring(
        client.get("rss", url, "text/xml,application/rss+xml,application/xml"),
        parser=etree.XMLParser(resolve_entities=False, no_network=True),
    )
    if xml.tag != "rss" or xml.find("channel") is None:
        raise ValueError("Expected an RSS channel")
    return xml


def disclosure(item, ref):
    link = item.findtext("link") or ""
    pdf = pdf_ref(link, document_feed=True)
    content = (item.findtext(ATOM + "content") or "").lower()
    if "partially" in content or "redacted" in content:
        return "partial"
    if "not accessible" in content or "not public" in content:
        return "not_public"
    if ref and pdf and pdf[0] == ref:
        return "public"
    return "unknown"


def members(xml):
    entries = []
    for item in xml.findall("channel/item"):
        title = compact(item.findtext("title"))
        try:
            ref = reference(title, document_feed=True)
        except ValueError:
            ref = None
        entries.append(
            (
                compact(item.findtext("guid")),
                ref.base if ref else "",
                ref.key if ref else "",
                disclosure(item, ref),
                item.findtext(ATOM + "updated") or "",
            )
        )
    return entries


def observe(batch, client, name):
    xml = read(client, name)
    observed = utcnow()
    batch.captured[ROOT + FEEDS[name]] = observed
    if name in ("documents", "public"):
        batch.feed_windows.append((name, observed, members(xml)))
    return xml


def feed(batch, client, name, case, terms, bodies, known, aliases, today):
    project(batch, observe(batch, client, name), name, case, terms, bodies, known, aliases, today)


def project(batch, xml, name, case, terms, bodies, known, aliases, today):
    url = ROOT + FEEDS[name]
    items = xml.findall("channel/item")
    dates, fields = Counter(), set()
    public_links = unavailable = 0
    for item in items:
        fields.update(etree.QName(e).localname for e in item)
        guid = item.findtext("guid") or ""
        link = item.findtext("link") or ""
        title = compact(item.findtext("title"))
        desc = compact(item.findtext("description"))
        day = (item.findtext(ATOM + "updated") or "")[:10]
        if day:
            dates[day] += 1
        if name in ("documents", "public"):
            public_links += int(pdf_ref(link, document_feed=True) is not None)
            unavailable += int("not accessible" in (item.findtext(ATOM + "content") or "").lower())
            try:
                # LD and LPD are document feeds: declassified versions (DCL) and the AD/XT series occur.
                ref = reference(title, document_feed=True)
            except ValueError:
                batch.check("rss", url, "partial", unparsed=title)
                continue
            explicit = {m[0].replace(" ", "") for m in PROCEDURE.finditer(desc)}
            established = ref.key in known or case in explicit
            if explicit and not established:
                continue
            if not established and (ref.year < int(case[:4]) or not matches(desc, terms)):
                continue
            proof = Evidence(
                "rss",
                url,
                guid,
                "Exact case document identifier"
                if established
                else "Literal case search term in RSS document subject",
            )
            pdf = pdf_ref(link, document_feed=True)
            content = item.findtext(ATOM + "content") or ""
            access = disclosure(item, ref)
            listed = bool(pdf and pdf[0] == ref)
            batch.document(
                ref, proof, title=desc, access=access, feed_updated=day, guid=guid, listed_pdf=listed
            )
            if listed:
                partial = "EXT " in ref.version or any(
                    t in content.lower()
                    for t in ("public version", "redacted version", "partially accessible version")
                )
                batch.language(ref, pdf[1], proof, access, url=link, published_partial=partial)
            batch.relate(
                "case_document", case, ref.key, proof, "confirmed" if established else "probable"
            )
        elif name == "press":
            if matches(title + " " + desc, terms):
                ev = Evidence("rss", url, guid, "Search phrase in press title/description")
                batch.add(
                    "milestone",
                    guid,
                    ev,
                    case=case,
                    title=title,
                    description=desc,
                    date=day,
                    url=link,
                    categories=item.xpath("category/text()"),
                )
        elif day and (matches(title, bodies) or matches(desc, terms)):
            # Narrow body-only candidates to the window around this observation.
            if abs((date.fromisoformat(day) - today).days) > 100:
                continue
            url_meeting = meeting_url(link)
            key = meeting_id(url_meeting, aliases, guid)
            mentions = matches(desc, [case])
            subject = matches(desc, terms)
            ev = Evidence(
                "rss",
                url,
                guid,
                "Case named in meeting description"
                if mentions
                else "Monitored body or supplementary search term in RSS",
            )
            batch.add(
                "meeting",
                key,
                ev,
                title=title,
                date=day,
                guid=guid,
                url=url_meeting,
                description=desc,
                status="cancelled" if "cancelled" in title.lower() else None,
            )
            batch.relate(
                "case_meeting",
                case,
                key,
                ev,
                "confirmed" if mentions else "probable" if subject else "possible",
            )
    counts = (
        {"pdf_links": public_links, "explicitly_unavailable": unavailable}
        if name in ("documents", "public")
        else {}
    )
    batch.check(
        "rss",
        url,
        "parsed",
        feed=name,
        case=case,
        count=len(items),
        fields=sorted(fields),
        **counts,
        first=min(dates, default=None),
        last=max(dates, default=None),
        future_dated=sum(n for d, n in dates.items() if d > today.isoformat()),
        recent_day_counts=dict(sorted(dates.items())[-8:]),
        ttl=xml.findtext("channel/ttl"),
    )
