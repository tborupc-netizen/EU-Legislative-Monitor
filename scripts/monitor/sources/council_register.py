"""The Council's public document register as the primary source of Council documents.

The adapter is separate from normalisation (register.read_page/record), storage (Store) and
presentation. It is disabled by default. Three modes:

  off       nothing is requested; each run records that the register integration is disabled
  captures  only dated, manually saved lookups listed in a manifest are read (no network)
  live      serial HTTPS requests, only when the owner has recorded an approval, robots.txt can be
            read and permits this agent, and no block, challenge or rate limit has been met

Live requests use the shared transparent User-Agent, a minimum interval of five seconds, a per-run
request budget and stop for the rest of the run at the first block. No CAPTCHA, browser check or
authentication is ever circumvented.

Planning is incremental. A case's first (historical) collection paginates every search completely.
Later runs probe the first page of the case search and only paginate further when the result count
or the first page changed, or when the periodic full refresh is due. Broad title searches run only
with the historical collection and the periodic refresh. Signals from the RSS windows trigger a
targeted number lookup for a known document. Query state lives in the collector checkpoint.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from ..http import Client, SourceError
from ..model import compact, reference
from ..report import case_versions
from . import register
from .council_html import ROBOTS, CouncilHTML, lookup_key

MODES = ("off", "captures", "live")
AGENT = "EU-Legislative-Monitor"
MIN_INTERVAL = 5.0
# Form fields observed in the dated lookups of 29 November 2026. A COM reference is searched as
# words in the subject. No form field for subject codes has been verified, so subject codes are
# matched in the parsed rows only.
FIELDS = {
    "procedure": "InterinstitutionalFiles",
    "com": "WordsInSubject",
    "number": "DocumentNumber",
    "words": "WordsInSubject",
}
CHALLENGE = (b"Browser check", b"cf-challenge", b"challenge-platform", b"captcha", b"CAPTCHA")
BLOCKING_HTTP = {401, 403, 407, 429}
STATE = """CREATE TABLE IF NOT EXISTS register_queries (
    case_id TEXT NOT NULL, query TEXT NOT NULL, total INTEGER, first_page TEXT, complete INTEGER,
    last_full TEXT, last_checked TEXT, PRIMARY KEY(case_id, query))"""


class Stop(SourceError):
    """The register must not be contacted again in this run."""


def _bounded(env, name, default, low, high, cast=float):
    raw = env.get(name)
    if raw in (None, ""):
        return default
    value = cast(raw)
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class RegisterSettings:
    mode: str = "off"
    captures: str | None = None
    approval: str | None = None
    interval: float = 6.0
    max_requests: int = 40
    max_pages: int = 25
    refresh_days: int = 7
    number_lookups: int = 10

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        mode = (env.get("MONITOR_REGISTER_MODE") or "off").strip().lower()
        if mode not in MODES:
            raise ValueError("MONITOR_REGISTER_MODE must be off, captures or live")
        return cls(
            mode=mode,
            captures=env.get("MONITOR_REGISTER_CAPTURES") or None,
            approval=compact(env.get("MONITOR_REGISTER_APPROVAL") or "")[:200] or None,
            interval=_bounded(env, "MONITOR_REGISTER_INTERVAL", 6.0, MIN_INTERVAL, 120.0),
            max_requests=_bounded(env, "MONITOR_REGISTER_MAX_REQUESTS", 40, 1, 200, int),
            max_pages=_bounded(env, "MONITOR_REGISTER_MAX_PAGES", 25, 1, 50, int),
            refresh_days=_bounded(env, "MONITOR_REGISTER_REFRESH_DAYS", 7, 1, 90, int),
            number_lookups=_bounded(env, "MONITOR_REGISTER_NUMBER_LOOKUPS", 10, 0, 50, int),
        )

    def blocker(self):
        if self.mode == "off":
            return "Registerintegrationen er deaktiveret (standard)."
        if self.mode == "captures" and not self.captures:
            return "Tilstanden captures kræver MONITOR_REGISTER_CAPTURES med et manifest over daterede opslag."
        if self.mode == "live" and not self.approval:
            return (
                "Live-indsamling kræver ejerens registrerede godkendelse i MONITOR_REGISTER_APPROVAL "
                "efter afklaring af Rådets adgangsvilkår."
            )
        if self.mode == "live" and self.interval < MIN_INTERVAL:
            return "Intervallet mellem forespørgsler er for kort."
        return None

    def public(self):
        return {
            "mode": self.mode,
            "approval_recorded": bool(self.approval),
            "interval_s": self.interval,
            "max_requests": self.max_requests,
            "max_pages": self.max_pages,
            "refresh_days": self.refresh_days,
        }


@dataclass(frozen=True)
class Query:
    kind: str
    value: str
    reason: str
    full: bool = True

    @property
    def key(self):
        return f"{self.kind}:{self.value}"

    @property
    def field(self):
        return FIELDS[self.kind]

    def url(self):
        return (
            register.SEARCH
            + "?"
            + urlencode({self.field: self.value, "DocumentLanguage": "EN", "OnlyPublicDocuments": "false"})
        )


def com_display(value):
    """COM 258/2023 FINAL -> COM(2023) 258, the form used in Council subjects."""
    ref = reference(value)
    if ref.institution != "Commission":
        raise ValueError(f"Not a Commission reference: {value}")
    return f"{ref.series}({ref.year}) {ref.number}"


def number_value(ref):
    """The register's document number form, e.g. 12969/26."""
    return f"{ref.number}/{ref.year % 100:02d}"


