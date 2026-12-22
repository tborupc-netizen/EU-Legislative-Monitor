"""The Austrian Parliament's EU database (EU-Datenbank) as a supplementary source of Council metadata.

The Parliament receives official Council documents from the Delegates Portal, including the metadata
of LIMITE documents, and shows them on public item pages. The adapter reads three public JSON forms:

  search    POST /Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030  (the filter behind "Suche nach Betreff")
  sessions  POST /Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_031  (documents of a body's sessions per month)
  item      GET  /gegenstand/{GP}/EU/{number}?json=TRUE          (documented "Detailseiten im JSON-Format")

Never read: document files (PDF/DOCX) of the Parliament, the robots-disallowed document-number search
(/eu-internationales/eu-datenbank/dokumentennummer) and anything behind a login. The EU database is not
one of the Parliament's CC BY 4.0 open-data sets. Its general terms of use permit private,
non-commercial use; the owner enables live use after confirming that purpose. See docs/phase-6d-report.md.

Relations are explicit or literal, never inferred from a date, a working party or a subject code alone:

  confirmed  the item page lists the procedure under "Interinstitutionelle Dossiers", the procedure
             number occurs in the source title, the exact version is independently linked, or an
             official agenda (CM) lists a document that is confirmed for the case
  probable   the first study term or the distinctive title phrase occurs literally in the title, or the
             item names a confirmed case document as its Commission proposal
  possible   another study term occurs literally in the title, the item refers to a confirmed case
             document, or it was distributed for a session whose official agenda is confirmed

A version of a base document is a separate row in the search, but its page redirects to the base item.
The base item lists its versions and language copies under "samemat".

Phase 6E: collection is a persistent queue in the checkpoint (tables parlament_at_tasks,
parlament_at_pending, parlament_at_item_cache), saved in the same SQLite transaction as the facts. A
search is complete only when every result page was read and every row's item page has been processed
for that case. Rows found on a page are kept even if a later page or item read fails. The request
budget is shared round-robin between cases: first the current monitoring of every case, then
historical, discovery and revisit work. Session searches (WFP_031) and links between item pages
(agenda, reference, referenced, council, proposal, samesession) find documents whose titles do not
name the case; whether such a document belongs to the case is still decided by the rules above.

The "LIMITE" marking is kept as a marking. It is not an access status: the Parliament's notice that it
does not show the file says nothing about the Council's own disclosure. A "PUBLIC" marking together with
a file shown by the Parliament is recorded as a weak public assertion without a downloadable link.
For a public English copy the address of the Parliament's PDF (/dokument/{GP}/EU/{nr}/....pdf, as the
item page lists it) is kept as `at_file_link`, so the site can link to it. It is never requested, and it
is not the language fact's `url`, so the indexer never downloads it. German copies get no file link.
A public multilingual copy ("mehrsprachig", for example the Council's transmission of a national
parliament's opinion) names no single language and has no language fact; its address is kept as
`at_file_link` with `at_file_language` "mul" (ISO 639-2: multiple languages) on the version fact.

Sessions: an item page lists the body's sessions that the document was distributed for. An official
agenda (CM) that lists a confirmed case document confirms that the case was on that session's agenda.
A confirmed case document assigned to a session makes the case's treatment there probable. Both are
explicit source associations; a document date never creates a meeting.
"""

import hashlib
import html
import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from urllib.robotparser import RobotFileParser

from .. import deadline
from ..http import Client, Redirected, SourceError
from ..model import LEVELS, Evidence, Reference, compact, procedure

SOURCE = "parlament_at"
ROOT = "https://www.parlament.gv.at"
ROBOTS = ROOT + "/robots.txt"
FORM = ROOT + "/Filter/api/json/post?jsMode=EVAL&FBEZ={form}&pageNumber={page}&pagesize={size}"
SEARCH = FORM.replace("{form}", "WFP_030")
ITEM = ROOT + "/gegenstand/{gp}/EU/{inr}"
AGENT = "EU-Legislative-Monitor"
MODES = ("off", "live")
MIN_INTERVAL = 3.0
PAGE_SIZE = 100
MAX_PAGES = 20
# The search form fields of WFP_030 as returned by jsMode=FIELDS on 1 December 2026. JAMO is a year
# (YYYY) or a month (YYYYMM); a list of several months is not supported (only the first is used).
BASE_QUERY = {"R_07JM": ["JM"], "R_AEO": ["A"], "R_TYP": ["KRZL"], "EU": ["true"]}
# WFP_031 ("Gremien"), checked with jsMode=FIELDS on 2 December 2026: R_AKTJM (AKT or JM), JAMO,
# EUST (body code) and TOPLUS ("Auch Dokumente, die diese Sitzung betreffen").
SESSION_QUERY = {"R_AKTJM": ["JM"], "TOPLUS": ["true"]}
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
# Circuit breaker: after this many consecutive requests without any HTTP response (connection refused,
# reset, unreachable network or timeout) the database is not contacted again in the run. Each such
# request costs up to two 16 s attempts; on 7 December 2026, 54 of them took about 28 minutes.
NETWORK_FAILURE_LIMIT = 3
# Coreper and Council configurations hold sessions on many files. Their months are not searched
# wholesale; their documents are reached through agendas and links instead.
BROAD_BODY = re.compile(r"^(?:R-00[12]0|R[A-Z]+)$")
SEARCH_STATES = ("planned", "partial", "results_incomplete", "items_pending", "items_done", "complete")
LINK_LIMIT = 40
STATE = """CREATE TABLE IF NOT EXISTS parlament_at_queries (
    case_id TEXT NOT NULL, query TEXT NOT NULL, total INTEGER, digest TEXT, complete INTEGER,
    last_full TEXT, last_checked TEXT, PRIMARY KEY(case_id, query))"""
ITEMS = """CREATE TABLE IF NOT EXISTS parlament_at_items (
    item TEXT PRIMARY KEY, row_digest TEXT, fetched TEXT)"""
QUEUE = (
    """CREATE TABLE IF NOT EXISTS parlament_at_tasks (
    case_id TEXT NOT NULL, task TEXT NOT NULL, kind TEXT NOT NULL, params TEXT NOT NULL,
    reason TEXT NOT NULL, state TEXT NOT NULL, next_page INTEGER NOT NULL DEFAULT 1, pages INTEGER,
    total INTEGER, items TEXT NOT NULL DEFAULT '[]', digest TEXT, attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, results_complete TEXT,
    completed TEXT, due TEXT, rows_read INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(case_id, task))""",
    """CREATE TABLE IF NOT EXISTS parlament_at_pending (
    case_id TEXT NOT NULL, item TEXT NOT NULL, task TEXT, origin TEXT NOT NULL,
    depth INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL, row_digest TEXT, number TEXT, title TEXT,
    received TEXT, session TEXT, grp TEXT, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT,
    discovered TEXT NOT NULL, processed TEXT, result TEXT, info TEXT, PRIMARY KEY(case_id, item))""",
    """CREATE TABLE IF NOT EXISTS parlament_at_item_cache (
    item TEXT PRIMARY KEY, fetched TEXT NOT NULL, data TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS parlament_at_alias (item TEXT PRIMARY KEY, target TEXT NOT NULL)""",
)


