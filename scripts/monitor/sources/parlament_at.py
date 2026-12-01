"""The Austrian Parliament's EU database (EU-Datenbank) as a supplementary source of Council metadata.

The Parliament receives official Council documents from the Delegates Portal, including the metadata
of LIMITE documents, and shows them on public item pages. The adapter reads two public JSON forms:

  search   POST /Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030  (the filter behind "Suche nach Betreff")
  item     GET  /gegenstand/{GP}/EU/{number}?json=TRUE          (documented "Detailseiten im JSON-Format")

Never read: document files (PDF/DOCX) of the Parliament, the robots-disallowed document-number search
(/eu-internationales/eu-datenbank/dokumentennummer) and anything behind a login. The EU database is not
one of the Parliament's CC BY 4.0 open-data sets. Its general terms of use permit private,
non-commercial use; the owner enables live use after confirming that purpose. See docs/phase-6d-report.md.

Relations are explicit or literal, never inferred from a date or a working party:

  confirmed  the item page lists the procedure under "Interinstitutionelle Dossiers", the procedure
             number occurs in the source title, or the exact version is independently linked
  probable   the first study term occurs literally in the title (as in the Council register adapter)
  possible   another study term occurs literally in the title

A version of a base document is a separate row in the search, but its page redirects to the base item.
The base item lists its versions and language copies under "samemat". Versions with the same base
number share the base item's dossier list. Meeting dates and the working party are kept as metadata.

The "LIMITE" marking is kept as a marking. It is not an access status: the Parliament's notice that it
does not show the file says nothing about the Council's own disclosure. A "PUBLIC" marking together with
a file shown by the Parliament is recorded as a weak public assertion without a downloadable link.
"""

import hashlib
import html
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlsplit
from urllib.robotparser import RobotFileParser

from ..http import Client, Redirected, SourceError
from ..model import LEVELS, Evidence, Reference, compact, procedure

SOURCE = "parlament_at"
ROOT = "https://www.parlament.gv.at"
ROBOTS = ROOT + "/robots.txt"
SEARCH = ROOT + "/Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030&pageNumber={page}&pagesize={size}"
ITEM = ROOT + "/gegenstand/{gp}/EU/{inr}"
AGENT = "EU-Legislative-Monitor"
MODES = ("off", "live")
MIN_INTERVAL = 3.0
PAGE_SIZE = 100
# The search form fields of WFP_030 as returned by jsMode=FIELDS on 1 December 2026. JAMO is a year
# (YYYY) or a month (YYYYMM); a list of several months is not supported (only the first is used).
BASE_QUERY = {"R_07JM": ["JM"], "R_AEO": ["A"], "R_TYP": ["KRZL"], "EU": ["true"]}
LANGUAGES = {
    "englisch": "en", "deutsch": "de", "französisch": "fr", "dänisch": "da", "italienisch": "it",
    "spanisch": "es", "niederländisch": "nl", "polnisch": "pl",
}
SERIES = {"WK", "CM", "SN", "DS", "PE-CONS", "PE", "AD", "XT"}
# Council numbers as printed in the search rows ("WK 14963/26 REV1ADD5") and on the item pages
# ("RAT: WK 14963/26 REV  1 ADD  1"); Council ST numbers have no series prefix.
COUNCIL_NUMBER = re.compile(
    r"^(?:RAT:\s*)?(?:(PE[- ]CONS|WK|CM|SN|DS|PE|AD|XT|ST)\s+)?(\d{1,6})/(\d{2}|\d{4})\s*"
    r"((?:(?:REV|ADD|COR|EXT|AMD|DCL)\s*\d+\s*|INIT\s*)*)$",
    re.IGNORECASE,
)
COMMISSION_NUMBER = re.compile(r"^(?:COM:\s*)?(COM|SWD|SEC|JOIN|C)\((\d{4})\)\s*(\d+)(?:\s+(final))?", re.I)
VERSION_PART = re.compile(r"(REV|ADD|COR|EXT|AMD|DCL)\s*(\d+)", re.I)
TAG = re.compile(r"<[^>]+>")
DOSSIER = re.compile(r"(\d{4})/(\d{4})\s*\(?\s*([A-Z]{3})\s*\)?")
CHALLENGE = (b"Browser check", b"captcha", b"CAPTCHA", b"challenge-platform")
BLOCKING_HTTP = {401, 403, 407, 429}
STATE = """CREATE TABLE IF NOT EXISTS parlament_at_queries (
    case_id TEXT NOT NULL, query TEXT NOT NULL, total INTEGER, digest TEXT, complete INTEGER,
    last_full TEXT, last_checked TEXT, PRIMARY KEY(case_id, query))"""
