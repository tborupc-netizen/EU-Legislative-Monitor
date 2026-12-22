"""Public Council notes listing the working papers (WK) distributed in a working party (phase 6D/6E).

Example: ST 11462/2023 INIT, "List of working papers (WK) distributed in the Working Party on Customs
Union in the period January - June 2023". The General Secretariat publishes such lists as ordinary ST
documents. Each row gives a WK number with version, the creation date and the subject.

Only text is used. The PDF is read from data.consilium.europa.eu into memory by the existing PDF
extraction, which keeps no file. A list row is evidence that the WK version existed with that subject
and date. It is not evidence of a case relation by itself: the working party handles many files. A
case relation needs a literal subject phrase (probable/possible) or the procedure number in the
subject (confirmed). Meeting relations are never derived from a list. Some lists centre multi-line
cells vertically, so only the text on a row's own line counts as evidence.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from .. import deadline
from ..model import LEVELS, Evidence, Reference, compact
from .parlament_at import phrase_in

ROW = re.compile(
    r"^\s*(WK)\s+(\d{1,6})\s+(\d{4})\s+((?:INIT|(?:REV|ADD|COR|EXT|AMD|DCL)\s+\d+)(?:\s+(?:REV|ADD|COR|EXT|AMD|DCL)\s+\d+)*)"
    r"\s+(\d{2}/\d{2}/\d{4})(?:\s+(\S.*))?\s*$"
)
FOOTER = (
    re.compile(r"^\s*\d{1,6}/\d{2}(?:\s+(?:REV|ADD|COR)\s+\d+)*\s{2,}\S+.*\d\s*$"),  # "11462/23   AF/ea   1"
    re.compile(r"\s{8,}(?:EN|DA|FR|DE)\s*$"),  # "ECOFIN 2 B          EN"
)
TITLE = re.compile(r"Subject:\s*(.+?)(?:\n\s*\n|$)", re.S)
PARTY = re.compile(r"(Working Party on .+?)\s+(?:in the|between|during|from)\b", re.I)


@dataclass
class WkRow:
    """`line` is the subject text printed on the number line itself. `subject` adds the following
    indented lines. Some lists centre multi-line cells vertically, so lines next to a row can belong to
    the neighbouring row: only `line` is used as evidence, `subject` is context for a human reader."""

    ref: Reference
    created: str
    subject: str
    line: str = ""


@dataclass
class WkList:
    title: str
    working_party: str | None
    rows: list = field(default_factory=list)
    unparsed: list = field(default_factory=list)


def _footer(line):
    return any(p.search(line) for p in FOOTER)


def parse(pages):
    """Rows of a WK list from extracted page texts. Lines that cannot be attributed are reported."""
    first = pages[0] if pages else ""
    title_match = TITLE.search(first)
    title = compact(title_match[1]) if title_match else ""
    party = PARTY.search(title)
    result = WkList(title, compact(party[1]) if party else None)
    for page in pages:
        current = None
        column = 0
        for line in page.splitlines():
            m = ROW.match(line)
            if m:
                version = compact(m[4])
                ref = Reference("Council", "WK", int(m[2]), int(m[3]), version)
                created = datetime.strptime(m[5], "%d/%m/%Y").date().isoformat()
                current = WkRow(ref, created, compact(m[6] or ""), compact(m[6] or ""))
                # Without a subject on the row, the next indented line starts it.
                column = m.start(6) if m[6] else 5
                result.rows.append(current)
                continue
            if not line.strip() or _footer(line):
                current = None
                continue
            indent = len(line) - len(line.lstrip())
            if current and indent >= column - 4:
                current.subject = compact(current.subject + " " + line.strip())
            elif re.match(r"^\s*WK\s+\d", line):
                result.unparsed.append(compact(line))
    return result


def candidates(wk_list, case, terms):
    """Case candidates by literal evidence on the row's own line. The working party never qualifies."""
    year, num, kind = re.fullmatch(r"(\d{4})/(\d{4})\((\w+)\)", case).groups()
    out = []
    for row in wk_list.rows:
        if re.search(rf"\b{year}/{num}\s*\(\s*{kind}\s*\)", row.line, re.I):
            out.append((row, "confirmed", "Procedure number in the WK list subject"))
            continue
        for i, term in enumerate(terms):
            if phrase_in(term, row.line):
                out.append((row, "probable" if i == 0 else "possible", f"Literal subject phrase: {term}"))
                break
    return out


# --- Phase 6E: layout-aware parsing from word coordinates ---------------------------------------------
#
# The lists are tables with three columns (reference, creation date, subject). A subject cell can span
# several lines, and the lists differ in where the reference sits in its row: on the first line
# (top-aligned), on the last line (bottom-aligned) or in the middle (centred). Text extraction alone
# cannot tell which neighbouring lines belong to which number. The word coordinates can: within a cell
# the lines follow at a constant leading, between two cells the gap is larger (cell padding). A row is
# accepted as a clean cell when its gap-bounded group holds exactly one reference. Groups with several
# references are split by the document's own layout, which is measured on its clean multi-line cells,
# and a centred split is only accepted when the reconstructed cells fit the group exactly. Everything
# else is kept with the reference line only and marked ambiguous.

import subprocess
from tempfile import TemporaryFile

from lxml import etree

from ..pdf import TEXT_LIMIT, limits