def _norm(text):
    return re.sub(r"\s+", "", (text or "").casefold())


class Transport:
    """Captured or live page reads with robots control, budget, cache and stop on block."""

    def __init__(self, batch, settings, client=None):
        self.batch = batch
        self.settings = settings
        self.client = client or Client(batch, interval=max(settings.interval, MIN_INTERVAL))
        self.requests = 0
        self.stopped = None
        self.rules = None
        self.cache = {}
        self.captures = (
            CouncilHTML(None, settings.captures).captures if settings.mode == "captures" else {}
        )

    def stop(self, url, reason, status="blocked"):
        if not self.stopped:
            self.stopped = reason
            self.batch.check("register", url, status, error=reason)
        raise Stop(reason)

    def permit(self, url):
        if self.rules is None:
            try:
                robots = self.client.get("council_rules", ROBOTS, "text/plain")
            except SourceError as error:
                self.stop(url, f"robots.txt kunne ikke læses ({error}); registeret kontaktes ikke")
            if any(marker in robots for marker in CHALLENGE):
                self.stop(url, "robots.txt blev besvaret med en browserkontrol; registeret kontaktes ikke")
            self.rules = RobotFileParser()
            self.rules.parse(robots.decode("utf-8", "replace").splitlines())
        if not self.rules.can_fetch(AGENT, url):
            self.stop(url, "Rådets robots.txt tillader ikke automatisk hentning af registersiden")

    def get(self, url):
        if self.stopped:
            raise Stop(self.stopped)
        key = lookup_key(url)
        if key in self.cache:
            return self.cache[key]
        if self.settings.mode == "captures":
            capture = self.captures.get(key)
            if not capture:
                raise SourceError("Intet dateret opslag gemt for denne registersøgning")
            path, when = capture
            with path.open("rb") as f:
                data = f.read(5_000_001)
            if len(data) > 5_000_000:
                raise SourceError("Saved page exceeds byte limit")
            self.batch.captured[url] = when.astimezone(UTC).isoformat(timespec="microseconds")
            self.batch.check("register", url, "saved_html", observed=when.isoformat(), bytes=len(data))
        elif self.settings.mode == "live" and not self.settings.blocker():
            self.permit(url)
            if self.requests >= self.settings.max_requests:
                self.stop(url, "Kørslens forespørgselsbudget for registeret er brugt", "budget")
            self.requests += 1
            try:
                data = self.client.get("register", url, "text/html")
            except SourceError as error:
                last = self.batch.checks[-1] if self.batch.checks else {}
                if last.get("http") in BLOCKING_HTTP or "Retry-After" in str(error):
                    self.stop(url, f"Registeret afviste forespørgslen (HTTP {last.get('http')}); stop for denne kørsel")
                raise
            if any(marker in data for marker in CHALLENGE):
                self.stop(url, "Registeret svarede med en browserkontrol; stop for denne kørsel")
        else:
            raise Stop(self.settings.blocker() or "Registeret er ikke aktiveret")
        self.cache[key] = data
        return data


def load_state(db):
    db.execute(STATE)
    return {
        (r[0], r[1]): {"total": r[2], "first_page": r[3], "complete": r[4], "last_full": r[5], "last_checked": r[6]}
        for r in db.execute("SELECT * FROM register_queries")
    }