ITEMS = """CREATE TABLE IF NOT EXISTS parlament_at_items (
    item TEXT PRIMARY KEY, row_digest TEXT, fetched TEXT)"""


class Stop(SourceError):
    """The EU database must not be contacted again in this run."""


def _bounded(env, name, default, low, high, cast=float):
    raw = env.get(name)
    if raw in (None, ""):
        return default
    value = cast(raw)
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class AtSettings:
    mode: str = "off"
    interval: float = 4.0
    max_requests: int = 60
    max_items: int = 40

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        mode = (env.get("MONITOR_AT_MODE") or "off").strip().lower()
        if mode not in MODES:
            raise ValueError("MONITOR_AT_MODE must be off or live")
        return cls(
            mode=mode,
            interval=_bounded(env, "MONITOR_AT_INTERVAL", 4.0, MIN_INTERVAL, 120.0),
            max_requests=_bounded(env, "MONITOR_AT_MAX_REQUESTS", 60, 1, 400, int),
            max_items=_bounded(env, "MONITOR_AT_MAX_ITEMS", 40, 0, 400, int),
        )

    def blocker(self):
        if self.mode == "off":
            return "Østrigs EU-database er deaktiveret (standard)."
        if self.interval < MIN_INTERVAL:
            return "Intervallet mellem forespørgsler er for kort."
        return None

    def public(self):
        return {"mode": self.mode, "interval_s": self.interval, "max_requests": self.max_requests,
                "max_items": self.max_items}


# --- Normalisation (no network) -------------------------------------------------------------------


def text(value):
    return compact(html.unescape(TAG.sub(" ", value or "")))


