"""Diagnose af adgang til Østrigs EU-database fra det miljø, scriptet kører i.

Manuelt værktøj til workflowet "Diagnose – Østrigs EU-database" (docs/austrian-api-diagnostics.md).
Det rører hverken databasen, Supabase, secrets eller indsamlingens køer.

Trin: DNS, TCP pr. adresse (IPv4 og IPv6 hver for sig), TLS-håndtryk, GET robots.txt, GET én kendt
offentlig metadataside (kun hvis robots.txt tillader den) og ét POST til WFP_030 med et søgegrundlag,
der virkede i fase 6D.

HTTP-forespørgslerne dannes af produktionens egen klient (scripts/monitor/http.py: samme headers,
User-Agent, timeout og redirect-regler) og sendes med dens opener, men uden klientens automatiske
retry. Grænser: højst fem HTTP-forespørgsler, mindst fire sekunder mellem dem, ingen gentagelser,
stop ved HTTP 401/403/407/429, Retry-After eller browserkontrol. Er en proxy konfigureret i miljøet,
sendes ingen HTTP-forespørgsler.
"""

import argparse
import http.client
import inspect
import json
import os
import platform
import socket
import ssl
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from scripts.monitor.http import Client, Redirected
from scripts.monitor.model import Batch
from scripts.monitor.sources import parlament_at as at

HOST = urlsplit(at.ROOT).hostname
PORT = 443
# Item page documented in docs/phase-6d-report.md (WK 14963/26), fetched as JSON like the adapter does.
ITEM = at.ITEM.format(gp="XXVIII", inr=95971) + "?json=TRUE"
# A search body that returned HTTP 200 in phase 6D (docs/data-sources.md), on the adapter's BASE_QUERY.
SEARCH_URL = at.SEARCH.format(page=1, size=at.PAGE_SIZE)
SEARCH_BODY = {**at.BASE_QUERY, "JAMO": ["2026"], "SUCH": ["public contracts and concessions"]}
MAX_HTTP = 5
INTERVAL = 4.0
TIMEOUT = 16  # scripts/monitor/http.py
LIMITING_HTTP = {401, 403, 407, 429}
SIGNAL_HEADERS = ("server", "via", "x-cache", "x-cdn", "x-iinfo", "cf-ray", "x-sucuri-id", "x-akamai-transformed",
                  "x-amz-cf-id", "x-azure-ref", "retry-after", "x-ratelimit-limit", "x-ratelimit-remaining")
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")


def stamp():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def family(value):
    return {socket.AF_INET: "IPv4", socket.AF_INET6: "IPv6"}.get(value, str(value))


def failure(error):
    """A network error as data: type, errno and text."""
    reason = getattr(error, "reason", None)
    inner = reason if isinstance(reason, BaseException) else error
    return {"type": type(inner).__name__, "errno": getattr(inner, "errno", None), "error": str(error)[:300],
            "timeout": isinstance(inner, (TimeoutError, socket.timeout))}


# --- Environment (no network) ----------------------------------------------------------------------

def environment():
    try:
        rows = Path("/proc/net/if_inet6").read_text().splitlines()
        # Scope 00 is global; link-local (20) and loopback (10) cannot reach the internet.
        ipv6_global = sum(1 for r in rows if r.split()[3] == "00")
    except (OSError, IndexError):
        ipv6_global = None
    source = inspect.getsource(socket.create_connection)
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "runner": {k: os.environ.get(k) for k in ("RUNNER_OS", "RUNNER_ENVIRONMENT", "ImageOS", "ImageVersion",
                                                   "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")},
        "proxy_configured": sorted(v for v in PROXY_VARS if os.environ.get(v)),
        "ipv6_global_addresses": ipv6_global,
        # Python 3.11+: with several addresses, socket.create_connection raises only the LAST error.
        "create_connection_raises_last_error": "raise only the last error" in source,
    }


def route(fam, address):
    """Whether the kernel has a route to the address: a UDP connect sends nothing."""
    with socket.socket(fam, socket.SOCK_DGRAM) as s:
        try:
            s.connect((address, PORT))
            return {"route": True, "source": s.getsockname()[0]}
        except OSError as error:
            return {"route": False, **failure(error)}


# --- DNS, TCP and TLS (no HTTP) --------------------------------------------------------------------