def save_state(db, updates):
    with db:
        db.execute(STATE)
        db.executemany(
            """INSERT INTO register_queries VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(case_id,query) DO UPDATE SET total=excluded.total,first_page=excluded.first_page,
               complete=excluded.complete,last_full=coalesce(excluded.last_full,register_queries.last_full),
               last_checked=excluded.last_checked""",
            [
                (case, key, u["total"], u["first_page"], int(u["complete"]), u.get("last_full"), u["last_checked"])
                for (case, key), u in updates.items()
            ],
        )


def _due(entry, now, days):
    return not entry or not entry.get("last_full") or (
        datetime.fromisoformat(entry["last_full"]) <= now - timedelta(days=days)
    ) or not entry.get("complete")


def plan(case, study, state, case_versions, register_keys, signals, now, settings, historical):
    """Order matters: cheap probes first, so a small budget still observes every case."""
    proc = state.get((case, "procedure:" + case))
    refresh = historical or _due(proc, now, settings.refresh_days)
    queries = [Query("procedure", case, "historical" if historical else "refresh" if refresh else "probe", refresh)]
    if study.com:
        try:
            com = com_display(study.com)
            entry = state.get((case, "com:" + com))
            if historical or _due(entry, now, settings.refresh_days):
                queries.append(Query("com", com, "historical" if historical else "refresh"))
        except ValueError:
            pass
    for base in sorted(signals):
        ref = reference(base + " INIT", document_feed=True)
        if ref.institution == "Council":
            queries.append(Query("number", number_value(ref), "signal"))
    if refresh:
        skip = {_norm(case)} | ({_norm(com_display(study.com))} if study.com else set())
        for term in study.terms:
            if term and _norm(term) not in skip:
                queries.append(Query("words", term, "historical" if historical else "refresh"))
    # Council versions known from other sources but not yet seen in the register, newest first.
    missing = sorted(
        (
            d
            for k, d in case_versions.items()
            if d.get("institution") == "Council" and k not in register_keys
        ),
        key=lambda d: (d.get("year", 0), d.get("number", 0)),
        reverse=True,
    )
    seen_numbers = {q.value for q in queries if q.kind == "number"}
    added = 0
    for d in missing:
        value = f"{d['number']}/{d['year'] % 100:02d}"
        entry = state.get((case, "number:" + value))
        if added >= settings.number_lookups:
            break
        if value in seen_numbers or not _due(entry, now, settings.refresh_days):
            continue
        seen_numbers.add(value)
        added += 1
        queries.append(Query("number", value, "known_document"))
    return queries


def relevance(entry, query, case, known, terms):
    """Why a row belongs to the case, or None. Never by date, never by body alone."""
    if query.kind == "com":
        result = register.match(entry, case, known, [])
        if result:
            return result
        if not entry.files and _norm(query.value) in _norm(entry.title) and entry.ref.year >= int(case[:4]):
            return "probable", f"COM reference in the register subject: {query.value}"
        return None
    result = register.match(entry, case, known, terms if query.kind == "words" else [])
    if (
        not result
        and query.kind == "number"
        and not entry.files
        and any(key.startswith(entry.ref.base + " ") for key in known)
    ):
        result = "probable", "Earlier/sibling version of the same sourced Council document"
    return result


