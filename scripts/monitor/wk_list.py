"""Read the layout-preserving text of a public English Council WK distribution list."""

import json
import re
import sys
from datetime import datetime

from .model import compact, reference

ROW = re.compile(r"^\s*(WK\s+\d+\s+\d{4}\s+(?:INIT|(?:REV|ADD|COR|EXT|AMD)\s+\d+)"
                 r"(?:\s+(?:REV|ADD|COR|EXT|AMD)\s+\d+)*)\s+(\d{2}/\d{2}/\d{4})\s+(\S.*)$")
GROUP = re.compile(r"List of working papers \(WK\) distributed (?:in|to) the (.+?) in the (?:period|first|second|Q[1-4])", re.I)


def extract(text):
    pages = text.rstrip("\f\n").split("\f")
    # The PDF subject can wrap onto the next line.
    _, _, subject = pages[0].partition("Subject:")
    heading = compact(subject.split("\n\n", 1)[0])
    group = GROUP.search(heading)
    result = {"body": group[1] if group else None, "pages": len(pages), "entries": [], "unparsed": []}
    for page, portion in enumerate(pages, 1):
        active = None
        for line in portion.splitlines():
            match = ROW.match(line)
            if match:
                ref = reference(match[1], document_feed=True)
                date = datetime.strptime(match[2], "%d/%m/%Y").date().isoformat()
                active = {"base": ref.base, "version": ref.key, "date": date, "title": compact(match[3]), "page": page}
                result["entries"].append(active)
                title_column = match.start(3)
            elif re.match(r"^\s*WK\s+\d", line):
                result["unparsed"].append({"page": page, "line": line.strip()})
                active = None
            elif active and line.strip() and len(line) - len(line.lstrip()) >= title_column:
                active["title"] += " " + compact(line)
            else:
                active = None
    return result


if __name__ == "__main__":
    print(json.dumps(extract(sys.stdin.read()), ensure_ascii=False, indent=2))