class Stop(SourceError):
    """The EU database must not be contacted again in this run."""

    def __init__(self, reason, status="blocked"):
        super().__init__(reason)
        self.status = status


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
    max_requests: int = 120
    max_items: int = 100
    revisit_days: int = 30
    item_revisit_days: int = 90
    max_depth: int = 2

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        mode = (env.get("MONITOR_AT_MODE") or "off").strip().lower()
        if mode not in MODES:
            raise ValueError("MONITOR_AT_MODE must be off or live")
        return cls(
            mode=mode,
            interval=_bounded(env, "MONITOR_AT_INTERVAL", 4.0, MIN_INTERVAL, 120.0),
            max_requests=_bounded(env, "MONITOR_AT_MAX_REQUESTS", 120, 1, 1500, int),
            max_items=_bounded(env, "MONITOR_AT_MAX_ITEMS", 100, 0, 1500, int),
            revisit_days=_bounded(env, "MONITOR_AT_REVISIT_DAYS", 30, 1, 365, int),
            item_revisit_days=_bounded(env, "MONITOR_AT_ITEM_REVISIT_DAYS", 90, 1, 730, int),
            max_depth=_bounded(env, "MONITOR_AT_MAX_DEPTH", 2, 0, 3, int),
        )

    def blocker(self):
        if self.mode == "off":
            return "Østrigs EU-database er deaktiveret (standard)."
        if self.interval < MIN_INTERVAL:
            return "Intervallet mellem forespørgsler er for kort."
        return None

    def public(self):
        return {"mode": self.mode, "interval_s": self.interval, "max_requests": self.max_requests,
                "max_items": self.max_items, "revisit_days": self.revisit_days,
                "item_revisit_days": self.item_revisit_days, "max_depth": self.max_depth}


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


def base_of(key):
    """'WK 14963/2026 REV 1' -> 'WK 14963/2026'. Every project key has a two-token base."""
    return " ".join((key or "").split()[:2])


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


def item_url(link):
    path = item_path(link)
    return ITEM.format(gp=path[0], inr=path[1]) if path else None


@dataclass
class Row:
    """One search row: one language copy of one version. Session rows also carry the session date."""

    item: tuple
    zitation: str
    ref: Reference | None
    number_text: str
    title: str
    received: str | None
    kind: str
    marking: str | None
    raw: list = field(repr=False, default_factory=list)
    session: str | None = None
    group: str | None = None

    @property
    def url(self):
        return ITEM.format(gp=self.item[0], inr=self.item[1])

    def digest(self):
        return hashlib.sha256(json.dumps(self.raw, ensure_ascii=False).encode()).hexdigest()


LAYOUTS = {
    # WFP_030, 1 December 2026
    "search": ["gp", "ityp", "inr", "zukz", "frist_sort", "datum_sort", "Eingelangt", "Art", "Betreff",
               "EU-Nr.", "Frist", "Nr.", "Betreff-Standard", "RSS-Descr", "link"],
    # WFP_031 with TOPLUS, 2 December 2026: "Datum" is the session date, not the receipt date.
    "sessions": ["gp", "ityp", "inr", "zukz", "datumsort", "Datum", "Art", "Betreff", "EU-Nr.", "Nr.",
                 "Arbeitsgruppe", "Betreff-Standard", "RSS-Descr", "link"],
}


def rows(payload, layout="search"):
    """Parse a result list. The header is checked so that a changed layout fails loudly."""
    labels = [h.get("label") for h in payload.get("header", [])]
    expected = LAYOUTS[layout]
    if labels != expected:
        raise ValueError(f"Unexpected EU database result columns: {labels}")
    out = []
    for r in payload.get("rows", []):
        cells = dict(zip(labels, r))
        path = item_path(cells["link"])
        if not path:
            continue
        kind = re.search(r">([A-Z-]+)<", cells["Art"] or "")
        number_text = text((cells["EU-Nr."] or "").replace("<BR>", " "))
        marking = "LIMITE" if "LIMITE" in number_text else None
        session = day(cells.get("Datum")) if layout == "sessions" else None
        received = day(cells.get("Eingelangt")) if layout == "search" else None
        out.append(
            Row(path, cells["Nr."] or "", tentative(number_text), number_text,
                re.sub(r"\s+-\s+\w+$", "", text(cells["Betreff-Standard"])),
                received, kind[1] if kind else "", marking, r, session)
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
    # The file's address on parlament.gv.at, for a link only: the adapter never reads the file.
    file_link: str | None = None
    # The source gives the language as "mehrsprachig": one file in several languages.
    multilingual: bool = False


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
    agenda_refs: list = field(default_factory=list)
    same_session: list = field(default_factory=list)
    file_link: str | None = None
    # False for an item cached before file links were parsed; such a public item is read once more.
    file_link_checked: bool = False
    multilingual: bool = False
    # False for an item cached before multilingual copies were recognised (December 2026); an item with a
    # public copy in no known language is read once more.
    languages_checked: bool = False

    @property
    def is_agenda(self):
        return self.doktyp == "EUTO" or (self.ref is not None and self.ref.series == "CM"
                                         and re.search(r"\bDate:", self.title or "") is not None)

    @property
    def body_name(self):
        """The English body of an agenda ("Working Party on ... Date: ..."), else the German group name."""
        if self.is_agenda and " Date:" in (self.title or ""):
            return compact(self.title.split(" Date:")[0])
        return self.working_party


def _file_shown(document):
    links = ((document or {}).get("list") or {}).get("data", {}).get("links", [])
    return any(d.get("link") for link in links for d in link.get("documents", []))


FILE_PATH = re.compile(r"/dokument/[A-Z]+/EU/\d+/[A-Za-z0-9_.-]+\.pdf")


def _file_link(document):
    """The address of the item's PDF on parlament.gv.at, or None. Only the address is kept: the
    file itself is never requested. Any other host, path or file type is ignored."""
    links = ((document or {}).get("list") or {}).get("data", {}).get("links", [])
    for link in links:
        for d in link.get("documents", []):
            path = d.get("link") or ""
            if (d.get("type") or "").upper() == "PDF" and FILE_PATH.fullmatch(path):
                return ROOT + path
    return None


def _language(value):
    """"deutsch (orginalsprache englisch)" is a German copy; "mehrsprachig" names no single language."""
    first = ((value or "").strip().lower().split() or [""])[0]
    return LANGUAGES.get(first)


def _multilingual(value):
    """"mehrsprachig": one file in several languages, for example a Council cover note with a national
    parliament's opinion in its own language (ST 16880/26, observed 7 December 2026)."""
    return ((value or "").strip().lower().split() or [""])[0] == "mehrsprachig"


def _entry(relation, number_text, link):
    ref = number(number_text or "")
    return {"relation": relation, "number": text(number_text), "key": ref.key if ref else None,
            "base": ref.base if ref else None, "item": item_url(link)}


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
                           day(s.get("arrival_date")), s.get("arrival_from"), _file_shown(s.get("document")),
                           _file_link(s.get("document")), multilingual=_multilingual(s.get("language"))))
    related = []
    for name in ("reference", "referenced", "council", "proposal"):
        for e in ((c.get(name) or {}).get("entries") or []):
            related.append(_entry(name, e.get("text", ""), e.get("link", "")))
    agenda = [_entry("agenda", e.get("text", ""), e.get("link", ""))
              for e in ((c.get("agenda") or {}).get("entries") or [])]
    same = []
    for s in c.get("samesession") or []:
        entry = _entry("samesession", s.get("nr", ""), s.get("link", ""))
        entry.update(type=s.get("type"), listed=day(s.get("date")))
        same.append(entry)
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
        agenda_refs=agenda,
        same_session=same,
        file_link=_file_link(document),
        file_link_checked=True,
        multilingual=_multilingual(c.get("language")),
        languages_checked=True,
    )


def _ref_json(ref):
    return [ref.institution, ref.series, ref.number, ref.year, ref.version] if ref else None


def _ref_load(value):
    return Reference(*value) if value else None


