"""Bounded, serial HTTPS reads restricted to official sources, including redirects."""

import json
import time
from hashlib import sha256
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOSTS = {
    "www.consilium.europa.eu",
    "data.consilium.europa.eu",
    "law-tracker.europa.eu",
    "eur-lex.europa.eu",
    "publications.europa.eu",
    "op.europa.eu",
}


def official(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc.lower() not in HOSTS:
        raise ValueError(f"URL outside official HTTPS sources: {url}")
    return url


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(official(newurl))
        if target.netloc == "www.consilium.europa.eu" and newurl != req.full_url:
            raise SourceError("Council HTML redirect requires a separate robots-permitted lookup")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SourceError(ValueError):
    pass


class Client:
    def __init__(self, batch, interval=0.75):
        self.batch = batch
        self.interval = interval
        self.last = 0
        self.opener = build_opener(Redirects())

    def get(self, source, url, accept, limit=5_000_000):
        req = Request(
            official(url),
            headers={
                "Accept": accept,
                "User-Agent": "EU-Legislative-Monitor/0.1 (+https://github.com/tborupc-netizen/EU-Legislative-Monitor)",
            },
        )
        for attempt in range(2):
            time.sleep(max(0, self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            http = None
            detail = {}
            retry = False
            try:
                with self.opener.open(req, timeout=16) as res:
                    http = res.status
                    mime = res.headers.get_content_type()
                    detail = {"http": http, "mime": mime, "final_url": res.url}
                    if http != 200 or mime not in accept.split(","):
                        raise SourceError(f"Unexpected HTTP {http} / {mime}")
                    expected = res.headers.get("Content-Length")
                    if expected and int(expected) > limit:
                        raise SourceError("Response exceeds byte limit")
                    chunks, size = [], 0
                    deadline = time.monotonic() + 25
                    while size <= limit and time.monotonic() < deadline:
                        chunk = res.read1(min(65_536, limit + 1 - size))
                        if not chunk:
                            if expected and size != int(expected):
                                raise SourceError("Truncated response")
                            body = b"".join(chunks)
                            self.batch.check(
                                source,
                                url,
                                "received",
                                bytes=size,
                                sha256=sha256(body).hexdigest(),
                                **detail,
                            )
                            return body
                        chunks.append(chunk)
                        size += len(chunk)
                    raise SourceError("Byte or time limit reached")
            except HTTPError as error:
                http = error.code
                reason = str(error)
                if error.headers.get("Retry-After"):
                    detail["retry_after"] = True
                    reason += " (Retry-After)"
                retry = http in (502, 503, 504) and not error.headers.get("Retry-After")
                error.close()
            except (HTTPException, OSError, URLError, ValueError) as error:
                reason = str(error)
                retry = isinstance(error, (HTTPException, OSError, URLError))
            self.batch.check(
                source,
                url,
                "retry" if retry and not attempt else "failed",
                **{**detail, "http": http},
                error=reason,
                attempt=attempt + 1,
            )
            if not retry or attempt:
                raise SourceError(reason)
            time.sleep(1.5)

    def json(self, source, url, accept="application/json"):
        return json.loads(self.get(source, url, accept))