def day(value):
    try:
        return datetime.strptime((value or "").strip(), "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None


def year4(value):
    y = int(value)
    if y >= 100:
        return y
    return 2000 + y if y < 70 else 1900 + y


def version_of(raw):
    parts = [f"{m[1].upper()} {int(m[2])}" for m in VERSION_PART.finditer(raw or "")]
    return " ".join(parts) or "INIT"


def number(value, *, origin=None):
    """A Reference from the number forms of the search rows and item pages, or None.

    `origin` is the institution prefix the item page gives ("RAT" for the Council, "COM" for the
    Commission). Bare numbers in a search row can also be Austrian or ministry numbers (for example
    "846/26" for an Antici note), so a number counts only when the page or the copy names its origin.
    """
    raw = text(value).replace("LIMITE", "").replace("RESTREINT UE", "").replace("RESTREINT", "").strip()
    prefix = re.match(r"^(RAT|COM)\s*[:|]\s*", raw)
    if prefix:
        origin = origin or prefix[1]
        raw = raw[prefix.end():]
    if origin not in ("RAT", "COM"):
        return None
    m = COMMISSION_NUMBER.match(raw)
    if m and origin == "COM":
        series = m[1].upper()
        if series == "C":
            return None
        # The keys CELLAR gives the case documents: COM/SWD/JOIN ... FINAL, SEC ... UNSPECIFIED.
        version = "UNSPECIFIED" if series == "SEC" else "FINAL"
        return Reference("Commission", series, int(m[3]), int(m[2]), version)
    m = COUNCIL_NUMBER.match(raw)
    if not m or origin != "RAT":
        return None
    series = (m[1] or "ST").upper().replace(" ", "-")
    return Reference("Council", series, int(m[2]), year4(m[3]), version_of(m[4]))


def tentative(value):
    """The number of a search row, before its item page has confirmed the origin."""
    raw = text(value)
    return number(raw, origin="COM" if COMMISSION_NUMBER.match(raw) else "RAT")


def dossiers(entries):
    found = []
    for entry in entries or []:
        m = DOSSIER.search(entry.get("text", ""))
        if m:
            found.append(procedure(f"{m[1]}/{m[2]}({m[3]})"))
    return sorted(set(found))


def item_path(link):
    m = re.search(r"/gegenstand/([A-Z]+)/EU/(\d+)", link or "")
    return (m[1], m[2]) if m else None


@dataclass
class Row:
    """One search row: one language copy of one version."""

    item: tuple
    zitation: str
    ref: Reference | None
    number_text: str
    title: str
    received: str | None
    kind: str
    marking: str | None
    raw: list = field(repr=False, default_factory=list)

    @property
    def url(self):
        return ITEM.format(gp=self.item[0], inr=self.item[1])

    def digest(self):
        return hashlib.sha256(json.dumps(self.raw, ensure_ascii=False).encode()).hexdigest()


def rows(payload):
    """Parse the WFP_030 result list. The header is checked so that a changed layout fails loudly."""
    labels = [h.get("label") for h in payload.get("header", [])]
    expected = ["gp", "ityp", "inr", "zukz", "frist_sort", "datum_sort", "Eingelangt", "Art", "Betreff",
                "EU-Nr.", "Frist", "Nr.", "Betreff-Standard", "RSS-Descr", "link"]
    if labels != expected:
        raise ValueError(f"Unexpected EU database result columns: {labels}")
    out = []
    for r in payload.get("rows", []):
        cells = dict(zip(labels, r))
        item = item_path(cells["link"])
        if not item:
            continue
        kind = re.search(r">([A-Z-]+)<", cells["Art"] or "")
        number_text = text((cells["EU-Nr."] or "").replace("<BR>", " "))
        marking = "LIMITE" if "LIMITE" in number_text else None
        out.append(
            Row(item, cells["Nr."] or "", tentative(number_text), number_text,
                re.sub(r"\s+-\s+\w+$", "", text(cells["Betreff-Standard"])),
                day(cells["Eingelangt"]), kind[1] if kind else "", marking, r)
        )
    return payload.get("count"), payload.get("pages"), out


@dataclass
class Copy:
    """One version in one language on an item page or in its "samemat" list."""

    ref: Reference
    zitation: str
    url: str
    title: str
    language: str | None
    marking: str | None
    date: str | None
    received: str | None
    sender: str | None
    file_shown: bool


@dataclass
class Item:
    url: str
    zitation: str
    kind: str
    doktyp: str
    ref: Reference | None
    title: str
    marking: str | None
    date: str | None
    received: str | None
    sender: str | None
    language: str | None
    procedures: list
    working_party: str | None
    working_party_code: str | None
    meeting_dates: list
    subject_codes: list
    file_shown: bool
    copies: list
    related: list
    deleted: bool


def _file_shown(document):
    links = ((document or {}).get("list") or {}).get("data", {}).get("links", [])
    return any(d.get("link") for link in links for d in link.get("documents", []))


def _language(value):
    """"deutsch (orginalsprache englisch)" is a German copy; "mehrsprachig" names no single language."""
    first = ((value or "").strip().lower().split() or [""])[0]
    return LANGUAGES.get(first)


def item(payload, url):
    c = payload.get("content")
    if payload.get("pagetype") != "eugeschichtsseite" or not isinstance(c, dict):
        raise ValueError("Not an EU database item page")
    document = c.get("document") or {}
    group = c.get("group") or ""
    code = parse_qs(urlsplit(html.unescape(re.search(r'href="([^"]*)"', group)[1])).query).get("EUST", [None])[0] \
        if 'href="' in group else None
    origin, _, base_number = (c.get("base") or "").partition("|")
    base = number(base_number, origin=origin) if base_number else None
    if base and number(document.get("text") or "", origin=origin) not in (None, base):
        # The document line carries the full version, e.g. "RAT: 8190/26 REV 2 ADD 1".
        base = number(document.get("text"), origin=origin)
    copies = []
    for s in c.get("samemat") or []:
        ref = number((s.get("document") or {}).get("text", ""))  # requires "RAT:" or "COM:"
        inr = (s.get("zitation") or "").split("/")[0]
        if not ref or not inr.isdigit():
            continue
        copies.append(Copy(ref, s.get("zitation"), ITEM.format(gp=c.get("gp_code"), inr=inr), text(s.get("title")),
                           _language(s.get("language")), s.get("classification"), day(s.get("date")),
                           day(s.get("arrival_date")), s.get("arrival_from"), _file_shown(s.get("document"))))
    related = []
    for name in ("reference", "referenced", "council", "proposal"):
        for e in ((c.get(name) or {}).get("entries") or []):
            ref = number(e.get("text", ""))
            path = item_path(e.get("link", ""))
            related.append({"relation": name, "number": text(e.get("text")), "key": ref.key if ref else None,
                            "item": ITEM.format(gp=path[0], inr=path[1]) if path else None})
    return Item(
        url=url,
        zitation=c.get("zitation") or "",
        kind=c.get("type") or "",
        doktyp=c.get("doktyp") or "",
        ref=base,
        title=text(c.get("title")),
        marking=c.get("classification"),
        date=day(c.get("date") or c.get("origin_date")),
        received=day(c.get("arrival_date")),
        sender=c.get("arrival_from"),
        language=_language(c.get("language")),
        procedures=dossiers((c.get("interinst") or {}).get("entries")),
        working_party=text(group) or None,
        working_party_code=code,
        meeting_dates=sorted(filter(None, (day(s.get("date")) for s in c.get("sessions") or []))),
        subject_codes=sorted({e["code"] for e in (c.get("subjectmatter") or {}).get("entries", []) if e.get("code")}),
        file_shown=_file_shown(document),
        copies=copies,
        related=related,
        deleted=bool(c.get("deleted")),
    )


# --- Relevance and recording ------------------------------------------------------------------------


def _norm(value):
    return re.sub(r"\s+", " ", (value or "").casefold()).strip()


def phrase_in(term, title):
    """A literal phrase on word boundaries: "Artificial Intelligence Act" is not in "... Action Summit"."""
    return bool(term) and re.search(rf"(?<!\w){re.escape(_norm(term))}(?!\w)", _norm(title)) is not None


def literal_procedure(title, case):
    year, num, kind = re.fullmatch(r"(\d{4})/(\d{4})\((\w+)\)", case).groups()
    return re.search(rf"\b{year}/{num}\s*\(\s*{kind}\s*\)", title or "", re.I) is not None


def relevance(title, procedures, key, case, known, terms, year, phrase=None):
    """Why a copy belongs to the case, or None. Never by date, meeting or working party."""
    if case in procedures:
        return "confirmed", "Interinstitutional dossier listed on the Austrian EU database item"
    if key in known:
        return "confirmed", "Exact version independently linked to the procedure"
    if literal_procedure(title, case):
        return "confirmed", "Procedure number in the source title"
    if procedures or (year and year < int(case[:4])):
        return None
    if phrase and phrase_in(phrase, title):
        return "probable", f"Distinctive phrase of the original procedure title: {phrase}"
    for i, term in enumerate(terms):
        if phrase_in(term, title):
            return ("probable" if i == 0 else "possible"), f"Literal subject phrase: {term}"
    return None


def record(batch, copy, case, confidence, basis, page):
    """One version and language copy as facts. No file link is ever recorded as a downloadable URL.

    Item-level metadata (dossiers, working party, meeting dates, subject codes) is attached only to
    the copy that the item page itself describes; versions listed under "samemat" refer to the item.
    """
    ev = Evidence(SOURCE, copy.url, copy.zitation or copy.ref.key, basis)
    public = copy.marking == "PUBLIC" and copy.file_shown
    own = page is not None and copy.url == page.url
    extra = {}
    if own:
        extra = {
            "at_working_party": page.working_party,
            "at_working_party_code": page.working_party_code,
            "at_meeting_dates": page.meeting_dates,
            "at_procedures": page.procedures,
            "at_subject_codes": page.subject_codes,
            "at_related": page.related,
        }
    batch.document(
        copy.ref,
        ev,
        title=copy.title,
        date=copy.date or "",
        access="public" if public else "unknown",
        markings=[copy.marking] if copy.marking in ("LIMITE", "RESTREINT") else [],
        at_marking=copy.marking,
        at_item=page.url if page else copy.url,
        at_received=copy.received,
        at_sender=copy.sender,
        at_file_shown=copy.file_shown,
        **extra,
    )
    if copy.language:
        batch.language(copy.ref, copy.language, ev, "public" if public else "unknown",
                       at_file_shown=copy.file_shown)
    files = {case} | (set(page.procedures) if page and page.ref and copy.ref.base == page.ref.base else set())
    for file in sorted(files):
        batch.relate("case_document", file, copy.ref.key, ev, confidence if file == case else "confirmed")


def copies_of(page, row_ref):
    """The item's own copy and the versions/languages of the same base document on the item page."""
    own = (
        [Copy(page.ref, page.zitation, page.url, page.title, page.language, page.marking, page.date,
              page.received, page.sender, page.file_shown)]
        if page.ref
        else []
    )
    base = page.ref.base if page.ref else (row_ref.base if row_ref else None)
    return own + [c for c in page.copies if c.ref.base == base]


# --- Transport ----------------------------------------------------------------------------------------


class Transport:
    """Serial JSON reads with robots control, request budget, cache and stop on block."""

    def __init__(self, batch, settings, client=None):
        self.batch = batch
        self.settings = settings
        self.client = client or Client(batch, interval=max(settings.interval, MIN_INTERVAL))
        self.requests = 0
        self.items = 0
        self.stopped = None
        self.rules = None
        self.cache = {}

    def stop(self, url, reason, status="blocked"):
        if not self.stopped:
            self.stopped = reason
            self.batch.check(SOURCE, url, status, error=reason)
        raise Stop(reason)

    def permit(self, url):
        if self.rules is None:
            try:
                robots = self.client.get(SOURCE, ROBOTS, "text/plain")
            except SourceError as error:
                self.stop(url, f"robots.txt kunne ikke læses ({error}); EU-databasen kontaktes ikke")
            if any(marker in robots for marker in CHALLENGE):
                self.stop(url, "robots.txt blev besvaret med en browserkontrol; EU-databasen kontaktes ikke")
            self.rules = RobotFileParser()
            self.rules.parse(robots.decode("utf-8", "replace").splitlines())
        if not self.rules.can_fetch(AGENT, url):
            self.stop(url, "Parlamentets robots.txt tillader ikke automatisk hentning af denne adresse")

    def _budget(self, url):
        if self.stopped:
            raise Stop(self.stopped)
        if self.requests >= self.settings.max_requests:
            self.stop(url, "Kørslens forespørgselsbudget for EU-databasen er brugt", "budget")
        self.permit(url)
        self.requests += 1

    def _call(self, url, fn):
        try:
            return fn()
        except Redirected:
            raise
        except SourceError as error:
            last = self.batch.checks[-1] if self.batch.checks else {}
            if last.get("http") in BLOCKING_HTTP or "Retry-After" in str(error):
                self.stop(url, f"EU-databasen afviste forespørgslen (HTTP {last.get('http')}); stop for denne kørsel")
            raise

    def search(self, params, page=1):
        url = SEARCH.format(page=page, size=PAGE_SIZE)
        key = json.dumps([url, params], sort_keys=True)
        if key not in self.cache:
            self._budget(url)
            self.cache[key] = self._call(url, lambda: self.client.post_json(SOURCE, url, params))
        return self.cache[key]

    def item(self, url):
        """The item page as JSON. A version page redirects to its base item, which is read instead."""
        if url in self.cache:
            return self.cache[url]
        if self.items >= self.settings.max_items:
            return None
        self.items += 1
        target = url
        for _ in range(2):
            self._budget(target)
            try:
                data = self._call(target, lambda: self.client.get(SOURCE, target + "?json=TRUE", "application/json"))
                break
            except Redirected as moved:
                path = item_path(urlsplit(moved.location).path)
                if not path or urlsplit(moved.location).netloc not in ("", "www.parlament.gv.at"):
                    raise SourceError(f"Unexpected redirect target {moved.location}")
                target = ITEM.format(gp=path[0], inr=path[1])
                if target in self.cache:
                    self.cache[url] = self.cache[target]
                    return self.cache[url]
        else:
            raise SourceError("Redirect loop in the EU database")
        if any(marker in data[:2000] for marker in CHALLENGE):
            self.stop(target, "EU-databasen svarede med en browserkontrol; stop for denne kørsel")
        page = item(json.loads(data), target)
        self.cache[url] = self.cache[target] = page
        return page


# --- Planning and collection ------------------------------------------------------------------------


@dataclass(frozen=True)
class Query:
    year: int
    term: str
    reason: str

    @property
    def key(self):
        return f"{self.year}:{self.term}"


def com_display(value):
    m = re.fullmatch(r"(COM|SWD|SEC|JOIN) (\d+)/(\d{4}) \w+", value or "")
    return f"{m[1]}({m[3]}) {m[2]}" if m else None


def title_phrase(title):
    """The distinctive part of an official proposal title: the words after "... of the Council" up to the
    first comma or parenthesis, e.g. "on public contracts and concessions". None if under four words."""
    m = re.search(r"\bof the council\s+(.+?)(?:,|\(|$)", compact(title), re.I)
    phrase = compact(m[1]) if m else ""
    return phrase if len(phrase.split()) >= 4 else None


def terms_for(case, study, title=""):
    """Search terms: the procedure number as it appears in Council titles, the COM display, the
    distinctive title phrase and the study's subject terms (identifiers among them are not repeated)."""
    year, num, _ = re.fullmatch(r"(\d{4})/(\d{4})\((\w+)\)", case).groups()
    out = [f"{year}/{num}"]
    com = com_display(study.com) if study.com else None
    if com:
        out.append(com)
    phrase = title_phrase(title)
    if phrase:
        out.append(phrase)
    for term in study.terms:
        if not term or re.search(r"\d{4}/\d{4}|\b(?:COM|SWD|SEC|JOIN)\s*\(", term, re.I):
            continue
        out.append(term)
    # A search for a phrase also finds every title containing a longer phrase that includes it.
    return [t for i, t in enumerate(out)
            if not any(j != i and _norm(o) in _norm(t) and (_norm(o) != _norm(t) or j < i) for j, o in enumerate(out))]


def plan(case, study, state, now, historical, title=""):
    """Every year of the procedure once (historical), afterwards the current year (and in January the
    previous year) on every run. Old years are re-read only when a case is collected historically."""
    first = int(case[:4])
    done = {key for (c, key), entry in state.items() if c == case and entry.get("complete")}
    years = range(first, now.year + 1)
    queries = []
    for term in terms_for(case, study, title):
        for y in years:
            key = f"{y}:{term}"
            recent = y == now.year or (now.month == 1 and y == now.year - 1)
            if historical or recent or key not in done:
                queries.append(Query(y, term, "historical" if historical or key not in done else "current"))
    return queries


def load_state(db):
    db.execute(STATE)
    db.execute(ITEMS)
    return {
        (r[0], r[1]): {"total": r[2], "digest": r[3], "complete": r[4], "last_full": r[5], "last_checked": r[6]}
        for r in db.execute("SELECT * FROM parlament_at_queries")
    }, {r[0]: r[1] for r in db.execute("SELECT item,row_digest FROM parlament_at_items")}


def save_state(db, queries, items):
    with db:
        db.execute(STATE)
        db.execute(ITEMS)
        db.executemany(
            """INSERT INTO parlament_at_queries VALUES (?,?,?,?,?,?,?) ON CONFLICT(case_id,query) DO UPDATE SET
               total=excluded.total,digest=excluded.digest,complete=excluded.complete,
               last_full=coalesce(excluded.last_full,parlament_at_queries.last_full),last_checked=excluded.last_checked""",
            [(c, k, u["total"], u["digest"], int(u["complete"]), u.get("last_full"), u["last_checked"])
             for (c, k), u in queries.items()],
        )
        db.executemany(
            """INSERT INTO parlament_at_items VALUES (?,?,?) ON CONFLICT(item) DO UPDATE SET
               row_digest=excluded.row_digest,fetched=excluded.fetched""",
            [(k, d, f) for k, (d, f) in items.items()],
        )


@dataclass
class Outcome:
    mode: str
    status: str
    requests: int = 0
    queries: dict = field(default_factory=dict)
    state: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    found: dict = field(default_factory=dict)
    reason: str | None = None

    def summary(self):
        return {"mode": self.mode, "status": self.status, "requests": self.requests, "queries": self.queries,
                "items": len(self.items), "reason": self.reason}


def run_query(batch, transport, case, query):
    params = {**BASE_QUERY, "JAMO": [str(query.year)], "SUCH": [query.term]}
    found, page, pages, total = [], 1, 1, None
    while page <= pages:
        payload = transport.search(params, page)
        total, pages, part = rows(payload)
        pages = pages or 0
        found += part
        page += 1
        if page > 20:
            raise ValueError("EU database pagination limit reached")
    complete = total is not None and len({r.item for r in found}) == total
    batch.check(SOURCE, SEARCH.format(page=1, size=PAGE_SIZE), "parsed" if complete else "partial",
                case=case, year=query.year, term=query.term, reason=query.reason, total=total,
                pages=max(pages, 1), rows=len(found))
    digest = hashlib.sha256(json.dumps(sorted(r.digest() for r in found)).encode()).hexdigest()
    return found, {"total": total, "digest": digest, "complete": complete,
                   "last_full": batch.observed if complete else None, "last_checked": batch.observed}


def collect_case(batch, transport, case, study, known, state, seen_items, now, historical, outcome, title=""):
    candidates = {}
    phrase = title_phrase(title)
    for query in plan(case, study, state, now, historical, title):
        outcome.queries[query.reason] = outcome.queries.get(query.reason, 0) + 1
        try:
            found, update = run_query(batch, transport, case, query)
        except Stop:
            raise
        except (SourceError, ValueError, KeyError, TypeError) as error:
            batch.check(SOURCE, SEARCH.format(page=1, size=PAGE_SIZE), "failed", case=case, term=query.term,
                        year=query.year, error=str(error))
            outcome.status = "partial"
            continue
        outcome.state[(case, query.key)] = update
        for row in found:
            candidates.setdefault(row.url, row)
    kept, deferred, pages = {}, [], {}
    # Newest first, so that a small item budget follows the current negotiation.
    for row in sorted(candidates.values(), key=lambda r: (r.received or "", r.url), reverse=True):
        if not historical and seen_items.get(row.url) == row.digest():
            continue
        try:
            page = transport.item(row.url)
        except Stop:
            raise
        except (SourceError, ValueError, KeyError, TypeError, AttributeError) as error:
            batch.check(SOURCE, row.url, "failed", case=case, error=str(error))
            outcome.status = "partial"
            continue
        if page is None:
            deferred.append(row.url)
            continue
        outcome.items[row.url] = (row.digest(), batch.observed)
        if page.deleted or not page.ref:
            batch.check(SOURCE, page.url, "skipped", case=case, reason="deleted" if page.deleted else "no Council or Commission number")
            continue
        pages.setdefault(page.url, (page, []))[1].append(row)
    for page, via in pages.values():
        copies = copies_of(page, None)
        listed = {c.url for c in copies}
        # A row whose version page redirected here but which the item does not list itself.
        for row in via:
            if row.url not in listed and row.ref and row.ref.base == page.ref.base:
                copies.append(Copy(row.ref, row.zitation, row.url, row.title, None, row.marking, None,
                                   row.received, None, False))
                listed.add(row.url)
        for copy in copies:
            procedures = page.procedures if copy.ref.base == page.ref.base else []
            result = relevance(copy.title, procedures, copy.ref.key, case, known, study.terms, copy.ref.year, phrase)
            if result:
                record(batch, copy, case, *result, page)
                level = result[0]
                if LEVELS[level] > LEVELS.get(kept.get(copy.ref.key), 0):
                    kept[copy.ref.key] = level
    if deferred:
        batch.check(SOURCE, ROOT, "budget", case=case, deferred=len(deferred))
        if outcome.status == "parsed":
            outcome.status = "budget"
    outcome.found[case] = kept


def collect(batch, store, studies, known, settings, *, titles=None, priority_cases=(), client=None, now=None):
    """Run the EU database for every case within one shared, serial budget."""
    reason = settings.blocker()
    if reason:
        batch.check(SOURCE, SEARCH.format(page=1, size=PAGE_SIZE), "disabled", mode=settings.mode, error=reason)
        return Outcome(settings.mode, "disabled", reason=reason)
    now = now or datetime.fromisoformat(batch.observed)
    transport = Transport(batch, settings, client)
    state, seen_items = load_state(store.db)
    outcome = Outcome(settings.mode, "parsed")
    for case, study in studies.items():
        try:
            collect_case(batch, transport, case, study, known.get(case, set()), state, seen_items, now,
                         case in priority_cases, outcome, (titles or {}).get(case, ""))
        except Stop as stop:
            outcome.status = "budget" if "budget" in str(stop) else "blocked"
            outcome.reason = str(stop)
            break
    outcome.requests = transport.requests
    return outcome