def dump_item(page):
    """A compact, JSON-safe form of a parsed item for the checkpoint cache (no raw page)."""
    data = asdict(page)
    data["ref"] = _ref_json(page.ref)
    data["copies"] = [{**asdict(c), "ref": _ref_json(c.ref)} for c in page.copies]
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def load_item(raw):
    data = json.loads(raw)
    data["ref"] = _ref_load(data["ref"])
    data["copies"] = [Copy(**{**c, "ref": _ref_load(c["ref"])}) for c in data["copies"]]
    return Item(**data)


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


def linked_relevance(page, case, known_bases, anchors, parent=None, agenda_sessions=frozenset(), start=None):
    """Relevance from explicit links between item pages, for an item without title or dossier evidence.

    `known_bases` are bases confirmed for the case, `anchors` the case's defining proposal documents
    (Commission proposal and its Council transmission). `parent` and `agenda_sessions` are accepted for
    compatibility and not used. A shared working party, session, subject code or date alone never
    counts. A page dated before the case's Commission proposal (`start`) is never the case's through
    links: links match base documents, and an earlier version of a later case document predates the case.
    """
    if page.procedures and case not in page.procedures:
        return None
    if page.ref and page.ref.year < int(case[:4]):
        return None
    dated = page.date or page.received
    if start and dated and dated < start:
        return None
    if page.is_agenda:
        listed = sorted({e["base"] for e in page.agenda_refs if e["base"] in known_bases})
        if listed:
            return "confirmed", f"Official agenda lists {listed[0]}, which is confirmed for the case"
    proposals = sorted({e["base"] for e in page.related if e["relation"] == "proposal" and e["base"] in anchors})
    if proposals:
        return "probable", f"Item names {proposals[0]} as its Commission proposal"
    # A reference to a case document, but not to an agenda: many documents name the agenda of the
    # meeting they were distributed for.
    cited = sorted({e["base"] for e in page.related if e["base"] in known_bases and not e["base"].startswith("CM ")})
    if cited:
        return "possible", f"Item refers to {cited[0]}, which is confirmed for the case"
    # Distribution for a session where the case was treated, or a reference *from* a case document,
    # is not evidence: the acceptance review (2 December 2026) found that such documents were mostly
    # other items of the same working party (WCO positions, digital partnerships, presidency priorities).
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
        if page.agenda_refs:
            extra["at_agenda_references"] = [e["key"] or e["number"] for e in page.agenda_refs]
    # A public multilingual copy has no language fact, so the address of its PDF is kept on the version
    # fact, marked "mul". Like the English link it is never requested and is not a `url`.
    multilingual = bool(public and copy.multilingual and copy.file_link)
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
        at_file_link=copy.file_link if multilingual else None,
        at_file_language="mul" if multilingual else None,
        **extra,
    )
    if copy.language:
        # A direct link to the Parliament's file only for a public English copy; a German copy keeps
        # the item page only. The key is not "url", so the file is never downloaded or indexed.
        link = copy.file_link if public and copy.language == "en" else None
        batch.language(copy.ref, copy.language, ev, "public" if public else "unknown",
                       at_file_shown=copy.file_shown, at_file_link=link)
    files = {case} | (set(page.procedures) if page and page.ref and copy.ref.base == page.ref.base else set())
    for file in sorted(files):
        batch.relate("case_document", file, copy.ref.key, ev, confidence if file == case else "confirmed")


def meeting_key(code, date):
    return f"at:{code}:{date}"


def record_sessions(batch, page, case, level, basis):
    """Meetings from the item's explicit session list, never from its document date.

    An official agenda confirmed for the case confirms the case's treatment at its sessions. Another
    confirmed or probable case document assigned to a session makes the treatment probable. The
    document-to-session assignment itself is explicit in the source.
    """
    code = page.working_party_code
    if not code or not page.meeting_dates or not page.ref or level not in ("confirmed", "probable"):
        return []
    found = []
    for date in page.meeting_dates:
        key = meeting_key(code, date)
        if page.is_agenda and level == "confirmed":
            case_level, why = "confirmed", f"Official agenda {page.ref.key} for this session: {basis}"
        else:
            case_level = "probable"
            why = f"Case document {page.ref.key} ({level}) is assigned to this session in the Austrian EU database"
        ev = Evidence(SOURCE, page.url, f"session {date}", why)
        # Only an agenda names the body in English; other pages keep the German group as metadata,
        # so the order of facts never replaces the English name.
        names = {"title": page.body_name, "body": page.body_name} if page.is_agenda else {}
        batch.add("meeting", key, ev, date=date, at_working_party=page.working_party,
                  at_working_party_code=code, agenda_versions=[page.ref.key] if page.is_agenda else [], **names)
        batch.relate("case_meeting", case, key, ev, case_level)
        link = Evidence(SOURCE, page.url, f"session {date}",
                        "Document assigned to this session in the Austrian EU database")
        batch.relate("meeting_document", key, page.ref.key, link, "confirmed")
        found.append(key)
    return found


def copies_of(page, row_ref):
    """The item's own copy and the versions/languages of the same base document on the item page."""
    own = (
        [Copy(page.ref, page.zitation, page.url, page.title, page.language, page.marking, page.date,
              page.received, page.sender, page.file_shown, page.file_link, page.multilingual)]
        if page.ref
        else []
    )
    base = page.ref.base if page.ref else (row_ref.base if row_ref else None)
    return own + [c for c in page.copies if c.ref.base == base]


# --- Transport ----------------------------------------------------------------------------------------


def _without_links(page):
    """An item cached before file links were parsed that shows a public file, or cached before
    multilingual copies were recognised that shows a public file in no known language: it is read once
    more, so the address of a public English or multilingual PDF can be kept."""
    public = [c for c in [page, *page.copies] if c.file_shown and c.marking == "PUBLIC"]
    if not page.file_link_checked and public:
        return True
    return not page.languages_checked and any(c.language is None for c in public)


