"""Public Austrian parliamentary EU catalogue. Only the filter, robots and metadata are requested."""

import json
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from lxml import html

from ..model import Evidence, compact, procedure, reference, utcnow

ROOT = "https://www.parlament.gv.at"
FILTER = ROOT + "/Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_033&listeId=undefined&showAll=true&export=true"
PATH = re.compile(r"/gegenstand/[XVI]+/EU/[1-9][0-9]*")
AGENT = "EU-Legislative-Monitor/0.1 (+https://github.com/tborupc-netizen/EU-Legislative-Monitor)"
RAT = re.compile(r"(?:(ST|WK|CM|PE-CONS|SN|DS|AD|XT|PE) )?(\d+)/(\d{2})( (?:.+))?")
LANG = {"englisch": "en", "dänisch": "da", "deutsch": "de", "französisch": "fr"}


class Blocked(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Catalogue:
    def __init__(self):
        self.opener = build_opener(NoRedirect())
        self.last = 0.0
        self.rules = RobotFileParser()
        raw = self.read(ROOT + "/robots.txt", "text/plain", robots=True)
        self.rules.parse(raw.decode().splitlines())

    def read(self, url, mime, body=None, *, robots=False):
        metadata = url.startswith(ROOT) and url.endswith("?json=TRUE") and PATH.fullmatch(url[len(ROOT):-len("?json=TRUE")])
        if url not in (FILTER, ROOT + "/robots.txt") and not metadata:
            raise ValueError("Only Austrian filter and metadata URLs are allowed")
        if not robots and not self.rules.can_fetch(AGENT, url):
            raise Blocked("Disallowed by parliamentary robots.txt")
        time.sleep(max(0, self.last + 1 - time.monotonic()))
        self.last = time.monotonic()
        req = Request(url, data=body, headers={"User-Agent": AGENT, "Accept": mime,
                                               "Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=20) as res:
                if res.status != 200 or res.headers.get_content_type() != mime:
                    raise ValueError(f"Unexpected parliamentary response {res.status} / {res.headers.get_content_type()}")
                data = res.read(4_000_001)
                if len(data) > 4_000_000:
                    raise ValueError("Austrian response exceeded byte limit")
                return data
        except HTTPError as exc:
            if exc.code in (401, 403, 407, 429) or exc.headers.get("Retry-After"):
                exc.close()
                raise Blocked(f"Austrian source stopped at HTTP {exc.code}") from exc
            if exc.code != 303:
                exc.close()
            raise

    def search(self, case):
        year, number, kind = re.fullmatch(r"(\d{4})/(\d{4})\(([A-Z]+)\)", procedure(case)).groups()
        body = {"FART": ["INT"], "FZAHL": [number], "JAHR": [year], "TYP": [kind],
                "R_EUOE": ["EU"], "R_TYP": ["KRZL"]}
        return list_paths(json.loads(self.read(FILTER, "application/json", json.dumps(body).encode())))

    def detail(self, path):
        visited = set()
        while PATH.fullmatch(path) and path not in visited and len(visited) < 4:
            visited.add(path)
            url = ROOT + path + "?json=TRUE"
            try:
                payload = json.loads(self.read(url, "application/json"))
            except HTTPError as exc:
                with exc:
                    if exc.code != 303:
                        raise
                    path = exc.headers.get("Location", "")
                continue
            content = payload.get("content", {})
            if (payload.get("pagetype") != "eugeschichtsseite" or
                    path != f"/gegenstand/{content.get('gp_code')}/EU/{content.get('inr')}"):
                raise ValueError("Austrian JSON identity differs from requested record")
            return url, content
        raise ValueError("Invalid parliamentary metadata redirect")


def list_paths(payload):
    header = [field["label"] for field in payload["header"]]
    index = header.index("link")
    rows = payload["rows"]
    if len(rows) != payload["count"]:
        raise ValueError(f"Incomplete Austrian export: {len(rows)} of {payload['count']}")
    paths = [row[index] for row in rows]
    if any(not isinstance(p, str) or not PATH.fullmatch(p) for p in paths):
        raise ValueError("Unexpected Austrian record link")
    return list(dict.fromkeys(paths))


def identifier(label):
    origin, _, value = compact(label).partition(": ")
    if origin == "COM":
        return reference(value)
    match = RAT.fullmatch(value) if origin == "RAT" else None
    if not match:
        raise ValueError(f"Unsupported parliamentary identifier: {label}")
    series, number, short_year, version = match.groups()
    year = (1900 if int(short_year) >= 90 else 2000) + int(short_year)
    return reference(f"{series or 'ST'} {number} {year} {version or 'INIT'}", document_feed=True)


def linked_records(content):
    result = []
    for field in ("proposal", "reference", "referenced", "refagenda", "samesession"):
        entries = content.get(field, [])
        if isinstance(entries, dict):
            entries = entries.get("entries", [])
        for entry in entries:
            link = html.fragment_fromstring(entry.get("link") or "<span/>", create_parent=True)
            for path in link.xpath(".//a/@href"):
                if PATH.fullmatch(path):
                    result.append({"kind": field, "path": path, "number": entry.get("nr") or entry.get("text")})
    return result


def availability(row):
    """A national access notice has local scope. File links are never dereferenced here."""
    data = row.get("document", {}).get("list", {}).get("data", {})
    notice = data.get("tooltip", "")
    public = row.get("classification") == "PUBLIC"
    listed = public and any(
        doc.get("type") == "PDF" and re.fullmatch(r"/dokument/[XVI]+/EU/\d+/[\w.-]+\.pdf", doc.get("link") or "")
        for group in data.get("links", []) for doc in group.get("documents", [])
    )
    if "nicht öffentlich zugänglich" in notice:
        return "locally_restricted"
    return "public_pdf_listed" if listed else "no_verified_file"


def project(batch, case, url, content):
    if content.get("deleted") or content.get("intranet") != "N":
        return
    dossiers = {compact(e.get("text")) for e in content.get("interinst", {}).get("entries", [])}
    exact = case.replace("(", " ").rstrip(")") in dossiers
    if dossiers and not exact:
        return
    main = identifier(content["document"]["text"])
    links = linked_records(content)
    for position, row in enumerate([content, *content.get("samemat", [])]):
        label = row.get("document", {}).get("text", "")
        try:
            ref = identifier(label)
        except ValueError:
            batch.check("austria", url, "partial", case=case, unparsed=label)
            continue
        if ref.base != main.base:
            continue
        confidence = "confirmed" if exact and ref == main else "probable"
        basis = ("Explicit Austrian interinstitutional dossier field" if confidence == "confirmed"
                 else "Sibling version in Austrian same-matter group" if position
                 else "Exact Austrian dossier filter without a dossier field in the record")
        locator = ("samemat/" if position else "content/") + str(row.get("zitation") or label)
        ev = Evidence("austria", url, locator, basis)
        national = availability(row)
        access = "public" if national == "public_pdf_listed" else "unknown"
        extra = {}
        if not position:
            group = html.fragment_fromstring(content.get("group") or "<span/>", create_parent=True)
            extra = dict(austria_body=compact(group.text_content()), austria_links=links,
                         austria_sessions=[s["date"] for s in content.get("sessions", []) if s.get("date")],
                         austria_subject_codes=[e["code"] for e in content.get("subjectmatter", {}).get("entries", []) if e.get("code")])
        date = datetime.strptime(row["date"], "%d.%m.%Y").date().isoformat() if row.get("date") else None
        batch.document(ref, ev, title=compact(row.get("title")), date=date, access=access,
                       austria_catalogue_id=row.get("zitation"), austria_classification=row.get("classification"),
                       austria_availability=national, austria_arrival=row.get("arrival_date"),
                       austria_updated=content.get("update") if not position else None, **extra)
        if language := LANG.get(row.get("language")):
            batch.language(ref, language, ev, access, title=compact(row.get("title")))
        batch.relate("case_document", case, ref.key, ev, confidence)


def collect(batch, cases, *, client=None, history=None, limit=200, seconds=480):
    """Read each catalogue record once per sweep, oldest/unseen first across active cases."""
    paths = defaultdict(set)
    history = history or {}
    start = time.monotonic()
    url = FILTER
    try:
        client = client or Catalogue()
        for case in cases:
            if time.monotonic() - start >= seconds:
                batch.check("austria", FILTER, "partial", error="Case search time budget exhausted")
                break
            try:
                found = client.search(case)
                for path in found:
                    paths[path].add(case)
                batch.check("austria", FILTER, "parsed", case=case, catalogue_records=len(found))
            except Blocked:
                raise
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                batch.check("austria", FILTER, "failed", case=case, error=str(exc))
        # Rotate by oldest observation. Failures get a shorter retry interval than successes.
        now = datetime.fromisoformat(batch.observed)
        due = []
        for path, matched in paths.items():
            stamps = []
            for case in matched:
                stamp, status = history.get((path, case), ("", None))
                interval = timedelta(days=7) if status == "parsed" else timedelta(hours=24)
                if not stamp or datetime.fromisoformat(stamp) + interval <= now:
                    stamps.append(stamp)
            if stamps:
                due.append((min(stamps), path))
        due.sort()
        done = 0
        for _, path in due[:limit]:
            if time.monotonic() - start >= seconds:
                break
            url = ROOT + path + "?json=TRUE"
            try:
                canonical, content = client.detail(path)
                batch.captured[canonical] = utcnow()
                for case in sorted(paths[path]):
                    project(batch, case, canonical, content)
                    batch.check("austria", canonical, "parsed", case=case, catalogue_path=path)
            except Blocked:
                raise
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                for case in sorted(paths[path]):
                    batch.check("austria", url, "partial", case=case, catalogue_path=path, error=str(exc))
            done += 1
        batch.check("austria", FILTER, "deferred" if done < len(due) else "parsed",
                    attempted=done, deferred=len(due)-done)
    except (OSError, ValueError) as exc:
        batch.check("austria", url, "blocked" if isinstance(exc, Blocked) else "failed", error=str(exc))


def recent_reads(db, now):
    # Observations older than this window can be revisited alongside unseen records.
    since = (datetime.fromisoformat(now) - timedelta(days=30)).isoformat()
    result = {}
    for path, case, stamp, status in db.execute("""
        SELECT json_extract(j.value,'$.catalogue_path'),json_extract(j.value,'$.case'),r.observed,
               json_extract(j.value,'$.status') FROM runs r,json_each(r.checks) j WHERE r.observed>=?
               AND json_extract(j.value,'$.source')='austria' AND json_extract(j.value,'$.catalogue_path')
               IS NOT NULL ORDER BY r.observed""", (since,)):
        result[path, case] = (stamp, status)
    return result
