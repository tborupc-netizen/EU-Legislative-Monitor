"""Use a saved, dated user lookup when the Council disallows generic HTML crawlers."""

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from urllib.robotparser import RobotFileParser

from ..http import SourceError, official

ROBOTS = "https://www.consilium.europa.eu/robots.txt"


def lookup_key(url):
    p = urlsplit(official(url))
    return p.netloc, p.path, tuple(sorted(parse_qsl(p.query)))


class CouncilHTML:
    def __init__(self, client, manifest=None):
        self.client = client
        self.captures = {}
        self.rules = None
        self.meetings = {}
        if manifest:
            path = Path(manifest)
            for row in json.loads(path.read_text()):
                when = datetime.fromisoformat(row["observed"])
                if when.tzinfo is None:
                    raise ValueError("Capture timestamp must include timezone")
                local = (path.parent / row["file"]).resolve()
                if not local.is_relative_to(path.parent.resolve()):
                    raise ValueError("Capture file must be relative to the manifest directory")
                self.captures[lookup_key(row["url"])] = (local, when)
                if row.get("meeting_for"):
                    self.meetings.setdefault(row["meeting_for"], []).append(row["url"])

    def get(self, source, url, accept):
        capture = self.captures.get(lookup_key(url))
        if capture:
            path, when = capture
            with path.open("rb") as f:
                data = f.read(5_000_001)
            if len(data) > 5_000_000:
                raise SourceError("Saved page exceeds byte limit")
            self.client.batch.captured[url] = when.astimezone(UTC).isoformat(timespec="microseconds")
            self.client.batch.check(
                source, url, "saved_html", observed=when.isoformat(), bytes=len(data)
            )
            return data
        if self.rules is None:
            robots = self.client.get("council_rules", ROBOTS, "text/plain")
            self.rules = RobotFileParser()
            self.rules.parse(robots.decode().splitlines())
        if not self.rules.can_fetch("EU-Legislative-Monitor", url):
            reason = (
                "Consilium robots.txt disallows unattended HTML retrieval; supply a dated saved lookup"
            )
            self.client.batch.check(source, url, "blocked", error=reason)
            raise SourceError(reason)
        return self.client.get(source, url, accept)