def dns():
    out = {"time": stamp(), "host": HOST}
    t = time.monotonic()
    try:
        infos = socket.getaddrinfo(HOST, PORT, type=socket.SOCK_STREAM)
        # The order the HTTP client tries addresses in (after the system's RFC 6724 sorting).
        out["order"] = [{"family": family(f), "address": sa[0]} for f, _, _, _, sa in infos]
    except OSError as error:
        out["order"], out["error"] = [], failure(error)
    out["elapsed_s"] = round(time.monotonic() - t, 3)
    for fam in (socket.AF_INET, socket.AF_INET6):
        try:
            found = sorted({sa[0] for *_, sa in socket.getaddrinfo(HOST, PORT, fam, socket.SOCK_STREAM)})
            out[family(fam)] = {"addresses": found, "route": route(fam, found[0]) if found else None}
        except OSError as error:
            out[family(fam)] = {"addresses": [], **failure(error)}
    return out


def tcp(addresses):
    """One plain TCP connect per address (at most two per family), each with the client's timeout."""
    results = []
    for fam, address in addresses:
        sock = socket.socket(fam, socket.SOCK_STREAM)
        sock.settimeout(TIMEOUT)
        t = time.monotonic()
        entry = {"time": stamp(), "family": family(fam), "address": address}
        try:
            sock.connect((address, PORT))
            entry.update(ok=True)
        except OSError as error:
            entry.update(ok=False, **failure(error))
        finally:
            entry["connect_s"] = round(time.monotonic() - t, 3)
            sock.close()
        results.append(entry)
    return results


def tls(fam, address):
    """A TLS handshake as http.client makes it (default context, ALPN http/1.1, SNI); no HTTP is sent."""
    entry = {"time": stamp(), "family": family(fam), "address": address}
    context = http.client._create_https_context(11)
    sock = socket.socket(fam, socket.SOCK_STREAM)
    sock.settimeout(TIMEOUT)
    t = time.monotonic()
    try:
        sock.connect((address, PORT))
        entry["connect_s"] = round(time.monotonic() - t, 3)
        t2 = time.monotonic()
        with context.wrap_socket(sock, server_hostname=HOST) as wrapped:
            entry["tls_s"] = round(time.monotonic() - t2, 3)
            cert = wrapped.getpeercert() or {}
            entry.update(ok=True, version=wrapped.version(), cipher=(wrapped.cipher() or [None])[0],
                         alpn=wrapped.selected_alpn_protocol(), not_after=cert.get("notAfter"),
                         issuer=dict(x[0] for x in cert.get("issuer", ())).get("organizationName"))
    except (OSError, ssl.SSLError) as error:
        entry.update(ok=False, **failure(error))
        sock.close()
    entry["total_s"] = round(time.monotonic() - t, 3)
    return entry


# --- HTTP with the production client ---------------------------------------------------------------

class _Captured(Exception):
    """Raised by the recording opener so that the production client's own request is captured."""


def production_request(method, url, accept, payload=None):
    """The urllib Request and timeout exactly as scripts/monitor/http.Client builds them."""
    client = Client(Batch(), interval=0)
    seen = []

    class Recorder:
        def open(self, req, timeout=None):
            seen.append((req, timeout))
            raise _Captured()

    real, client.opener = client.opener, Recorder()
    try:
        if method == "POST":
            client.post_json(at.SOURCE, url, payload)
        else:
            client.get(at.SOURCE, url, accept)
    except _Captured:
        pass
    req, timeout = seen[0]
    return real, req, timeout


