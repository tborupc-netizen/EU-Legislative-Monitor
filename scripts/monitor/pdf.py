"""Poppler reads the PDF on stdin. Only page text reaches the temporary file."""

import resource
import subprocess
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from tempfile import TemporaryFile
from time import monotonic

from .access import files
from .model import pdf_ref

TEXT_LIMIT = 12 * 1024 * 1024


@dataclass
class Extraction:
    status: str
    size: int = 0
    sha256: str = ""
    pages: list = field(default_factory=list)
    detail: str = ""


def limits():
    resource.setrlimit(resource.RLIMIT_FSIZE, (TEXT_LIMIT, TEXT_LIMIT))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))


def extract(data):
    if not data.startswith(b"%PDF-"):
        return Extraction("extract_error", detail="Missing PDF signature")
    digest = sha256(data).hexdigest()
    with TemporaryFile() as out:
        try:
            result = subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", "-", "-"],
                input=data,
                stdout=out,
                stderr=subprocess.DEVNULL,
                timeout=25,
                preexec_fn=limits,
                check=False,
            )
            if result.returncode:
                raise ValueError(f"pdftotext exit {result.returncode}")
            out.seek(0)
            text = out.read(TEXT_LIMIT + 1).decode("utf-8")
            if len(text.encode()) >= TEXT_LIMIT:
                raise ValueError("Text limit reached")
        except (OSError, ValueError, subprocess.TimeoutExpired) as err:
            return Extraction("extract_error", len(data), digest, detail=str(err))
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    pages = [page.strip() for page in pages]
    status = "indexed"
    if not any(pages):
        status = "no_text"
    elif not all(pages):
        status = "partial_text"
    return Extraction(status, len(data), digest, pages)


FINISHED = {"indexed", "partial_text", "no_text"}
ACCEPT = "application/pdf,application/octet-stream,*/*;q=0.1"


def index_one(store, client, key, info):
    url = info["url"]
    start = monotonic()
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        # CELLAR answers 406 to "application/pdf" for PDF/A files (application/pdf;type=pdfa2a); the
        # low-priority wildcard is safe because extract() requires the PDF signature.
        data = client.get("pdf", url, ACCEPT, 16 * 1024**2)
        result = extract(data)
        del data
    except ValueError as err:
        result = Extraction("download_error", detail=str(err))
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    store.save_text(key, url, result, info["release"], client.batch.observed, info.get("release_epoch"))
    client.batch.check(
        "pdf",
        url,
        result.status,
        document=info["document"],
        language=info["language"],
        part=info.get("part", url.rsplit("/", 1)[-1]),
        pages=len(result.pages),
        bytes=result.size,
        sha256=result.sha256,
        utf8_bytes=sum(len(p.encode()) for p in result.pages),
        error=result.detail,
        elapsed_s=round(monotonic() - start, 3),
        poppler_cpu_s=round(used.ru_utime + used.ru_stime - cpu.ru_utime - cpu.ru_stime, 3),
    )


def index(store, client, requested, refresh=False):
    view = store.view()
    releases = files(view)
    for doc in dict.fromkeys(requested):
        keys = [f"{doc}@da", f"{doc}@en"] + [
            k for k, r in releases.items() if r.get("part") and r["document"] == doc
        ]
        for key in keys:
            info = releases.get(key, {})
            lang = info.get("language", key.rsplit("@", 1)[-1])
            url = info.get("url")
            if not url:
                client.batch.check(
                    "pdf",
                    "",
                    "skipped",
                    document=doc,
                    language=lang,
                    reason="No attested release for this version and language",
                )
                continue
            previous = store.db.execute("SELECT status,url FROM indexed WHERE key=?", (key,)).fetchone()
            if not refresh and previous and previous["url"] == url and previous["status"] in FINISHED:
                client.batch.check("pdf", url, "already_indexed", document=doc, language=lang)
                continue
            index_one(store, client, key, info)


