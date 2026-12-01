"""Source observations and deterministic identifiers. URLs and titles are data."""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit

COUNCIL = re.compile(
    r"(PE[- ]CONS|ST|WK|CM|SN|PE|DS) (\d+) (\d{4})"
    r" ((?:INIT|(?:REV|ADD|COR|EXT|AMD) \d+)(?: (?:REV|ADD|COR|EXT|AMD) \d+)*)"
)
# Additional series and declassification revisions observed in the historical document feeds.
DOCUMENT_FEED_ID = re.compile(
    r"(PE[- ]CONS|ST|WK|CM|SN|PE|DS|AD|XT) (\d+) (\d{4})"
    r" ((?:INIT|(?:REV|ADD|COR|EXT|AMD|DCL) \d+)(?: (?:REV|ADD|COR|EXT|AMD|DCL) \d+)*)"
)
COMMISSION = re.compile(r"(COM|SWD|SEC|JOIN)/(\d{4})/(\d+)(?:/(FINAL))?", re.IGNORECASE)
PROCEDURE = re.compile(r"(\d{4})/(\d{4})\s*\(([A-Z]{2,5})\)")
PDF_PATH = re.compile(r"/doc/document/([^/]+)/([a-z]{2})/pdf", re.IGNORECASE)
RSS_DOCUMENT_BASIS = "Document metadata in official Council RSS channel"
LEVELS = {"possible": 1, "probable": 2, "confirmed": 3}


def utcnow():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def compact(value):
    return " ".join((value or "").split())


def procedure(value):
    m = PROCEDURE.fullmatch(value.strip().upper())
    if not m:
        raise ValueError(f"Invalid procedure: {value}")
    return f"{m[1]}/{m[2]}({m[3]})"


def api_ref(case):
    year, number, _ = PROCEDURE.fullmatch(procedure(case)).groups()
    return f"{year}_{int(number)}"


@dataclass(frozen=True)
class Reference:
    institution: str
    series: str
    number: int
    year: int
    version: str

    @property
    def base(self):
        return f"{self.series} {self.number}/{self.year}"

    @property
    def key(self):
        return f"{self.base} {self.version}"


def reference(value, *, document_feed=False):
    normalized = compact(re.sub(r"[-_/]", " ", unquote(value).upper()))
    m = (DOCUMENT_FEED_ID if document_feed else COUNCIL).fullmatch(normalized)
    if m:
        return Reference("Council", m[1].replace(" ", "-"), int(m[2]), int(m[3]), m[4])
    display = re.fullmatch(
        r"(COM|SWD|SEC|JOIN)\s*\((\d{4})\)\s*(\d+)(?:\s+(FINAL))?", value.strip(), re.IGNORECASE
    )
    canonical = re.fullmatch(
        r"(COM|SWD|SEC|JOIN) (\d+)/(\d{4}) (FINAL|UNSPECIFIED)", value.strip(), re.IGNORECASE
    )
    if canonical:
        return Reference(
            "Commission",
            canonical[1].upper(),
            int(canonical[2]),
            int(canonical[3]),
            canonical[4].upper(),
        )
    m = display or COMMISSION.fullmatch(value.strip())
    if m:
        return Reference(
            "Commission", m[1].upper(), int(m[3]), int(m[2]), (m[4] or "UNSPECIFIED").upper()
        )
    raise ValueError(f"Unrecognised versioned document reference: {value}")


def pdf_ref(url, *, document_feed=False):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "data.consilium.europa.eu":
        return None
    match = PDF_PATH.fullmatch(parsed.path)
    if not match or parsed.query:
        return None
    try:
        return reference(match[1], document_feed=document_feed), match[2].lower()
    except ValueError:
        return None


def link_ref(url, label=""):
    pdf = pdf_ref(url)
    if pdf:
        return pdf[0]
    immc = parse_qs(urlsplit(url).query).get("ImmcIdentifier", [""])[0]
    for candidate in (immc, label.split(" (")[0]):
        try:
            return reference(candidate)
        except ValueError:
            pass
    return None


@dataclass(frozen=True)
class Evidence:
    source: str
    url: str
    locator: str
    basis: str


@dataclass
class Batch:
    observed: str = field(default_factory=utcnow)
    captured: dict = field(default_factory=dict)
    facts: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    feed_windows: list = field(default_factory=list)

    # Replayed RSS observations can have different capture times within one daily batch.
    fact_times: dict[int, str] = field(default_factory=dict)

    def add(self, kind, key, evidence, **data):
        self.facts.append((kind, key, evidence, data))

    def document(self, ref, evidence, **data):
        self.add(
            "version",
            ref.key,
            evidence,
            base=ref.base,
            version=ref.version,
            institution=ref.institution,
            series=ref.series,
            number=ref.number,
            year=ref.year,
            **data,
        )

    def language(self, ref, lang, evidence, access="unknown", **data):
        self.add(
            "language",
            f"{ref.key}@{lang}",
            evidence,
            document=ref.key,
            language=lang,
            access=access,
            **data,
        )

    def relate(self, relation, left, right, evidence, confidence="confirmed"):
        if confidence not in LEVELS or not evidence.basis or not evidence.url:
            raise ValueError("A relation needs a confidence level and source evidence")
        key = json.dumps([relation, left, right], separators=(",", ":"))
        self.add(
            "relation", key, evidence, relation=relation, left=left, right=right, confidence=confidence
        )

    def check(self, source, url, status, **details):
        self.checks.append(dict(source=source, url=url, status=status, **details))