# A version number is never the day of the following date ("WK 14268 2023 REV 26/10/2023").
_PART = r"(?:REV|ADD|COR|EXT|AMD|DCL)\s*\d+(?![\d/])"
ANCHOR = re.compile(rf"^WK\s+(\d{{1,6}})\s*[ /]\s*(\d{{4}}|\d{{2}})\s+((?:INIT|{_PART})(?:\s+{_PART})*)(?![\w/])")
BARE_VERSION = re.compile(r"^WK\s+\d{1,6}\s*[ /]\s*(?:\d{4}|\d{2})\s+(?:REV|ADD|COR)\b(?=\s+\d{2}/\d{2}/\d{4}|\s*$)")
FILES = re.compile(r"\b(\d{4})/(\d{4})\s*\((COD|CNS|NLE|APP|BUD|INI|SYN)\)")
DATE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
# A reference cut off in the reference column, completed by the next line's reference-column words:
# "WK 17198" + "2023 INIT", "WK 2072 2024" + "INIT", "WK 14268 2023 REV" + "1".
_VERSION = rf"(?:INIT|{_PART})(?:\s+{_PART})*"
PARTIAL = (
    ("year", re.compile(r"^WK\s+(\d{1,6})$"), re.compile(rf"^(\d{{4}}|\d{{2}})\s+({_VERSION})$")),
    ("version", re.compile(r"^WK\s+(\d{1,6})\s*[ /]\s*(\d{4}|\d{2})$"), re.compile(rf"^({_VERSION})$")),
    ("number", re.compile(r"^WK\s+(\d{1,6})\s*[ /]\s*(\d{4}|\d{2})\s+((?:INIT\s+)?(?:(?:REV|ADD|COR|EXT|AMD|DCL)\s*\d+\s+)*(?:REV|ADD|COR|EXT|AMD|DCL))$"),
     re.compile(rf"^(\d+(?:\s+{_PART})*)$")),
)
MORE_PARTS = re.compile(rf"^({_PART}(?:\s+{_PART})*)$")
HEADER = re.compile(r"^(?:Reference|Document|Ref\.?\s*No\.?)(?=\s|$)")
HEADING = re.compile(r"^(?:WORKING PARTY|WORKING PARTIES|AD HOC WORKING PARTY|GROUP|ATTACH[ÉE]S)\b[A-Z ,()\-–'&/]*$")


@dataclass
class LayoutRow:
    ref: Reference
    created: str
    subject: str
    line: str
    page: int
    method: str  # cell | top | bottom | centre | ambiguous
    working_party: str | None = None

    @property
    def evidence(self):
        """The text a relation may rest on: the whole cell when its extent is certain."""
        return self.subject if self.method != "ambiguous" else self.line


@dataclass
class LayoutList:
    title: str
    working_party: str | None
    layout: str | None
    rows: list = field(default_factory=list)
    unparsed: list = field(default_factory=list)
    files: list = field(default_factory=list)

    @property
    def file_specific(self):
        """A list kept for one proposal ("Proposal for a REGULATION ... - list of working papers")."""
        return bool(self.files) and bool(re.match(r"^\s*(Proposal|Draft|[A-Z][\w\- ]{2,40} Review)\b", self.title)) \
            and re.search(r"list of working papers", self.title, re.I) is not None


def words_of(data):
    """Word boxes per page from an in-memory PDF. Only coordinates and text leave Poppler."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("Missing PDF signature")
    with TemporaryFile() as out:
        result = subprocess.run(["pdftotext", "-bbox", "-enc", "UTF-8", "-", "-"], input=data, stdout=out,
                                stderr=subprocess.DEVNULL, timeout=25, preexec_fn=limits, check=False)
        if result.returncode:
            raise ValueError(f"pdftotext exit {result.returncode}")
        out.seek(0)
        raw = out.read(TEXT_LIMIT + 1)
        if len(raw) > TEXT_LIMIT:
            raise ValueError("Text limit reached")
    root = etree.fromstring(raw, etree.XMLParser(recover=True, resolve_entities=False, no_network=True))
    pages = []
    for page in root.iter("{*}page"):
        words = [(float(w.get("xMin")), float(w.get("yMin")), float(w.get("xMax")), float(w.get("yMax")), w.text or "")
                 for w in page.iter("{*}word")]
        pages.append((float(page.get("height") or 842), words))
    return pages


def _lines(words):
    """Visual lines: words whose tops are within 2 pt, left to right."""
    rows = []
    for x0, y0, x1, y1, t in sorted(words, key=lambda w: (round(w[1], 1), w[0])):
        if rows and abs(rows[-1]["y"] - y0) < 2:
            rows[-1]["words"].append((x0, t))
        else:
            rows.append({"y": y0, "words": [(x0, t)]})
    for r in rows:
        r["words"].sort()
        r["text"] = compact(" ".join(t for _, t in r["words"]))
        r["x"] = r["words"][0][0]
    return rows


def _leading(ys):
    gaps = [round(b - a, 1) for a, b in zip(ys, ys[1:]) if 0 < b - a < 25]
    if not gaps:
        return None
    counts = {}
    for g in gaps:
        counts[g] = counts.get(g, 0) + 1
    # The smallest frequent gap is the leading inside a cell (any gap on a sparse page).
    need = max(2, len(gaps) // 20) if len(gaps) >= 10 else 1
    frequent = [g for g, n in counts.items() if n >= need] or list(counts)
    return min(frequent)


def _date_x(line):
    """x of the first date on a line: the right edge of the reference column on that line."""
    return next((x for x, t in line["words"] if re.fullmatch(r"\d{2}/\d{2}/\d{4}", t)), None)


def _anchor_slot(text, number, y, heading):
    m = ANCHOR.match(text)
    rest = text[m.end():]
    date = DATE.search(rest)
    body = rest[date.end():] if date else ""
    return {"page": number, "y": y, "kind": "anchor", "text": text, "match": m, "date": date[1] if date else None,
            "subject": compact(body), "party": heading}


def _wrapped(line, partial):
    """Complete a cut-off reference with this line's reference-column words: (slot, rest words) or None."""
    left = compact(" ".join(t for x, t in line["words"] if x < partial["bound"]))
    right = [(x, t) for x, t in line["words"] if x >= partial["bound"]]
    m = partial["continuation"].match(left)
    if not m:
        return None
    head = partial["head"]
    if partial["kind"] == "year":
        ref = f"WK {head[1]} {m[1]} {m[2]}"
    elif partial["kind"] == "version":
        ref = f"WK {head[1]} {head[2]} {m[1]}"
    elif partial["kind"] == "number":
        ref = f"WK {head[1]} {head[2]} {head[3]} {m[1]}"
    else:  # more version parts after a complete reference
        ref = f"{partial['ref']} {m[1]}"
    text = compact(f"{ref} {partial['rest']}")
    if not ANCHOR.match(text) or ANCHOR.match(text).end() < len(ref):
        return None
    slot = _anchor_slot(text, partial["slot"]["page"], partial["slot"]["y"], partial["slot"]["party"])
    return slot, right