class Transport:
    """Serial JSON reads with robots control, request budget, cache and stop on block.

    `cache` maps a base item URL to (fetched, Item) and persists across runs; `aliases` maps version
    pages to their base item. A cached item younger than `fresh_days` is reused without a request.
    """

    def __init__(self, batch, settings, client=None, cache=None, aliases=None, now=None, fresh_days=None):
        self.batch = batch
        self.settings = settings
        # The persistent queue handles retries. A socket failure must not spend two timeouts on
        # one task before the circuit breaker can observe it and give other sources time to run.
        self.client = client or Client(batch, interval=max(settings.interval, MIN_INTERVAL), retries=0)
        self.requests = 0
        self.items = 0
        self.stopped = None
        self.stop_status = None
        self.rules = None
        self.pages = {}
        self.cache = cache if cache is not None else {}
        self.aliases = aliases if aliases is not None else {}
        self.now = now
        self.fresh_days = settings.item_revisit_days if fresh_days is None else fresh_days
        self.refreshed = set()
        self.network_failures = 0

    def stop(self, url, reason, status="blocked"):
        if not self.stopped:
            self.stopped = reason
            self.stop_status = status
            self.batch.check(SOURCE, url, status, error=reason)
        raise Stop(self.stopped, self.stop_status)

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

    def exhausted(self):
        return bool(self.stopped) or self.requests >= self.settings.max_requests

    def _budget(self, url):
        if self.stopped:
            raise Stop(self.stopped, self.stop_status)
        if deadline.expired():
            self.stop(url, deadline.REASON, "budget")
        if self.requests >= self.settings.max_requests:
            self.stop(url, "Kørslens forespørgselsbudget for EU-databasen er brugt", "budget")
        self.permit(url)
        if deadline.expired():
            self.stop(url, deadline.REASON, "budget")
        self.requests += 1

    def _call(self, url, fn):
        try:
            result = fn()
        except Redirected:
            self.network_failures = 0
            raise
        except SourceError as error:
            last = self.batch.checks[-1] if self.batch.checks else {}
            if last.get("http") in BLOCKING_HTTP or "Retry-After" in str(error):
                self.stop(url, f"EU-databasen afviste forespørgslen (HTTP {last.get('http')}); stop for denne kørsel")
            if last.get("source") == SOURCE and last.get("status") == "failed" and last.get("http") in (None, 502, 503, 504):
                self.network_failures += 1
                if self.network_failures >= NETWORK_FAILURE_LIMIT:
                    self.stop(url, f"EU-databasen kunne ikke nås ({self.network_failures} netværksfejl i træk, "
                                   f"senest: {error}); stop for denne kørsel")
            else:
                self.network_failures = 0
            raise
        self.network_failures = 0
        return result

    def search(self, form, params, page=1):
        url = FORM.format(form=form, page=page, size=PAGE_SIZE)
        key = json.dumps([url, params], sort_keys=True)
        if key not in self.pages:
            self._budget(url)
            self.pages[key] = self._call(url, lambda: self.client.post_json(SOURCE, url, params))
        return self.pages[key]

    def cached(self, url, max_age=None):
        """A cached item without a request, if it is fresh enough, else None."""
        target = self.aliases.get(url, url)
        entry = self.cache.get(target)
        if not entry:
            return None
        fetched, page = entry
        if target in self.refreshed:
            return page
        if not self._fresh(fetched, max_age) or _without_links(page):
            return None
        return page

    def _fresh(self, fetched, max_age=None):
        age = max_age if max_age is not None else self.fresh_days
        if age == 0:
            return False
        return not (self.now and fetched and datetime.fromisoformat(fetched) < self.now - timedelta(days=age))

    def _fallback(self, url, max_age=None):
        """With the item budget used, a fresh cached item that only lacks file links is used as it is;
        it is read again in a later run."""
        entry = self.cache.get(self.aliases.get(url, url))
        if entry and self._fresh(entry[0], max_age) and _without_links(entry[1]):
            return entry[1]
        return None

    def item(self, url, max_age=None):
        """The item page. A version page redirects to its base item, which is read instead.

        Returns None when the item budget of this run is used; the caller keeps the row pending.
        """
        hit = self.cached(url, max_age)
        if hit is not None:
            return hit
        if self.items >= self.settings.max_items or self.exhausted():
            old = self._fallback(url, max_age)
            if old is not None:
                return old
        if self.items >= self.settings.max_items:
            return None
        if self.exhausted():
            self._budget(url)  # raises Stop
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
                    raise SourceError(f"Unexpected redirect target {moved.location}") from None
                target = ITEM.format(gp=path[0], inr=path[1])
                self.aliases[url] = target
                if target in self.refreshed:
                    return self.cache[target][1]
        else:
            raise SourceError("Redirect loop in the EU database")
        if any(marker in data[:2000] for marker in CHALLENGE):
            self.stop(target, "EU-databasen svarede med en browserkontrol; stop for denne kørsel")
        page = item(json.loads(data), target)
        stamp = self.batch.observed
        self.cache[target] = (stamp, page)
        self.refreshed.add(target)
        return page


# --- Search basis ---------------------------------------------------------------------------------


def com_display(value):
    m = re.fullmatch(r"(COM|SWD|SEC|JOIN) (\d+)/(\d{4}) \w+", value or "")
    return f"{m[1]}({m[3]}) {m[2]}" if m else None


def title_phrase(title):
    """The distinctive part of an official proposal title: the words after "... of the Council" up to the
    first comma or parenthesis, e.g. "on public contracts and concessions". None if under four words."""
    m = re.search(r"\bof the council\s+(.+?)(?:,|\(|$)", compact(title), re.I)
    phrase = compact(m[1]) if m else ""
    return phrase if len(phrase.split()) >= 4 else None


def short_name(title):
    """The short title in the final parenthesis of an official title, e.g. "(Public Procurement Act)"."""
    m = re.search(r"\(([A-Z][A-Za-z\- ]{3,60}(?:Act|Regulation|Code|Directive|Package))\)\s*$", compact(title))
    return m[1] if m else None


def terms_for(case, study, title=""):
    """Search terms: the procedure number as it appears in Council titles, the COM display, the
    distinctive title phrase, the short title of the official title and the study's subject terms
    (identifiers among them are not repeated)."""
    year, num, _ = re.fullmatch(r"(\d{4})/(\d{4})\((\w+)\)", case).groups()
    out = [f"{year}/{num}"]
    com = com_display(study.com) if study.com else None
    if com:
        out.append(com)
    phrase = title_phrase(title)
    if phrase:
        out.append(phrase)
    name = short_name(title)
    if name:
        out.append(name)
    for term in study.terms:
        if not term or re.search(r"\d{4}/\d{4}|\b(?:COM|SWD|SEC|JOIN)\s*\(|^\d{5}[A-Z]{1,2}\d{4}|^(?:COM|SWD|SEC|JOIN) \d", term, re.I):
            continue
        out.append(term)
    # A search for a phrase also finds every title containing a longer phrase that includes it.
    return [t for i, t in enumerate(out)
            if not any(j != i and _norm(o) in _norm(t) and (_norm(o) != _norm(t) or j < i) for j, o in enumerate(out))]


def relevance_terms(case, study, title=""):
    """Terms for title relevance: the study's own terms first (as before), then the official short title."""
    terms = [t for t in study.terms if t and not re.search(r"\d{4}/\d{4}|\b(?:COM|SWD|SEC|JOIN)\s*\(|^\d{5}[A-Z]{1,2}\d{4}|^(?:COM|SWD|SEC|JOIN) \d", t, re.I)]
    name = short_name(title)
    if name and not any(_norm(name) == _norm(t) for t in terms):
        terms.append(name)
    return terms


# --- Persistent queue ------------------------------------------------------------------------------


@dataclass
class Task:
    case: str
    key: str
    kind: str  # "term" (WFP_030) or "session" (WFP_031)
    params: dict
    reason: str  # "historical", "current", "discovery", "revisit"
    state: str = "planned"
    next_page: int = 1
    pages: int | None = None
    total: int | None = None
    items: list = field(default_factory=list)
    digest: str | None = None
    attempts: int = 0
    last_error: str | None = None
    created: str = ""
    updated: str = ""
    results_complete: str | None = None
    completed: str | None = None
    due: str | None = None
    rows_read: int = 0  # result rows read in the current pass, including rows that are not documents

    @property
    def form(self):
        return "WFP_031" if self.kind == "session" else "WFP_030"

    @property
    def layout(self):
        return "sessions" if self.kind == "session" else "search"


@dataclass
class Pending:
    case: str
    item: str
    task: str | None
    origin: str
    depth: int = 0
    state: str = "pending"  # pending, held, processed, failed
    row_digest: str | None = None
    number: str | None = None
    title: str | None = None
    received: str | None = None
    session: str | None = None
    grp: str | None = None
    attempts: int = 0
    last_error: str | None = None
    discovered: str = ""
    processed: str | None = None
    result: str | None = None
    info: dict = field(default_factory=dict)


TASK_COLUMNS = ("case_id", "task", "kind", "params", "reason", "state", "next_page", "pages", "total", "items",
                "digest", "attempts", "last_error", "created", "updated", "results_complete", "completed", "due",
                "rows_read")