class Timing:
    """Wraps http.client's connect steps (calling the originals) to time TCP and TLS, and an audit hook
    to see every address the client's socket connects to. The client itself is unchanged."""

    def __init__(self):
        self.current = None
        self._tcp, self._tls = http.client.HTTPConnection.connect, http.client.HTTPSConnection.connect
        timing = self

        def tcp_connect(conn):
            t = time.monotonic()
            try:
                return timing._tcp(conn)
            finally:
                if timing.current is not None:
                    timing.current["tcp_s"] = round(time.monotonic() - t, 3)
                    if conn.sock is not None:
                        peer = conn.sock.getpeername()
                        timing.current["peer"] = {"family": family(conn.sock.family), "address": peer[0]}

        def tls_connect(conn):
            t = time.monotonic()
            try:
                return timing._tls(conn)
            finally:
                if timing.current is not None:
                    total = round(time.monotonic() - t, 3)
                    timing.current["connect_s"] = total
                    if "tcp_s" in timing.current and conn.sock is not None:
                        timing.current["tls_s"] = round(total - timing.current["tcp_s"], 3)

        http.client.HTTPConnection.connect = tcp_connect
        http.client.HTTPSConnection.connect = tls_connect
        sys.addaudithook(self._audit)
        self.start = time.monotonic()

    def _audit(self, event, args):
        if event == "socket.connect" and self.current is not None:
            sock, address = args
            if sock.type == socket.SOCK_STREAM and isinstance(address, tuple):
                self.current.setdefault("attempts", []).append(
                    {"family": family(sock.family), "address": address[0],
                     "at_s": round(time.monotonic() - self.current["_t0"], 3)})


def signals(headers, body):
    out = {k: headers.get(k) for k in SIGNAL_HEADERS if headers and headers.get(k)}
    if headers and headers.get_all("Set-Cookie"):
        # Only the cookie names: values are never recorded.
        out["set_cookie_names"] = sorted({c.split("=", 1)[0].strip() for c in headers.get_all("Set-Cookie")})
    markers = [m.decode() for m in at.CHALLENGE if m in (body or b"")[:20000]]
    if markers:
        out["challenge_markers"] = markers
    return out


def http_test(timing, label, method, url, accept, payload=None):
    opener, req, timeout = production_request(method, url, accept, payload)
    entry = {"test": label, "time": stamp(), "method": method, "url": url,
             "user_agent": req.get_header("User-agent"), "accept": req.get_header("Accept"), "timeout_s": timeout}
    entry["_t0"] = time.monotonic()
    timing.current = entry
    body, headers = b"", None
    try:
        with opener.open(req, timeout=timeout) as res:
            headers = res.headers
            entry["http"] = res.status
            body = res.read(5_000_001)
    except Redirected as moved:
        entry["redirect"] = moved.location
    except HTTPError as error:
        headers = error.headers
        entry["http"] = error.code
        body = error.read(20_000)
        error.close()
    except (URLError, OSError, http.client.HTTPException) as error:
        entry["network_error"] = failure(error)
    finally:
        timing.current = None
    entry["total_s"] = round(time.monotonic() - entry.pop("_t0"), 3)
    entry["content_type"] = headers.get_content_type() if headers else None
    entry["bytes"] = len(body)
    entry["signals"] = signals(headers, body)
    entry["access_limited"] = bool(entry.get("http") in LIMITING_HTTP or entry["signals"].get("retry-after")
                                   or entry["signals"].get("challenge_markers"))
    return entry, body


def check_item(body):
    try:
        page = at.item(json.loads(body), at.ITEM.format(gp="XXVIII", inr=95971))
        return {"expected_json": True, "zitation": page.zitation, "kind": page.kind}
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        return {"expected_json": False, "error": str(error)[:200], "starts_with": body[:80].decode("utf-8", "replace")}


def check_search(body):
    try:
        total, pages, rows = at.rows(json.loads(body))
        return {"expected_json": True, "count": total, "pages": pages, "rows": len(rows)}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return {"expected_json": False, "error": str(error)[:200], "starts_with": body[:80].decode("utf-8", "replace")}