def parse_words(pages):
    """Rows of a WK list from word boxes. See the module notes on layouts and ambiguity."""
    slots, heading, started, subject_x, title, files = [], None, False, None, "", set()
    partial = None  # a reference cut off in the reference column, waiting for the next line
    intro = False  # "The following working papers (WK) ..." seen: a table without a header row may follow
    for number, (height, words) in enumerate(pages, 1):
        footer = height - 75
        for line in _lines(words):
            text = line["text"]
            if number == 1 and not started:
                m = re.search(r"Subject:\s*(.+)", text)
                if m and not title:
                    title = m[1]
                elif title and not re.search(r"list of working papers", title, re.I) and line["x"] > 150 \
                        and not re.match(r"^(The|Delegations)\b", text):
                    title = compact(title + " " + text)
            if line["y"] > footer or re.match(r"^\d{1,6}/\d{2}\b.*\b\d+$", text) or re.fullmatch(r"[A-Z0-9.\s]+\s(EN|FR)", text):
                continue
            if number == 1:
                files.update(f"{m[1]}/{m[2]}({m[3]})" for m in FILES.finditer(text))
            if not started and re.match(r"^The following working papers\b", text):
                intro = True
            if not started and intro and re.match(r"^WK\s+\d", text):
                # A table without a header row starts at its first reference.
                started = True
                slots.append({"page": number, "y": line["y"] - 1, "kind": "break"})
            if HEADER.match(text) and re.search(r"\b(Subject|Title)\b", text):
                started = True
                subject_x = next((x for x, t in line["words"] if t in ("Subject", "Title")), subject_x)
                slots.append({"page": number, "y": line["y"], "kind": "break"})
                continue
            if not started:
                continue
            if HEADING.match(text) and not text.startswith("WK"):
                heading = compact(text.title())
                slots.append({"page": number, "y": line["y"], "kind": "break"})
                continue
            if text in ("Date", "Creation Date") or re.fullmatch(r"(Creation\s+)?Date", text):
                continue
            if partial is not None:
                done = _wrapped(line, partial)
                if done:
                    slot, right = done
                    partial["slot"].clear()
                    partial["slot"].update(slot)
                    partial = None
                    if right:
                        rest = compact(" ".join(t for _, t in right))
                        slots.append({"page": number, "y": line["y"], "kind": "text", "subject": rest, "x": right[0][0]})
                    continue
                if partial["kind"] != "more":
                    partial["slot"].update(kind="bad")  # reported as unparsed, never guessed
                partial = None
            bound = _date_x(line)
            left = compact(" ".join(t for x, t in line["words"] if bound is not None and x < bound))
            cut = next(((kind, h, c) for kind, head, c in PARTIAL if bound is not None and (h := head.match(left))), None)
            if cut and not ANCHOR.match(text):
                kind, h, c = cut
                slot = {"page": number, "y": line["y"], "kind": "partial", "text": text, "party": heading}
                slots.append(slot)
                rest = compact(" ".join(t for x, t in line["words"] if x >= bound))
                partial = {"kind": kind, "head": h, "continuation": c, "bound": bound, "rest": rest, "slot": slot}
                continue
            m = ANCHOR.match(text)
            if m and bound is not None and ANCHOR.fullmatch(left):
                # A complete reference may still continue with further version parts ("ADD 1" + "REV 2").
                slot = _anchor_slot(text, number, line["y"], heading)
                slots.append(slot)
                partial = {"kind": "more", "head": None, "continuation": MORE_PARTS, "bound": bound, "ref": left,
                           "rest": compact(" ".join(t for x, t in line["words"] if x >= bound)), "slot": slot}
                continue
            if m or BARE_VERSION.match(text):
                rest = text[m.end():] if m else ""
                date = DATE.search(rest if m else text)
                body = rest[date.end():] if (m and date) else ""
                slots.append({"page": number, "y": line["y"], "kind": "anchor" if m else "bad", "text": text,
                              "match": m, "date": date[1] if date else None, "subject": compact(body),
                              "party": heading})
                continue
            slots.append({"page": number, "y": line["y"], "kind": "text", "subject": text, "x": line["x"]})
    if partial is not None and partial["kind"] != "more":
        partial["slot"].update(kind="bad")
    for slot in slots:
        if slot["kind"] == "partial":
            slot["kind"] = "bad"
    # Groups of slots separated by a gap larger than the in-cell leading, per page.
    result = LayoutList(title, None, None, files=sorted(files))
    groups = []
    for page in sorted({s["page"] for s in slots}):
        on_page = [s for s in slots if s["page"] == page]
        # The leading is measured between lines that carry subject text; a reference line without
        # text sits between two text lines in centred tables and would halve the measured gap.
        texts = [s for s in on_page if s["kind"] != "break" and s.get("subject")]
        leading = _leading([s["y"] for s in texts]) or 12.0
        page_groups, current, last_y = [], [], None
        for s in on_page:
            if s["kind"] == "break":
                if current:
                    page_groups.append(current)
                current, last_y = [], None
                continue
            if not s.get("subject"):
                current.append(s)  # placed below by its position
                continue
            if current and last_y is not None and s["y"] - last_y > leading + 0.3:
                page_groups.append(current)
                current = []
            current.append(s)
            last_y = s["y"]
        if current:
            page_groups.append(current)
        # A reference line without text belongs to the group whose vertical extent contains it.
        for g in page_groups:
            bare = [s for s in g if not s.get("subject")]
            text = [s for s in g if s.get("subject")]
            if not text:
                groups.append(sorted(g, key=lambda s: s["y"]))
                continue
            keep = list(text)
            for s in bare:
                home = next((h for h in page_groups if any(x.get("subject") for x in h)
                             and min(x["y"] for x in h if x.get("subject")) - 1 <= s["y"]
                             <= max(x["y"] for x in h if x.get("subject")) + 1), None)
                if home is g or home is None:
                    keep.append(s)
                else:
                    home.append(s)
            g[:] = keep
        for g in page_groups:
            if g:
                groups.append(sorted(g, key=lambda s: s["y"]))
    # Layout of the document, measured on clean multi-line cells.
    votes = {"top": 0, "bottom": 0, "centre": 0}
    for g in groups:
        anchors = [i for i, s in enumerate(g) if s["kind"] == "anchor"]
        if len(anchors) == 1 and len(g) >= 2:
            i = anchors[0]
            votes["top" if i == 0 else "bottom" if i == len(g) - 1 else "centre"] += 1
    layout = max(votes, key=votes.get) if any(votes.values()) else None
    result.layout = layout
    previous = None  # the last row, for a top-aligned cell continued in a later group or page
    pending_bottom = []  # lines of a bottom-aligned cell whose reference follows in a later group
    for g in groups:
        # An unparsed reference still bounds its own cell: its lines are dropped, never given to a neighbour.
        anchors = [i for i, s in enumerate(g) if s["kind"] in ("anchor", "bad")]
        for s in g:
            if s["kind"] == "bad":
                result.unparsed.append(s["text"])
        texts_of = lambda lines: [x["subject"] for x in lines if x.get("subject")]  # noqa: E731
        if not anchors:
            if layout == "top" and previous is not None:
                previous.subject = compact(previous.subject + " " + " ".join(texts_of(g)))
            elif layout == "bottom":
                pending_bottom += texts_of(g)
            continue
        if layout == "top" and anchors[0] > 0 and previous is not None:
            # Lines above the first reference of a group continue the previous row (page break).
            previous.subject = compact(previous.subject + " " + " ".join(texts_of(g[: anchors[0]])))
            g, anchors = g[anchors[0]:], [i - anchors[0] for i in anchors]
        trailing = []
        if layout == "bottom" and anchors[-1] < len(g) - 1:
            # Lines below the last reference start the next row.
            trailing = texts_of(g[anchors[-1] + 1:])
            g = g[: anchors[-1] + 1]
        for k, (i, lines, method) in enumerate(_split(g, anchors, layout)):
            s = g[i]
            if s["kind"] == "bad":
                previous = None
                continue
            m = s["match"]
            texts = texts_of(lines)
            if k == 0 and pending_bottom and layout == "bottom":
                texts = pending_bottom + texts
                method = "bottom"
            ref = Reference("Council", "WK", int(m[1]), int(m[2]) if len(m[2]) == 4 else 2000 + int(m[2]),
                            compact(re.sub(r"(REV|ADD|COR|EXT|AMD|DCL)\s*(\d+)", r"\1 \2", m[3])))
            try:
                created = datetime.strptime(s["date"], "%d/%m/%Y").date().isoformat() if s["date"] else ""
            except ValueError:
                created = ""
            row = LayoutRow(ref, created, compact(" ".join(texts)), s["subject"], s["page"], method, s["party"])
            result.rows.append(row)
            previous = row if method != "ambiguous" else None
        pending_bottom = trailing
    party = PARTY.search(result.title)
    result.working_party = compact(party[1]) if party else None
    return result