PENDING_COLUMNS = ("case_id", "item", "task", "origin", "depth", "state", "row_digest", "number", "title", "received",
                   "session", "grp", "attempts", "last_error", "discovered", "processed", "result", "info")


@dataclass
class Queue:
    tasks: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    cache: dict = field(default_factory=dict)
    aliases: dict = field(default_factory=dict)
    dirty_cache: set = field(default_factory=set)


def schema(db):
    db.execute(STATE)
    db.execute(ITEMS)
    for statement in QUEUE:
        db.execute(statement)
    # Checkpoints written before the row count existed get the column (additive).
    if "rows_read" not in {r[1] for r in db.execute("PRAGMA table_info(parlament_at_tasks)")}:
        db.execute("ALTER TABLE parlament_at_tasks ADD COLUMN rows_read INTEGER NOT NULL DEFAULT 0")


def load_queue(db):
    schema(db)
    queue = Queue()
    db_rows = db.execute(f"SELECT {','.join(TASK_COLUMNS)} FROM parlament_at_tasks").fetchall()
    for r in db_rows:
        values = dict(zip(TASK_COLUMNS, r))
        queue.tasks[values["case_id"], values["task"]] = Task(
            values["case_id"], values["task"], values["kind"], json.loads(values["params"]), values["reason"],
            values["state"], values["next_page"], values["pages"], values["total"], json.loads(values["items"]),
            values["digest"], values["attempts"], values["last_error"], values["created"], values["updated"],
            values["results_complete"], values["completed"], values["due"], values["rows_read"] or 0)
    for r in db.execute(f"SELECT {','.join(PENDING_COLUMNS)} FROM parlament_at_pending").fetchall():
        values = dict(zip(PENDING_COLUMNS, r))
        values["info"] = json.loads(values["info"] or "{}")
        values["case"] = values.pop("case_id")
        queue.pending[values["case"], values["item"]] = Pending(**values)
    for url, fetched, data in db.execute("SELECT item,fetched,data FROM parlament_at_item_cache"):
        try:
            queue.cache[url] = (fetched, load_item(data))
        except (TypeError, KeyError, ValueError):
            continue  # an older cache format is simply refetched
    queue.aliases = dict(db.execute("SELECT item,target FROM parlament_at_alias").fetchall())
    return queue


def save_queue(db, queue):
    """Write the queue. Called inside the transaction that also stores the run's facts."""
    schema(db)
    db.executemany(
        f"INSERT OR REPLACE INTO parlament_at_tasks({','.join(TASK_COLUMNS)}) VALUES ({','.join('?' * len(TASK_COLUMNS))})",
        [(t.case, t.key, t.kind, json.dumps(t.params, sort_keys=True), t.reason, t.state, t.next_page, t.pages,
          t.total, json.dumps(t.items), t.digest, t.attempts, t.last_error, t.created, t.updated,
          t.results_complete, t.completed, t.due, t.rows_read) for t in queue.tasks.values()],
    )
    db.executemany(
        f"INSERT OR REPLACE INTO parlament_at_pending({','.join(PENDING_COLUMNS)}) VALUES ({','.join('?' * len(PENDING_COLUMNS))})",
        [(p.case, p.item, p.task, p.origin, p.depth, p.state, p.row_digest, p.number, p.title, p.received,
          p.session, p.grp, p.attempts, p.last_error, p.discovered, p.processed, p.result,
          json.dumps(p.info, ensure_ascii=False, sort_keys=True)) for p in queue.pending.values()],
    )
    db.executemany(
        "INSERT OR REPLACE INTO parlament_at_item_cache VALUES (?,?,?)",
        [(url, queue.cache[url][0], dump_item(queue.cache[url][1])) for url in sorted(queue.dirty_cache)
         if url in queue.cache],
    )
    db.executemany("INSERT OR REPLACE INTO parlament_at_alias VALUES (?,?)", sorted(queue.aliases.items()))


def load_state(db):
    """Phase 6D state (kept readable; the queue replaces it). Returns (queries, items)."""
    schema(db)
    return {
        (r[0], r[1]): {"total": r[2], "digest": r[3], "complete": r[4], "last_full": r[5], "last_checked": r[6]}
        for r in db.execute("SELECT * FROM parlament_at_queries")
    }, {r[0]: r[1] for r in db.execute("SELECT item,row_digest FROM parlament_at_items")}


def save_state(db, queries=None, items=None, queue=None):
    """Store the run's state. With `queue`, writes the phase 6E queue inside the caller's transaction."""
    if queue is not None:
        save_queue(db, queue)
        return
    with db:
        schema(db)
        db.executemany(
            """INSERT INTO parlament_at_queries VALUES (?,?,?,?,?,?,?) ON CONFLICT(case_id,query) DO UPDATE SET
               total=excluded.total,digest=excluded.digest,complete=excluded.complete,
               last_full=coalesce(excluded.last_full,parlament_at_queries.last_full),last_checked=excluded.last_checked""",
            [(c, k, u["total"], u["digest"], int(u["complete"]), u.get("last_full"), u["last_checked"])
             for (c, k), u in (queries or {}).items()],
        )
        db.executemany(
            """INSERT INTO parlament_at_items VALUES (?,?,?) ON CONFLICT(item) DO UPDATE SET
               row_digest=excluded.row_digest,fetched=excluded.fetched""",
            [(k, d, f) for k, (d, f) in (items or {}).items()],
        )


# --- Planning -------------------------------------------------------------------------------------


def _months(first, last):
    y, m = first
    while (y, m) <= last:
        yield f"{y:04d}{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def plan(queue, case, study, now, title, settings, run_stamp=None, start=True):
    """Create or reschedule the case's search tasks. Returns the tasks touched.

    Every year of the procedure is searched once per term (historical). The current year, and in
    January the previous year, is searched on every run (current). A completed task becomes due again
    after `revisit_days` (revisit). A session month of the case's working parties is searched when a
    confirmed or probable case document lists a session in it (discovery); the current and previous
    month are searched on every run. With `start=False` (re-planning within a run) only missing tasks
    are created.
    """
    stamp = run_stamp or now.isoformat()
    touched = []

    def ensure(key, kind, params, reason, recent):
        task = queue.tasks.get((case, key))
        if task is None:
            task = Task(case, key, kind, params, reason, created=stamp, updated=stamp)
            queue.tasks[case, key] = task
        elif not start:
            pass
        elif recent:
            # Read again once per run. A pass whose rows are still open is finished first (for at most
            # a week), so that a small budget processes rows instead of repeating the same search.
            week = (now - timedelta(days=7)).isoformat()
            unfinished = task.state == "items_pending" and (task.results_complete or "") > week
            if task.state != "partial" and not unfinished:
                restart(task, "current", stamp)
            task.reason = "current"
        elif task.reason == "current":
            # A former current year or month: one more complete pass, then it is historical.
            restart(task, "historical", stamp)
        elif task.state == "complete" and task.due and task.due <= stamp:
            restart(task, "revisit", stamp)
        elif task.state == "results_incomplete" and task.attempts >= 3 and task.due and task.due <= stamp:
            restart(task, "revisit", stamp)
        touched.append(task)

    first = int(case[:4])
    for term in terms_for(case, study, title):
        for year in range(first, now.year + 1):
            recent = year == now.year or (now.month == 1 and year == now.year - 1)
            ensure(f"term:{year}:{term}", "term", {**BASE_QUERY, "JAMO": [str(year)], "SUCH": [term]},
                   "current" if recent else "historical", recent)
    current = (now.year, now.month)
    previous = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
    for code, month in sorted(session_months(queue, case)):
        recent = month in (f"{current[0]:04d}{current[1]:02d}", f"{previous[0]:04d}{previous[1]:02d}")
        ensure(f"session:{code}:{month}", "session", {**SESSION_QUERY, "JAMO": [month], "EUST": [code]},
               "current" if recent else "discovery", recent)
    return touched


