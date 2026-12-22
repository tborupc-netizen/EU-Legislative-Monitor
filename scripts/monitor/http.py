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
    # Austrian Parliament EU database: JSON metadata only, never document files (phase 6D).
    "www.parlament.gv.at",
    # Folketingets åbne data: the session of a Commission proposal, for the eu.dk status sheet link.
    "oda.ft.dk",
}
PARLAMENT = "www.parlament.gv.at"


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
        if target.netloc == PARLAMENT:
            # The Austrian EU database redirects a version page to its base item as HTML. The adapter
            # decides whether and how to read the target, after its own robots check.
            raise Redirected(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SourceError(ValueError):
    pass


class Redirected(SourceError):
    def __init__(self, location):
        super().__init__(f"Redirected to {location}")
        self.location = location


class Client:
    def __init__(self, batch, interval=0.75, *, retries=1):
        self.batch = batch
        self.interval = interval
        self.retries = retries
        self.last = 0
        self.opener = build_opener(Redirects())

    def get(self, source, url, accept, limit=5_000_000):
        return self._fetch(source, url, accept, limit)

    def post_json(self, source, url, payload, limit=5_000_000):
        """A read-only search submitted as a JSON body. Used only where a source documents POST."""
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
        return json.loads(self._fetch(source, url, "application/json", limit, body))

    def _fetch(self, source, url, accept, limit, body=None):
        headers = {
            "Accept": accept,
            "User-Agent": "EU-Legislative-Monitor/0.1 (+https://github.com/tborupc-netizen/EU-Legislative-Monitor)",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = Request(official(url), data=body, headers=headers, method="POST" if body is not None else "GET")
        for attempt in range(self.retries + 1):
            time.sleep(max(0, self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            started = self.last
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
                                elapsed_s=round(time.monotonic() - started, 3),
                                **detail,
                            )
                            return body
                        chunks.append(chunk)
                        size += len(chunk)
                    raise SourceError("Byte or time limit reached")
            except Redirected as moved:
                self.batch.check(source, url, "redirected", location=moved.location, attempt=attempt + 1,
                                 elapsed_s=round(time.monotonic() - started, 3))
                raise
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
            will_retry = retry and attempt < self.retries
            self.batch.check(
                source,
                url,
                "retry" if will_retry else "failed",
                **{**detail, "http": http},
                error=reason,
                attempt=attempt + 1,
                elapsed_s=round(time.monotonic() - started, 3),
            )
            if not will_retry:
                raise SourceError(reason)
            time.sleep(1.5)

    def json(self, source, url, accept="application/json"):
        return json.loads(self.get(source, url, accept))