def run_query(batch, transport, case, query, known, terms, previous, settings, state_entry):
    first_url = query.url()
    url = first_url
    seen_pages, seen_refs = [], set()
    total = None
    first_digest = None
    read = kept = 0
    updated = []
    next_link = None
    status = "parsed"
    for page_no in range(settings.max_pages):
        if url in seen_pages:
            raise ValueError("Cyclic register pagination")
        seen_pages.append(url)
        data = transport.get(url)
        page_total, entries, next_link, unknown = register.read_page(data)
        if page_no == 0:
            total = page_total
            first_digest = hashlib.sha256(
                json.dumps([(e.ref.key, e.access, e.title, e.date, sorted(e.links)) for e in entries]).encode()
            ).hexdigest()
            if (
                not query.full
                and state_entry
                and state_entry.get("complete")
                and state_entry.get("total") == total
                and state_entry.get("first_page") == first_digest
            ):
                status = "unchanged"
        read += len(entries) + len(unknown)
        for entry in entries:
            seen_refs.add(entry.ref.key)
            result = relevance(entry, query, case, known, terms)
            if not result:
                continue
            kept += 1
            old = previous.get(entry.ref.key)
            if old:
                new = {
                    "title": entry.title,
                    "date": entry.date,
                    "access": entry.access,
                    "fields": entry.fields,
                    "links": sorted(entry.links),
                }
                updated.extend(
                    f"{entry.ref.key}:{k}" for k, v in new.items() if k in old and old[k] != v
                )
            register.record(batch, entry, url, case, *result)
        if unknown:
            batch.check("register", url, "partial", case=case, unparsed=unknown)
        if status == "unchanged" or not next_link:
            break
        url = urljoin(register.SEARCH, next_link)
        params = parse_qs(urlsplit(url).query)
        if url.split("?")[0] != register.SEARCH or params.get(query.field) != [query.value]:
            raise ValueError("Next page changed register query")
    complete = status == "unchanged" or (not next_link and len(seen_refs) == total)
    if status != "unchanged" and not complete:
        status = "partial"
    batch.check(
        "register",
        first_url,
        status,
        case=case,
        query=query.kind,
        value=query.value,
        reason=query.reason,
        total=total,
        pages=len(seen_pages),
        rows=read,
        kept=kept,
        records=sorted(seen_refs),
        updated_metadata=sorted(set(updated)),
    )
    return {
        "total": total,
        "first_page": first_digest,
        "complete": complete,
        "last_full": batch.observed if complete and status != "unchanged" else None,
        "last_checked": batch.observed,
    }


@dataclass
class Outcome:
    mode: str
    status: str
    requests: int = 0
    queries: dict = field(default_factory=dict)
    state: dict = field(default_factory=dict)
    reason: str | None = None

    def summary(self):
        return {
            "mode": self.mode,
            "status": self.status,
            "requests": self.requests,
            "queries": self.queries,
            "reason": self.reason,
        }


def signals_from_feeds(batch, case_bases):
    """Known documents of a case that appear in the current document feed windows."""
    found = set()
    for _feed, _observed, entries in batch.feed_windows:
        for _guid, base, _version, _access, _updated in entries:
            if base in case_bases:
                found.add(base)
    return found


def collect(batch, store, studies, known, settings, *, view, priority_cases=(), client=None, now=None):
    """Run the register for every case within one shared, serial budget."""
    reason = settings.blocker()
    if reason:
        batch.check("register", register.SEARCH, "disabled", mode=settings.mode, error=reason)
        return Outcome(settings.mode, "disabled", reason=reason)
    now = now or datetime.fromisoformat(batch.observed)
    transport = Transport(batch, settings, client)
    state = load_state(store.db)
    previous = {}
    register_keys = set()
    for key, raw in store.db.execute("SELECT key,data FROM facts WHERE kind='version' AND source='register'"):
        data = json.loads(raw)
        register_keys.add(key)
        previous[key] = {
            "title": data.get("title"),
            "date": data.get("date"),
            "access": data.get("access", "unknown"),
            "fields": data.get("fields", {}),
        }
    outcome = Outcome(settings.mode, "parsed")
    plans = []
    for case, study in studies.items():
        versions = case_versions(view, case)
        bases = {d["base"] for d in versions.values()}
        signals = signals_from_feeds(batch, bases)
        queries = plan(
            case, study, state, versions, register_keys, signals, now, settings, case in priority_cases
        )
        plans.append((case, study, queries))
    # Round-robin over cases so that every case gets its probe before any deep pagination.
    depth = max((len(q) for _, _, q in plans), default=0)
    for i in range(depth):
        for case, study, queries in plans:
            if i >= len(queries):
                continue
            query = queries[i]
            outcome.queries[query.reason] = outcome.queries.get(query.reason, 0) + 1
            try:
                update = run_query(
                    batch,
                    transport,
                    case,
                    query,
                    known.get(case, set()),
                    study.terms,
                    previous,
                    settings,
                    state.get((case, query.key)),
                )
                outcome.state[(case, query.key)] = update
            except Stop as stop:
                outcome.status = "budget" if "budget" in str(stop) else "blocked"
                outcome.reason = str(stop)
                outcome.requests = transport.requests
                return outcome
            except (SourceError, ValueError, KeyError, OSError) as error:
                batch.check("register", query.url(), "failed", case=case, query=query.kind, error=str(error))
                outcome.status = "partial"
    outcome.requests = transport.requests
    return outcome