def run():
    report = {"started": stamp(), "host": HOST, "environment": environment()}
    report["dns"] = dns()
    order = [(socket.AF_INET if a["family"] == "IPv4" else socket.AF_INET6, a["address"]) for a in report["dns"]["order"]]
    picks = [p for f in (socket.AF_INET, socket.AF_INET6) for p in [x for x in dict.fromkeys(order) if x[0] == f][:2]]
    report["tcp"] = tcp(picks)
    first_ok = {}
    for p in report["tcp"]:
        if p["ok"]:
            first_ok.setdefault(p["family"], p["address"])
    report["tls"] = [tls(socket.AF_INET if f == "IPv4" else socket.AF_INET6, a) for f, a in first_ok.items()]
    report["http"] = []
    if report["environment"]["proxy_configured"]:
        report["http_skipped"] = "Proxy konfigureret i miljøet; ingen HTTP-forespørgsler (krav: ingen proxyer)"
        return report
    timing = Timing()
    last_end = None

    def send(label, method, url, accept, payload=None):
        nonlocal last_end
        if len(report["http"]) >= MAX_HTTP:
            raise RuntimeError("HTTP budget")
        if last_end is not None:
            time.sleep(max(0.0, last_end + INTERVAL - time.monotonic()))
        entry, body = http_test(timing, label, method, url, accept, payload)
        last_end = time.monotonic()
        report["http"].append(entry)
        return entry, body

    robots, body = send("robots.txt", "GET", at.ROBOTS, "text/plain")
    if robots["access_limited"] or robots.get("http") != 200:
        report["stopped"] = "robots.txt ikke læst med HTTP 200; ingen yderligere forespørgsler"
        return report
    rules = RobotFileParser()
    rules.parse(body.decode("utf-8", "replace").splitlines())
    allowed = {"item": rules.can_fetch(at.AGENT, ITEM), "search": rules.can_fetch(at.AGENT, SEARCH_URL)}
    robots["robots_allows"] = allowed
    if allowed["item"]:
        item, body = send("metadataside", "GET", ITEM, "application/json")
        if item.get("http") == 200:
            item["validation"] = check_item(body)
        if item["access_limited"]:
            report["stopped"] = "Adgangsbegrænsning ved metadatasiden"
            return report
    if allowed["search"]:
        search, body = send("WFP_030", "POST", SEARCH_URL, "application/json", SEARCH_BODY)
        search["payload"] = SEARCH_BODY
        if search.get("http") == 200:
            search["validation"] = check_search(body)
        if search["access_limited"]:
            report["stopped"] = "Adgangsbegrænsning ved WFP_030"
    report["finished"] = stamp()
    return report


def markdown(r):
    env, d = r["environment"], r["dns"]
    lines = ["## Diagnose – Østrigs EU-database", "",
             f"Start {r['started']} · Python {env['python']} · {env['runner'].get('ImageOS') or env['platform']} "
             f"{env['runner'].get('ImageVersion') or ''} · globale IPv6-adresser: {env['ipv6_global_addresses']} · "
             f"`create_connection` rejser sidste fejl: {env['create_connection_raises_last_error']}", "",
             "| Trin | Adresse | Resultat | Tid |", "|---|---|---|---|"]
    lines.append(f"| DNS (rækkefølge) | {', '.join(a['address'] for a in d['order']) or '–'} | "
                 f"{'fejl: ' + d['error']['error'] if d.get('error') else 'ok'} | {d['elapsed_s']} s |")
    for fam in ("IPv4", "IPv6"):
        info = d.get(fam) or {}
        rt = info.get("route") or {}
        lines.append(f"| Rute {fam} | {', '.join(info.get('addresses', [])) or '–'} | "
                     f"{'ok' if rt.get('route') else 'ingen rute: ' + str(rt.get('error') or info.get('error'))} | |")
    for t in r["tcp"]:
        lines.append(f"| TCP {t['family']} | {t['address']} | {'ok' if t['ok'] else t['error']} | {t['connect_s']} s |")
    for t in r["tls"]:
        res = f"ok, {t.get('version')}" if t.get("ok") else t.get("error")
        lines.append(f"| TLS {t['family']} | {t['address']} | {res} | {t.get('tls_s', '–')} s (i alt {t['total_s']} s) |")
    for h in r["http"]:
        res = (f"HTTP {h['http']}, {h['content_type']}, {h['bytes']} byte" if "http" in h
               else f"omdirigeret til {h['redirect']}" if "redirect" in h else h["network_error"]["error"])
        if h.get("validation"):
            res += f", forventet JSON: {h['validation']['expected_json']}"
        if h["signals"]:
            res += f", signaler: {json.dumps(h['signals'], ensure_ascii=False)}"
        peer = h.get("peer", {}).get("address", "–")
        tries = " → ".join(f"{a['family']}@{a['at_s']}s" for a in h.get("attempts", []))
        lines.append(f"| {h['method']} {h['test']} | {peer} ({tries or 'ingen forsøg'}) | {res} | "
                     f"TCP {h.get('tcp_s', '–')} s, TLS {h.get('tls_s', '–')} s, i alt {h['total_s']} s |")
    for key in ("http_skipped", "stopped"):
        if r.get(key):
            lines += ["", f"**{r[key]}**"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