def restart(task, reason, stamp):
    task.reason = reason
    task.state = "planned"
    task.next_page = 1
    task.items = []
    task.rows_read = 0
    task.attempts = 0
    task.last_error = None
    task.updated = stamp
    # results_complete keeps the time of the last complete pass: it orders the rotation of searches.
    task.completed = None


def own_result(p):
    """The relation of the page's own version. A page can name a confirmed later version in its version
    list while its own version, and the sessions and links that describe it, are not the case's."""
    return p.info.get("own", p.result) if p.info else p.result


def session_months(queue, case):
    """(body code, YYYYMM) of sessions listed by the case's confirmed or probable documents."""
    found = set()
    for (c, _), p in queue.pending.items():
        if c != case or p.state != "processed" or own_result(p) not in ("confirmed", "probable"):
            continue
        code = p.info.get("group")
        if not code or BROAD_BODY.match(code):
            continue
        for date in p.info.get("sessions") or []:
            found.add((code, date[:4] + date[5:7]))
    return found


def known_sessions(queue, case):
    found = set()
    for (c, _), p in queue.pending.items():
        if c == case and p.state == "processed" and own_result(p) in ("confirmed", "probable"):
            for date in p.info.get("sessions") or []:
                found.add((p.info.get("group"), date))
    return found




# --- Collection -----------------------------------------------------------------------------------


@dataclass
class Outcome:
    mode: str
    status: str
    requests: int = 0
    queries: dict = field(default_factory=dict)
    found: dict = field(default_factory=dict)
    reason: str | None = None
    queue: Queue | None = None
    progress: dict = field(default_factory=dict)
    item_reads: int = 0
    cache_hits: int = 0
    turns: dict = field(default_factory=dict)

    def summary(self):
        return {"mode": self.mode, "status": self.status, "requests": self.requests, "queries": self.queries,
                "items": self.item_reads, "cache_hits": self.cache_hits, "requests_by_case": self.turns,
                "reason": self.reason, "history": self.progress}


class CaseRun:
    """What one case needs during a run: its terms, confirmed versions and the relations found."""

    def __init__(self, case, study, title, known, now, queue, start=None):
        self.case = case
        # The date of the case's Commission proposal: no page dated earlier is linked to the case
        # through links alone (references, sessions, agendas).
        self.start = start
        self.study = study
        self.title = title
        self.phrase = title_phrase(title)
        self.terms = relevance_terms(case, study, title)
        self.known = set(known)
        self.now = now
        self.found = {}
        self.meetings = set()
        self.failed_now = set()
        confirmed = [p for (c, _), p in queue.pending.items()
                     if c == case and p.state == "processed" and own_result(p) == "confirmed"]
        self.known.update(p.info["ref"] for p in confirmed if p.info.get("ref"))
        self.known_bases = {base_of(k) for k in self.known}
        # The case's defining proposal: the Commission document and the Council transmission that
        # confirmed case items name as their "Commission proposal".
        self.anchors = {base_of(k) for k in self.known if k.split()[0] in ("COM", "JOIN")}
        self.anchors.update(b for p in confirmed for b in p.info.get("proposal") or [])


def _stamp(batch):
    return batch.observed


def enqueue(queue, case, url, *, task=None, origin, depth=0, stamp, row=None, held=False, info=None):
    """Add a row or link for the case. A known entry is never dropped, only reopened when it changed."""
    key = (case, url)
    entry = queue.pending.get(key)
    digest = row.digest() if row else None
    if entry is None:
        entry = Pending(case, url, task, origin, depth, "held" if held else "pending", digest,
                        row.number_text if row else (info or {}).get("number"),
                        row.title if row else (info or {}).get("title"), row.received if row else None,
                        row.session if row else None, row.group if row else None, discovered=stamp)
        queue.pending[key] = entry
        return entry
    if entry.state == "held" and not held:
        entry.state = "pending"
    if row:
        if entry.state == "processed" and digest and entry.row_digest and digest != entry.row_digest:
            # A changed search row: new marking, version, title or session. Read the item again.
            entry.state, entry.origin = "pending", "changed"
        entry.row_digest = digest or entry.row_digest
        entry.session = entry.session or row.session
        entry.grp = entry.grp or row.group
        entry.received = entry.received or row.received
    if task and (not entry.task or entry.state == "pending"):
        entry.task = task
    entry.depth = min(entry.depth, depth)
    return entry


def run_page(batch, transport, queue, run, task):
    """Read the task's next result page and enqueue its rows at once. One request at most."""
    stamp = _stamp(batch)
    if task.next_page > MAX_PAGES:
        raise ValueError("EU database pagination limit reached")
    payload = transport.search(task.form, task.params, task.next_page)
    total, pages, part = rows(payload, task.layout)
    pages = pages or 0
    if task.next_page == 1:
        task.rows_read = 0
    sessions = known_sessions(queue, run.case) if task.kind == "session" else set()
    code = (task.params.get("EUST") or [None])[0]
    for row in part:
        if code:
            row.group = code
        if row.url not in task.items:
            task.items.append(row.url)
        held = False
        if task.kind == "session":
            # A session row is a candidate only for a session the case is known to have been treated
            # at, or with literal title evidence. Other rows are kept (held) and reopened if one of the
            # case's documents later names that session.
            literal = relevance(row.title, [], row.ref.key if row.ref else "", run.case, run.known, run.terms,
                                row.ref.year if row.ref else None, run.phrase)
            held = ((code, row.session) not in sessions and not literal
                    and not (row.ref and row.ref.base in run.known_bases))
        enqueue(queue, run.case, row.url, task=task.key, origin=task.kind, stamp=stamp, row=row, held=held)
    task.rows_read += len(payload.get("rows") or [])
    task.total, task.pages = total, max(pages, 1)
    task.updated = stamp
    if task.next_page < pages:
        task.next_page += 1
        task.state = "partial"
        return
    # All pages read. The source's count is checked against the rows read, not against the items kept:
    # a session search (WFP_031) also lists the Austrian reports on sessions (type EUSV, not Council
    # documents), which are skipped, and can list one document for two sessions in the month.
    unique = len(set(task.items))
    complete = total is not None and (unique == total or task.rows_read == total)
    batch.check(SOURCE, FORM.format(form=task.form, page=1, size=PAGE_SIZE), "parsed" if complete else "partial",
                case=run.case, task=task.key, reason=task.reason, total=total, pages=max(pages, 1), rows=task.rows_read,
                items=unique)
    task.digest = hashlib.sha256(json.dumps(sorted(task.items)).encode()).hexdigest()
    if complete:
        task.results_complete = stamp
        task.state = "items_pending"
        task.attempts = 0
        task.last_error = None
    else:
        task.attempts += 1
        task.last_error = f"Kilden angav {total} poster, men siderne gav {task.rows_read} rækker ({unique} unikke)"
        task.state = "results_incomplete"
        task.next_page = 1
        task.due = (run.now + timedelta(days=1)).isoformat()


def finish_tasks(queue, case, stamp, settings, now):
    """Searches whose rows are all processed become items_done (current) or complete. Never with open rows."""
    for (c, _), task in queue.tasks.items():
        if c != case or task.state != "items_pending":
            continue
        if any((case, u) in queue.pending and queue.pending[case, u].state in ("pending", "failed")
               for u in task.items):
            continue
        task.updated = stamp
        if task.reason == "current":
            task.state = "items_done"
        else:
            task.state = "complete"
            task.completed = stamp
            task.due = (now + timedelta(days=settings.revisit_days)).isoformat()


