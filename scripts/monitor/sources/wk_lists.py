"""Public Council notes listing the working papers (WK) distributed in a working party.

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
from dataclasses import dataclass, field
from datetime import datetime

from ..model import Reference, compact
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