def auto_index(store, client, cases, limit=8):
    """Rotate across cases, publication years, version types and languages within a bounded batch.

    Phase 6E: within a case, versions with a confirmed case relation come first and the newest
    publication years before older ones, so the backlog of public files follows the negotiation.
    """
    from .report import case_versions, relations

    if not 0 <= limit <= 48:
        raise ValueError("PDF batch must be between 0 and 48")
    view = store.view()
    previous = {
        r["key"]: r
        for r in store.db.execute(
            """SELECT i.key,i.status,a.attempted FROM indexed i LEFT JOIN pdf_attempts a USING(key)"""
        )
    }
    retry_before = datetime.fromisoformat(client.batch.observed) - timedelta(days=1)
    groups = defaultdict(deque)
    retries = {}
    releases = files(view)
    rank = {}
    for case in cases:
        versions = case_versions(view, case)
        levels = {r["right"]: r["confidence"] for r in relations(view, "case_document", case)}
        for key, info in sorted(releases.items()):
            doc, lang = info["document"], info["language"]
            if doc not in versions or lang not in ("da", "en"):
                continue
            version = versions[doc]
            prev = previous.get(key)
            if not info.get("url") or (
                prev
                and (
                    prev["status"] in FINISHED
                    or (prev["attempted"] and datetime.fromisoformat(prev["attempted"]) > retry_before)
                )
            ):
                continue
            if prev:
                retries[key] = prev["attempted"] or ""
                continue
            group = (case, version["year"], version["version"].split()[0], lang)
            groups[group].append(key)
            confirmed = levels.get(doc) == "confirmed"
            rank[group] = min(rank.get(group, 2), 0 if confirmed else 1)
    # Interleave cases first, also when the batch is smaller than the number of groups.
    by_case = defaultdict(deque)
    for group, queue in sorted(groups.items(), key=lambda g: (g[0][0], rank.get(g[0], 2), -g[0][1], g[0][2:])):
        by_case[group[0]].append(queue)
    rotating = deque(by_case.values())
    done = set()
    while rotating and len(done) < limit:
        case_queues = rotating.popleft()
        queue = case_queues.popleft()
        key = queue.popleft()
        if queue:
            case_queues.append(queue)
        if case_queues:
            rotating.append(case_queues)
        if key not in done:
            index_one(store, client, key, releases[key])
            done.add(key)
    # Fresh files anywhere in the queue take precedence. Retry the oldest attempts first.
    for key in sorted(retries, key=lambda k: (retries[k], k))[: limit - len(done)]:
        index_one(store, client, key, releases[key])
        done.add(key)
    return len(done)


def demo(store, example):
    """Recheck the previously indexed public files in a dated sample, using normal indexing."""
    from .http import Client
    from .model import Batch, Evidence, procedure, reference
    from .store import dump

    batch = Batch()
    if len(example["case"]) != 1:
        raise ValueError("Expected a sample of one procedure")
    case = procedure(next(iter(example["case"])))
    header = example["case"][case]
    origin = header["evidence"][0]
    ev = Evidence("example", origin["url"], case, "Dated procedure identity from the sample")
    batch.captured[ev.url] = origin["observed"]
    batch.add("case", case, ev, title=header.get("title"), celex=header.get("celex"))
    wanted = []
    expected = set()
    for base, versions in example["documents"].items():
        for version, item in versions.items():
            ref = reference(f"{base} {version}")
            for lang, listing in item["languages"].items():
                if listing.get("index", {}).get("status") != "indexed" or listing["access"] != "public":
                    continue
                if pdf_ref(listing.get("url", "")) != (ref, lang):
                    raise ValueError("Sample URL does not identify the listed PDF version and language")
                original = next(
                    (e for e in listing["evidence"] if e["source"] in ("register", "rss", "meeting")),
                    None,
                )
                if not original:
                    raise ValueError("Missing published source evidence for the PDF")
                expected.add((ref.key, lang))
                ev = Evidence(
                    "example",
                    original["url"],
                    ref.key,
                    "Dated public PDF listing from " + original["source"],
                )
                batch.captured[ev.url] = original["observed"]
                batch.document(ref, ev, title=item.get("title"), access="public")
                batch.language(ref, lang, ev, "public", url=listing["url"])
                link = next(r for r in item["case_links"] if r["left"] == case)
                batch.relate("case_document", case, ref.key, ev, link["confidence"])
                if ref.key not in wanted:
                    wanted.append(ref.key)
    if not wanted:
        raise ValueError("The sample contains no previously indexed public PDF")
    run, _ = store.apply(batch)
    index(store, Client(batch), wanted, refresh=True)
    for check in batch.checks:
        if check["status"] == "skipped" and (check.get("document"), check.get("language")) in expected:
            check["status"] = "unavailable"
    with store.db:
        store.db.execute("UPDATE runs SET checks=? WHERE id=?", (dump(batch.checks), run))
    return batch.checks