def evaluate(batch, queue, run, entry, page, settings, stamp):
    """Decide and record the item's relation for the case; enqueue linked items (bounded)."""
    entry.state, entry.processed, entry.attempts, entry.last_error = "processed", stamp, 0, None
    if page.deleted or not page.ref:
        entry.result = "deleted" if page.deleted else "no_number"
        batch.check(SOURCE, page.url, "skipped", case=run.case, reason=entry.result)
        return
    case = run.case
    parent = entry.info.get("parent")
    entry.info = {
        "ref": page.ref.key, "group": page.working_party_code, "sessions": page.meeting_dates,
        "agenda": sorted({e["base"] for e in page.agenda_refs if e["base"]}),
        "related": sorted({e["base"] for e in page.related if e["base"]}),
        "proposal": sorted({e["base"] for e in page.related if e["base"] and e["relation"] == "proposal"}),
        "procedures": page.procedures, "agenda_item": page.is_agenda,
    }
    if parent:
        entry.info["parent"] = parent
    best = None
    own = None  # the relation of the page's own copy, the only version its sessions describe
    for copy in copies_of(page, None):
        procedures = page.procedures if copy.ref.base == page.ref.base else []
        result = relevance(copy.title, procedures, copy.ref.key, case, run.known, run.terms, copy.ref.year, run.phrase)
        if not result:
            result = linked_relevance(page, case, run.known_bases, run.anchors, parent, start=run.start)
        if not result:
            continue
        record(batch, copy, case, *result, page)
        level = result[0]
        if LEVELS[level] > LEVELS.get(run.found.get(copy.ref.key), 0):
            run.found[copy.ref.key] = level
        if level == "confirmed":
            run.known.add(copy.ref.key)
            run.known_bases.add(copy.ref.base)
        if copy.url == page.url and (best is None or LEVELS[level] > LEVELS[best[0]]):
            best = own = result
    if best is None:
        levels = [run.found.get(c.ref.key) for c in copies_of(page, None)]
        best = max(((lvl, "") for lvl in levels if lvl), key=lambda r: LEVELS[r[0]], default=None)
    entry.result = best[0] if best else "irrelevant"
    entry.info["own"] = own[0] if own else None
    if own and own[0] == "confirmed":
        run.anchors.update(entry.info["proposal"])
    if own and own[0] in ("confirmed", "probable"):
        # Only a recorded own version can be linked to the page's sessions.
        run.meetings.update(record_sessions(batch, page, case, own[0], own[1]))
    if own and own[0] in ("confirmed", "probable"):
        # Links and sessions describe the page's own version: they are followed only when that version
        # is the case's, not because another version in its list is.
        follow(queue, case, page, entry, own[0], settings, stamp)


def follow(queue, case, page, entry, level, settings, stamp):
    """Linked items of a case document, depth-limited, deduplicated and cycle-safe (one entry per case
    and item). Whether a linked item belongs to the case is decided when it is processed."""
    depth = entry.depth + 1
    if depth > settings.max_depth:
        return
    # A small (working-party) agenda is followed; a Coreper or Council agenda lists many files.
    agenda = page.agenda_refs if len(page.agenda_refs) <= 5 else []
    links = [(e["item"], e["relation"], e) for e in agenda + page.related if e.get("item")]
    broad = BROAD_BODY.match(page.working_party_code or "")
    if level == "confirmed" and not broad:
        links += [(e["item"], "samesession", e) for e in page.same_session if e.get("item")]
    session_agenda = page.ref.key if page.is_agenda else next(
        (s["key"] for s in page.same_session if s.get("type") == "EUTO" and s.get("key")), None)
    added = 0
    for url, relation, e in links:
        if added >= LINK_LIMIT:
            break
        if (case, url) in queue.pending or url == page.url:
            continue
        added += 1
        p = enqueue(queue, case, url, origin=relation, depth=depth, stamp=stamp,
                    info={"number": e.get("number"), "title": None})
        p.info["parent"] = {"relation": relation, "key": page.ref.key,
                            "agenda": session_agenda if relation == "samesession" else None}


def reevaluate(batch, transport, queue, run, settings):
    """Items judged irrelevant before a linked case document became known are judged again. A fresh
    cached copy needs no request; otherwise the item returns to the queue."""
    stamp = _stamp(batch)
    for (case, url), entry in list(queue.pending.items()):
        if case != run.case or entry.state != "processed" or entry.result != "irrelevant":
            continue
        bases = set(entry.info.get("agenda") or []) | set(entry.info.get("related") or [])
        if not bases & run.known_bases:
            continue
        page = transport.cached(url)
        if page is None:
            entry.state, entry.origin = "pending", "reevaluate"
            continue
        evaluate(batch, queue, run, entry, page, settings, stamp)


def revisit_items(queue, case, now, settings):
    """Case documents processed longer ago than the item revisit interval return to the queue, and
    items that failed three times are retried after the search revisit interval.

    A case document whose cached item was read before file links were parsed, and that shows a
    public file, also returns to the queue (origin "links"): otherwise it would keep the link to the
    item page until the revisit interval, because a processed row is not read again before that. The
    same applies once to an item cached before multilingual copies were recognised (see _without_links)."""
    old = (now - timedelta(days=settings.item_revisit_days)).isoformat()
    retry = (now - timedelta(days=settings.revisit_days)).isoformat()
    for (c, url), entry in queue.pending.items():
        if c != case:
            continue
        if entry.state == "processed" and entry.result in ("confirmed", "probable", "possible") \
                and entry.processed and entry.processed < old:
            entry.state, entry.origin = "pending", "revisit"
        elif entry.state == "processed" and entry.result in ("confirmed", "probable", "possible"):
            cached = queue.cache.get(queue.aliases.get(url, url))
            if cached and _without_links(cached[1]):
                entry.state, entry.origin = "pending", "links"
        elif entry.state == "failed" and entry.attempts >= 3 and (entry.processed or "") < retry:
            entry.attempts = 0


def promote_held(queue, case):
    sessions = known_sessions(queue, case)
    for (c, _), entry in queue.pending.items():
        if c == case and entry.state == "held" and (entry.grp, entry.session) in sessions:
            entry.state = "pending"


ORIGIN_RANK = {"term": 0, "changed": 0, "agenda": 1, "session": 1, "proposal": 2, "reference": 2,
               "referenced": 2, "council": 2, "reevaluate": 2, "links": 2, "samesession": 3, "revisit": 6}
TASK_RANK = {"current": 0, "historical": 1, "discovery": 2, "revisit": 5}


def _desc(value):
    return "".join(chr(0x10FFFF - ord(ch)) for ch in (value or ""))