def _split(group, anchors, layout):
    """Assign the lines of a gap-bounded group to its references: (anchor index, lines, method)."""
    if len(anchors) == 1:
        return [(anchors[0], group, "cell")]
    out = []
    if layout == "top":
        for k, i in enumerate(anchors):
            end = anchors[k + 1] if k + 1 < len(anchors) else len(group)
            out.append((i, group[i:end], "top"))
        if anchors[0] > 0:
            out[0] = (anchors[0], group[: anchors[1] if len(anchors) > 1 else len(group)], "ambiguous")
        return out
    if layout == "bottom":
        start = 0
        for i in anchors:
            out.append((i, group[start: i + 1], "bottom"))
            start = i + 1
        if start < len(group):
            out[-1] = (anchors[-1], out[-1][1], "ambiguous")
        return out
    if layout == "centre":
        # Each reference sits at the vertical centre of its cell. Rebuild the cells from the top of
        # the group and accept them only if they end exactly at the bottom of the group.
        ys = [s["y"] for s in group]
        leading = min((b - a for a, b in zip(ys, ys[1:]) if b > a), default=12.0)
        top = group[0]["y"]
        bounds = []
        for i in anchors:
            bottom = 2 * group[i]["y"] - top
            bounds.append((top, bottom))
            top = bottom + leading
        if abs(bounds[-1][1] - group[-1]["y"]) < 1.0:
            for (lo, hi), i in zip(bounds, anchors):
                out.append((i, [s for s in group if lo - 1 <= s["y"] <= hi + 1], "centre"))
            return out
    return [(i, [group[i]], "ambiguous") for i in anchors]