def next_unit(queue, run, tier, current_keys, items_open):
    """The case's next unit of work in the tier: ("task", Task) or ("item", Pending), or None.

    Current tier: current-year and current-month searches, then their new rows. History tier:
    historical and discovery searches, then items (newest first), then revisits.
    """
    case = run.case
    tasks = [t for (c, _), t in queue.tasks.items() if c == case
             and t.state in ("planned", "partial", "results_incomplete")
             and not (t.state == "results_incomplete" and t.attempts >= 3)
             and not (t.attempts >= 3 and t.due and t.due > run.now.isoformat())
             and (run.case, t.key) not in run.failed_now
             and (t.reason == "current") == (tier == "current")]
    items = []
    if items_open:
        # The current tier takes the rows of current searches; the history tier takes every open row,
        # so that rows of current searches also progress when current monitoring has used its share.
        items = [p for (c, _), p in queue.pending.items() if c == case and p.state in ("pending", "failed")
                 and p.attempts < 3 and (case, p.item) not in run.failed_now
                 and (tier == "history" or (p.task in current_keys and p.origin in ("term", "session", "changed")))]
    # Searches rotate: never completed first, then the one completed longest ago.
    candidates = [((TASK_RANK.get(t.reason, 4), 0, t.results_complete or "", t.key), ("task", t)) for t in tasks]
    candidates += [((ORIGIN_RANK.get(p.origin, 4) if p.origin == "revisit" else 3, ORIGIN_RANK.get(p.origin, 4),
                     _desc(p.received or p.session), p.item), ("item", p)) for p in items]
    if not candidates:
        return None
    return min(candidates, key=lambda c: c[0])[1]


def turn(batch, transport, queue, run, settings, outcome, tier, current_keys):
    """Work for one case until one request has been made. Free work (cached items) continues.
    Returns True if anything was done."""
    did = False
    while True:
        unit = next_unit(queue, run, tier, current_keys, transport.items < settings.max_items)
        if unit is None:
            return did
        kind, obj = unit
        before = transport.requests
        if kind == "task":
            outcome.queries[obj.reason] = outcome.queries.get(obj.reason, 0) + 1
            try:
                run_page(batch, transport, queue, run, obj)
            except Stop:
                raise
            except (SourceError, ValueError, KeyError, TypeError) as error:
                obj.attempts += 1
                obj.last_error = str(error)[:300]
                obj.state = "partial" if obj.next_page > 1 else obj.state
                obj.updated = _stamp(batch)
                obj.due = (run.now + timedelta(days=1)).isoformat()
                batch.check(SOURCE, FORM.format(form=obj.form, page=obj.next_page, size=PAGE_SIZE), "failed",
                            case=run.case, task=obj.key, error=str(error))
                outcome.status = "partial"
                run.failed_now.add((run.case, obj.key))  # retried in the next run, not now
        else:
            try:
                page = transport.item(obj.item, max_age=0 if obj.origin in ("changed", "revisit") else None)
            except Stop:
                raise
            except (SourceError, ValueError, KeyError, TypeError, AttributeError) as error:
                obj.attempts += 1
                obj.processed = _stamp(batch)
                obj.last_error = str(error)[:300]
                obj.state = "failed"
                batch.check(SOURCE, obj.item, "failed", case=run.case, error=str(error))
                outcome.status = "partial"
                run.failed_now.add((run.case, obj.item))
                page = False
            if page is None:
                return did  # item budget used: the row stays pending for the next run
            if page:
                target = transport.aliases.get(obj.item, obj.item)
                if target in transport.refreshed:
                    queue.dirty_cache.add(target)
                    for c in page.copies:
                        transport.aliases.setdefault(c.url, target)
                try:
                    evaluate(batch, queue, run, obj, page, settings, _stamp(batch))
                except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
                    # Unexpected item data must not stop the run: the row stays open and is retried.
                    obj.state, obj.attempts = "failed", obj.attempts + 1
                    obj.processed, obj.last_error = _stamp(batch), f"evaluate: {error}"[:300]
                    run.failed_now.add((run.case, obj.item))
                    batch.check(SOURCE, obj.item, "failed", case=run.case, error=f"evaluate: {error}")
                    outcome.status = "partial"
                if transport.requests > before:
                    outcome.item_reads += 1
                else:
                    outcome.cache_hits += 1
            finish_tasks(queue, run.case, _stamp(batch), settings, run.now)
        did = True
        if transport.requests > before:
            outcome.turns[run.case] = outcome.turns.get(run.case, 0) + transport.requests - before
            return True


def progress(queue, case):
    tasks = [t for (c, _), t in queue.tasks.items() if c == case]
    pend = [p for (c, _), p in queue.pending.items() if c == case]
    states = {s: sum(t.state == s for t in tasks) for s in SEARCH_STATES}
    open_rows = sum(p.state in ("pending", "failed") for p in pend)
    return {
        "tasks": len(tasks), "task_states": states,
        "pending_items": open_rows, "failed_items": sum(p.state == "failed" for p in pend),
        "held_items": sum(p.state == "held" for p in pend),
        "processed_items": sum(p.state == "processed" for p in pend),
        "results": {r: sum(p.result == r for p in pend) for r in ("confirmed", "probable", "possible", "irrelevant")},
        # Every historical search is complete, every current search has had one complete pass, and no
        # row of any search is open.
        "historical_complete": bool(tasks) and open_rows == 0
        and all(t.state == "complete" or (t.reason == "current" and t.results_complete) for t in tasks),
    }


def collect(batch, store, studies, known, settings, *, titles=None, priority_cases=(), client=None, now=None,
            starts=None):
    """Run the EU database for every case within one shared, serial and fair budget.

    The queue is returned in `outcome.queue`; the caller saves it with save_queue inside the
    transaction that stores the batch (measurement.collect does). `priority_cases` is accepted for
    compatibility: a new case simply has all its tasks planned.
    """
    reason = settings.blocker()
    if reason:
        batch.check(SOURCE, SEARCH.format(page=1, size=PAGE_SIZE), "disabled", mode=settings.mode, error=reason)
        return Outcome(settings.mode, "disabled", reason=reason)
    now = now or datetime.fromisoformat(batch.observed)
    stamp = _stamp(batch)
    queue = load_queue(store.db)
    transport = Transport(batch, settings, client, queue.cache, queue.aliases, now)
    outcome = Outcome(settings.mode, "parsed", queue=queue)
    runs = {}
    for case, study in studies.items():
        run = CaseRun(case, study, (titles or {}).get(case, ""), known.get(case, set()), now, queue,
                      (starts or {}).get(case))
        runs[case] = run
        promote_held(queue, case)
        revisit_items(queue, case, now, settings)
        plan(queue, case, study, now, run.title, settings, stamp)
        reevaluate(batch, transport, queue, run, settings)
        finish_tasks(queue, case, stamp, settings, now)
    # Current monitoring may use at most half of the budget, so that history always progresses.
    current_cap = max(1, settings.max_requests // 2)
    try:
        for tier in ("current", "history"):
            while True:
                worked = False
                if tier == "current" and transport.requests >= current_cap:
                    break
                for case, run in runs.items():
                    if tier == "current" and transport.requests >= current_cap:
                        break
                    # Sessions named by newly confirmed documents open discovery work in this run.
                    promote_held(queue, case)
                    plan(queue, case, run.study, now, run.title, settings, stamp, start=False)
                    keys = {t.key for (c, _), t in queue.tasks.items() if c == case and t.reason == "current"}
                    worked |= turn(batch, transport, queue, run, settings, outcome, tier, keys)
                if not worked:
                    break
    except Stop as stop:
        if stop.status == "blocked" or outcome.status != "partial":
            outcome.status = stop.status
        outcome.reason = str(stop)
    for case, run in runs.items():
        reevaluate(batch, transport, queue, run, settings)
        finish_tasks(queue, case, stamp, settings, now)
        outcome.found[case] = run.found
        outcome.progress[case] = progress(queue, case)
    open_work = {c: p["pending_items"] for c, p in outcome.progress.items() if p["pending_items"]}
    if outcome.status == "parsed" and open_work and transport.items >= settings.max_items:
        outcome.status = "budget"
    if open_work:
        batch.check(SOURCE, ROOT, "queued", pending=sum(open_work.values()), cases=open_work)
    outcome.requests = transport.requests
    return outcome