def layout_candidates(wk_list, case, terms, phrase=None):
    """Case candidates from a layout-parsed list. Evidence is the row's own cell; ambiguous rows use
    only their reference line. A working party or list never qualifies on its own."""
    year, num, kind = re.fullmatch(r"(\d{4})/(\d{4})\((\w+)\)", case).groups()
    out = []
    for row in wk_list.rows:
        text = row.evidence
        if row.ref.year < int(year):
            continue
        if re.search(rf"\b{year}/{num}\s*\(\s*{kind}\s*\)", text, re.I):
            out.append((row, "confirmed", "Procedure number in the WK list subject"))
            continue
        if phrase and phrase_in(phrase, text):
            out.append((row, "probable", f"Distinctive phrase of the procedure title in the WK list subject: {phrase}"))
            continue
        for i, term in enumerate(terms):
            if phrase_in(term, text):
                out.append((row, "probable" if i == 0 else "possible", f"Literal subject phrase in the WK list: {term}"))
                break
    return out


# --- Phase 6E: automatic discovery and collection -----------------------------------------------------

import json
import os
from urllib.parse import urlencode

SOURCE = "wk_list"
CELLAR = "https://publications.europa.eu/webapi/rdf/sparql"
PDF_URL = "https://data.consilium.europa.eu/doc/document/{series}-{number}-{year}-{version}/en/pdf"
DISCOVERY = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?alias ?title ?date WHERE {
 ?expr cdm:expression_title ?title .
 ?title bif:contains '"list of working papers"' .
 ?expr cdm:expression_belongs_to_work ?work ;
   cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
 ?work owl:sameAs ?alias . FILTER(STRSTARTS(STR(?alias),"http://publications.europa.eu/resource/consil/"))
 OPTIONAL { ?work cdm:work_date_document ?date }
} ORDER BY ?alias LIMIT 2000"""
LIST_TITLE = re.compile(r"list of working papers", re.I)
STATE = (
    """CREATE TABLE IF NOT EXISTS wk_lists (
    list_key TEXT PRIMARY KEY, title TEXT, url TEXT, sources TEXT NOT NULL, discovered TEXT NOT NULL,
    listed TEXT, public INTEGER, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, parsed TEXT,
    sha256 TEXT, pages INTEGER, rows INTEGER, unparsed TEXT, layout TEXT, working_party TEXT, files TEXT,
    file_specific INTEGER, error TEXT)""",
    """CREATE TABLE IF NOT EXISTS wk_list_rows (
    list_key TEXT NOT NULL, wk_key TEXT NOT NULL, created TEXT, subject TEXT, line TEXT, page INTEGER,
    method TEXT, working_party TEXT, PRIMARY KEY(list_key, wk_key))""",
)


@dataclass(frozen=True)
class WkSettings:
    mode: str = "on"
    max_lists: int = 4

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        mode = (env.get("MONITOR_WK_LISTS") or "on").strip().lower()
        if mode not in ("on", "off"):
            raise ValueError("MONITOR_WK_LISTS must be on or off")
        raw = env.get("MONITOR_WK_MAX_LISTS")
        limit = int(raw) if raw not in (None, "") else 4
        if not 0 <= limit <= 40:
            raise ValueError("MONITOR_WK_MAX_LISTS must be between 0 and 40")
        return cls(mode, limit)

    def public(self):
        return {"mode": self.mode, "max_lists": self.max_lists}


@dataclass
class WkOutcome:
    status: str
    lists: dict = field(default_factory=dict)
    rows: dict = field(default_factory=dict)
    read: list = field(default_factory=list)
    found: dict = field(default_factory=dict)
    discovered: dict = field(default_factory=dict)
    backlog: dict = field(default_factory=dict)

    def summary(self):
        states = {}
        for info in self.lists.values():
            states[info["state"]] = states.get(info["state"], 0) + 1
        return {"status": self.status, "lists": len(self.lists), "states": states, "read": self.read,
                "discovered": self.discovered, "backlog": self.backlog,
                "candidates": {c: {lvl: sum(v == lvl for v in found.values()) for lvl in ("confirmed", "probable", "possible")}
                               for c, found in self.found.items()}}


def list_key(ref):
    return ref.key


def pdf_url(ref):
    return PDF_URL.format(series=ref.series.replace("-", ""), number=ref.number, year=ref.year,
                          version=ref.version.replace(" ", "-"))


# Version of parse_words. A list read with an older parser that gave no rows is read again.
PARSER_VERSION = 2


def _schema(db):
    for statement in STATE:
        db.execute(statement)
    if "parser" not in {c[1] for c in db.execute("PRAGMA table_info(wk_lists)")}:
        db.execute("ALTER TABLE wk_lists ADD COLUMN parser INTEGER")  # additive; NULL = parser 1


def load(db):
    _schema(db)
    cols = [c[1] for c in db.execute("PRAGMA table_info(wk_lists)")]
    lists = {r[0]: dict(zip(cols, r)) for r in db.execute("SELECT * FROM wk_lists")}
    rows = {}
    for r in db.execute("SELECT list_key,wk_key,created,subject,line,page,method,working_party FROM wk_list_rows"):
        rows.setdefault(r[0], []).append(r[1:])
    return lists, rows


def save(db, outcome):
    """Inside the transaction that stores the batch."""
    _schema(db)
    cols = ["list_key", "title", "url", "sources", "discovered", "listed", "public", "state", "attempts", "parsed",
            "sha256", "pages", "rows", "unparsed", "layout", "working_party", "files", "file_specific", "error",
            "parser"]
    db.executemany(f"INSERT OR REPLACE INTO wk_lists({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                   [tuple(info.get(c) for c in cols) for info in outcome.lists.values()])
    for key in outcome.read:
        db.execute("DELETE FROM wk_list_rows WHERE list_key=?", (key,))
        db.executemany("INSERT OR REPLACE INTO wk_list_rows VALUES (?,?,?,?,?,?,?,?)",
                       [(key, *r) for r in outcome.rows.get(key, [])])


def _note(found, key, source, title=None, listed=None, public=None):
    info = found.setdefault(key, {"sources": set(), "title": None, "listed": None, "public": None})
    info["sources"].add(source)
    info["title"] = info["title"] or title
    info["listed"] = info["listed"] or listed
    if public is not None:
        info["public"] = public if info["public"] is None else (info["public"] or public)


def discover(batch, client, view=None, feed_rows=(), at_rows=()):
    """Public Council notes titled "List of working papers ..." from CELLAR, the RSS archive, facts
    already collected and (optionally) the Austrian EU database. Returns {list key: info}."""
    from ..model import reference

    found = {}
    url = CELLAR + "?" + urlencode({"query": DISCOVERY, "format": "application/sparql-results+json"})
    try:
        data = client.json("cellar", url, "application/sparql-results+json")
        for b in data["results"]["bindings"]:
            alias = b["alias"]["value"].rsplit("/", 1)[-1]
            try:
                ref = reference(alias.replace("_", " "))
            except ValueError:
                continue
            if ref.series == "ST" and LIST_TITLE.search(b["title"]["value"]):
                _note(found, ref.key, "cellar", b["title"]["value"], (b.get("date") or {}).get("value", "")[:10], True)
        batch.check(SOURCE, CELLAR, "parsed", query="wk_list_discovery", lists=len(found))
    except (ValueError, KeyError, OSError) as error:
        batch.check(SOURCE, CELLAR, "failed", query="wk_list_discovery", error=str(error))
    for version, subject, link, access in feed_rows:
        try:
            ref = reference(version, document_feed=True)
        except ValueError:
            continue
        if ref.series == "ST" and LIST_TITLE.search(subject or ""):
            _note(found, ref.key, "rss", subject, None, access == "public" or None)
    for key, record in (view or {}).get("version", {}).items():
        title = record.get("title") or ""
        if key.startswith("ST ") and LIST_TITLE.search(title):
            public = record.get("access") == "public" or None
            _note(found, key, "facts", title, record.get("date"), public)
    for key, title, received, marking in at_rows:
        if key.startswith("ST ") and LIST_TITLE.search(title or ""):
            # A LIMITE list is recorded but never read: its text is not public.
            _note(found, key, "parlament_at", title, received, False if marking == "LIMITE" else None)
    return found


GENERIC_QUALIFIER = re.compile(r"\d|attach|expert|half-day|meeting|videoconf|informal|high level|am\b|pm\b", re.I)


def _body_parts(name):
    """("main name", "configuration" or None) of a Council working party, or None for other bodies.

    "Working Party (Attachés) on Competitiveness and Growth (Public Procurement)" gives
    ("competitiveness and growth", "public procurement"); qualifiers such as dates or attachés are ignored.
    """
    text = re.sub(r"\(([^()]*)\)", lambda m: " " if GENERIC_QUALIFIER.search(m[1]) else m[0], name or "")
    m = re.search(r"\b(?:working party|working parties|group)\b\s*(?:on:?\s+(?:the\s+)?)?(.+)$", text, re.I)
    if not m:
        return None
    rest = m[1]
    config = re.search(r"\(([^()]{6,})\)", rest)
    main = compact(re.sub(r"\(.*?\)|\bmeetings?\b", " ", rest, flags=re.I)).strip(" -–,.").casefold()
    if len(main) < 6:
        main = None
    if not main and not config:
        return None
    return main, compact(config[1]).casefold() if config else None


def body_phrases(bodies):
    """Distinctive phrases of a case's Council working parties, from body names with repetitions
    (EU Law Tracker and the case's confirmed meetings). For each working party the most frequent
    configuration is used ("public procurement" rather than "competitiveness and growth", which
    covers many configurations); without a configuration the name itself ("customs union")."""
    counts = {}
    for name in bodies or []:
        parts = _body_parts(name)
        if parts:
            counts.setdefault(parts[0] or parts[1], Counter())[parts[1]] += 1
    out = set()
    for main, configs in counts.items():
        config, _ = max(configs.items(), key=lambda kv: (kv[1], kv[0] is None))
        phrase = config or main
        if phrase and len(phrase) >= 6:
            out.add(phrase)
    return out


def _priority(info, cases, phrases=None):
    """Lists naming one of a case's working parties from the case's own year first, then lists of
    the cases' period, newest first. Every public list is read eventually; the order only decides
    which runs read it. `phrases` maps case to its phrases (a set applies to every case)."""
    year = int((info.get("listed") or "0000")[:4] or 0)
    start = min((int(c[:4]) for c in cases), default=0)
    title = (info.get("title") or "").casefold()
    per_case = phrases if isinstance(phrases, dict) else {c: phrases or () for c in cases}
    named = any(year >= int(c[:4]) and any(p in title for p in per_case.get(c, ())) for c in cases)
    return (named, year >= start, info.get("listed") or "", info["list_key"])


def read_list(client, ref):
    data = client.get("pdf", pdf_url(ref), "application/pdf,application/octet-stream", 16 * 1024**2)
    try:
        from hashlib import sha256

        digest = sha256(data).hexdigest()
        parsed = parse_words(words_of(data))
    finally:
        del data  # the PDF is never stored
    return digest, parsed


def candidates_for(case, info, rows, terms, phrase):
    """Candidates of one case in one stored list."""
    wk = LayoutList(info.get("title") or "", info.get("working_party"), info.get("layout"))
    for wk_key, created, subject, line, page, method, party in rows:
        from ..model import reference

        try:
            ref = reference(wk_key)
        except ValueError:
            continue
        wk.rows.append(LayoutRow(ref, created or "", subject or "", line or "", page or 0, method or "ambiguous", party))
    files = json.loads(info.get("files") or "[]")
    if info.get("file_specific") and case in files:
        level = "confirmed" if len(files) == 1 else "probable"
        basis = (f"Listed in the Council's own WK list for {case}" if level == "confirmed"
                 else f"Listed in the Council's WK list for {len(files)} files including {case}")
        return [(row, level, basis) for row in wk.rows if row.ref.year >= int(case[:4])]
    return layout_candidates(wk, case, terms, phrase)


def collect(batch, store, studies, titles, client, settings, *, view=None, feed_rows=(), at_rows=(), bodies=None):
    """Discover, read a bounded number of public lists, and match all stored rows to every case."""
    from .parlament_at import relevance_terms, title_phrase

    if settings.mode == "off":
        batch.check(SOURCE, CELLAR, "disabled", error="WK-lister er slået fra")
        return WkOutcome("disabled")
    lists, stored = load(store.db)
    outcome = WkOutcome("parsed", lists=lists, rows=stored)
    found = discover(batch, client, view, feed_rows, at_rows)
    for key, info in found.items():
        entry = lists.get(key)
        if entry is None:
            entry = lists[key] = {"list_key": key, "title": info["title"], "url": None, "sources": "[]",
                                  "discovered": batch.observed, "listed": info["listed"], "public": None,
                                  "state": "pending", "attempts": 0}
        sources = sorted(set(json.loads(entry["sources"])) | info["sources"])
        entry["sources"] = json.dumps(sources)
        entry["title"] = entry.get("title") or info["title"]
        entry["listed"] = entry.get("listed") or info["listed"]
        if info["public"] is not None:
            entry["public"] = int(bool(info["public"] or entry.get("public")))
        if entry["state"] == "pending" and entry.get("public") == 0:
            entry["state"] = "not_public"
        outcome.discovered[key] = sources
    from ..model import reference

    phrases = {c: body_phrases(list((bodies or {}).get(c, [])) + list(getattr(studies[c], "bodies", None) or []))
               for c in studies}
    for e in lists.values():
        if e["state"] in ("empty", "unparsed") and (e.get("parser") or 1) < PARSER_VERSION:
            e.update(state="pending", attempts=0)  # a newer parser may read what the old one could not
    queue = sorted((e for e in lists.values() if e["state"] in ("pending", "failed") and e["attempts"] < 3
                    and e.get("public") != 0), key=lambda e: _priority(e, studies, phrases), reverse=True)
    for entry in queue[settings.max_lists:]:
        named, in_period = _priority(entry, studies, phrases)[:2]
        kind = "working_party_lists" if named else "period_lists" if in_period else "older_lists"
        outcome.backlog[kind] = outcome.backlog.get(kind, 0) + 1
    for position, entry in enumerate(queue[: settings.max_lists]):
        if deadline.expired():
            # Lists not started stay pending in the permanent list table for the next run.
            left = len(queue[: settings.max_lists]) - position
            outcome.backlog["time_budget"] = left
            batch.check(SOURCE, CELLAR, "budget", pending=left, error=deadline.REASON)
            outcome.status = "partial"
            break
        ref = reference(entry["list_key"])
        entry["url"] = pdf_url(ref)
        entry["attempts"] += 1
        try:
            digest, parsed = read_list(client, ref)
        except (ValueError, OSError, SyntaxError, IndexError, KeyError, subprocess.SubprocessError) as error:
            # A list that cannot be read or parsed is retried later; the run continues.
            entry.update(state="failed", error=str(error)[:300])
            batch.check(SOURCE, entry["url"], "failed", error=str(error))
            outcome.status = "partial"
            continue
        entry.update(state="parsed" if parsed.rows else "unparsed" if parsed.unparsed else "empty",
                     parsed=batch.observed, sha256=digest, parser=PARSER_VERSION,
                     pages=None, rows=len(parsed.rows), unparsed=json.dumps(parsed.unparsed[:50]),
                     layout=parsed.layout, working_party=parsed.working_party, files=json.dumps(parsed.files),
                     file_specific=int(parsed.file_specific), error=None,
                     title=entry.get("title") or parsed.title)
        stored[entry["list_key"]] = [(r.ref.key, r.created, r.subject[:600], r.line[:300], r.page, r.method,
                                      r.working_party) for r in parsed.rows]
        outcome.read.append(entry["list_key"])
        batch.check(SOURCE, entry["url"], "parsed", rows=len(parsed.rows), layout=parsed.layout,
                    unparsed=len(parsed.unparsed), methods={m: sum(r.method == m for r in parsed.rows)
                                                          for m in {r.method for r in parsed.rows}})
    for case, study in studies.items():
        title = (titles or {}).get(case, "")
        terms = relevance_terms(case, study, title)
        phrase = title_phrase(title)
        hits = {}
        for key, rows in stored.items():
            info = lists.get(key) or {}
            for row, level, basis in candidates_for(case, info, rows, terms, phrase):
                ev = Evidence(SOURCE, info.get("url") or pdf_url(reference(key)), f"{key} · {row.ref.key}", basis)
                batch.document(row.ref, ev, title=row.subject or row.line, date=row.created, access="unknown",
                               wk_list=key, wk_list_method=row.method, wk_list_working_party=row.working_party)
                batch.relate("case_document", case, row.ref.key, ev, level)
                if LEVELS[level] > LEVELS.get(hits.get(row.ref.key), 0):
                    hits[row.ref.key] = level
        outcome.found[case] = hits
    return outcome


AT_STATE = """CREATE TABLE IF NOT EXISTS wk_at_searches (
    year INTEGER PRIMARY KEY, searched TEXT NOT NULL, total INTEGER, next_page INTEGER NOT NULL DEFAULT 1,
    rows_read INTEGER NOT NULL DEFAULT 0)"""


def _at_schema(db):
    db.execute(AT_STATE)
    columns = {r[1] for r in db.execute("PRAGMA table_info(wk_at_searches)")}
    # Checkpoints from before page resumption get the columns (additive).
    if "next_page" not in columns:
        db.execute("ALTER TABLE wk_at_searches ADD COLUMN next_page INTEGER NOT NULL DEFAULT 1")
    if "rows_read" not in columns:
        db.execute("ALTER TABLE wk_at_searches ADD COLUMN rows_read INTEGER NOT NULL DEFAULT 0")


def at_discovery(batch, store, at_settings, cases, now, client=None, budget=3, revisit_days=30):
    """List notes in the Austrian EU database ("List of working papers" per year), within a small
    request budget of its own. Only when that source is enabled.

    A year's search continues on its next page in the next run when the budget ends, and the rows of
    the pages already read are returned at once (they are stored as discovered lists in the same
    transaction). A year is complete when all pages are read and the rows match the source's count;
    it is searched again after `revisit_days`, the current year in every run.
    Returns (rows, state) where state maps year to (searched, total, next_page, rows_read).
    """
    from datetime import timedelta

    from . import parlament_at as at

    if at_settings is None or at_settings.blocker():
        return [], {}
    _at_schema(store.db)
    done = {y: (s, t, p, r) for y, s, t, p, r in store.db.execute(
        "SELECT year,searched,total,next_page,rows_read FROM wk_at_searches")}
    first = min((int(c[:4]) for c in cases), default=now.year)
    stale = (now - timedelta(days=revisit_days)).isoformat()
    older = [y for y in range(first, now.year) if y not in done or (done[y][0] or "") < stale or done[y][2] > 1]
    # Searches already under way continue first, so that a small budget always progresses.
    years = [now.year] + sorted(older, key=lambda y: (done.get(y, ("", None, 1, 0))[2] <= 1, y))
    settings = at.AtSettings(mode="live", interval=at_settings.interval, max_requests=budget, max_items=0)
    transport = at.Transport(batch, settings, client)
    found, state = [], {}
    for year in years:
        if transport.requests >= budget:
            break
        searched, _, page, read = done.get(year, ("", None, 1, 0))
        if page <= 1:
            page, read = 1, 0
        params = {**at.BASE_QUERY, "JAMO": [str(year)], "SUCH": ["List of working papers"]}
        pages, total, stop = page, None, None
        # Give older years at least one request even when the current year spans many pages.
        request_cap = max(1, budget // 2) if year == now.year and older and budget > 1 else budget
        while page <= pages and page <= at.MAX_PAGES and transport.requests < request_cap:
            try:
                payload = transport.search("WFP_030", params, page)
                total, pages, part = at.rows(payload)
            except (at.Stop, at.SourceError, ValueError, KeyError) as error:
                stop = error
                batch.check(SOURCE, at.SEARCH.format(page=page, size=at.PAGE_SIZE),
                            error.status if isinstance(error, at.Stop) else "failed", query="wk_list_discovery",
                            year=year, page=page, error=str(error))
                break
            pages = pages or 0
            read += len(payload.get("rows") or [])
            found += [(r.ref.key, r.title, r.received, r.marking) for r in part if r.ref]
            page += 1
        if stop is not None:
            # The pages read so far are kept; the search continues on this page in the next run.
            state[year] = (searched or "", total, page, read)
            if isinstance(stop, at.Stop):
                break
            continue
        if transport.requests >= request_cap and page <= min(pages, at.MAX_PAGES):
            state[year] = (searched or "", total, page, read)
            if transport.requests >= budget:
                break
            continue
        complete = total is not None and read == total
        state[year] = (batch.observed if complete else (searched or ""), total, 1, 0)
        batch.check(SOURCE, at.SEARCH.format(page=1, size=at.PAGE_SIZE), "parsed" if complete else "partial",
                    query="wk_list_discovery", year=year, total=total, rows=read)
    return found, state


def save_at(db, state):
    _at_schema(db)
    db.executemany("INSERT OR REPLACE INTO wk_at_searches(year,searched,total,next_page,rows_read) VALUES (?,?,?,?,?)",
                   [(y, *v) for y, v in sorted(state.items())])
