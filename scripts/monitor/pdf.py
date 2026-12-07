"""Poppler reads the PDF on stdin. Only page text reaches the temporary file.

Two kinds of PDF processing are kept apart on purpose:

- Ordinary document processing (extract_header, used by the daily collection). Poppler converts the
  first page only (``-f 1 -l 1``) and at most the first HEADER_CHARS characters are kept: the
  document header (document type, sender, recipient, subject) that the web app shows with each
  version. The whole file is still downloaded: a PDF cannot be cut reliably at the first page.
- Document discovery and historical source analysis (extract, used to read public WK lists in the
  audit tools). Every page is converted; nothing of it is stored by the daily collection.
"""

import re
import resource
import subprocess
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from tempfile import TemporaryFile
from time import monotonic

from . import deadline
from .access import files
from .model import pdf_ref

TEXT_LIMIT = 12 * 1024 * 1024
# The document header: the first page's first 4,000 characters, the same text that the read view
# public.monitor_first_pages serves (left(body, 4000)) and the web app parses.
HEADER_CHARS = 4000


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


def _pdftotext(data, first_page_only):
    """Text of the PDF on stdin, or an extract_error Extraction. Limits: 25 s, 512 MiB, 12 MiB text."""
    if not data.startswith(b"%PDF-"):
        return None, Extraction("extract_error", detail="Missing PDF signature")
    digest = sha256(data).hexdigest()
    pages = ["-f", "1", "-l", "1"] if first_page_only else []
    with TemporaryFile() as out:
        try:
            result = subprocess.run(
                ["pdftotext", *pages, "-layout", "-enc", "UTF-8", "-", "-"],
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
            return None, Extraction("extract_error", len(data), digest, detail=str(err))
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return [page.strip() for page in pages], Extraction("indexed", len(data), digest)


def extract(data):
    """Every page: for document discovery and historical source analysis (WK lists), never stored
    by the daily collection."""
    pages, result = _pdftotext(data, first_page_only=False)
    if pages is None:
        return result
    result.pages = pages
    if not any(pages):
        result.status = "no_text"
    elif not all(pages):
        result.status = "partial_text"
    return result


def extract_header(data):
    """The document header: the first page's text, at most HEADER_CHARS characters. The status is
    indexed when the first page has text, otherwise no_text."""
    pages, result = _pdftotext(data, first_page_only=True)
    if pages is None:
        return result
    header = pages[0][:HEADER_CHARS] if pages else ""
    result.pages = [header] if header else []
    result.status = "indexed" if header else "no_text"
    return result


# The labelled heading lines of a Council document's first page, as web/lib/present.ts parseHeader
# reads them. Only the subject is used here (see header_subject).
LABEL = re.compile(
    r"^\s{0,3}(From|To|Subject|fra|til|Vedr\.|Vedrørende|No\. prev\. doc\.|No\. Cion doc\.|N° Cion doc\.|"
    r"date of receipt|modtaget|Komm\. dok\. nr\.)\s*:\s*(.*)$",
    re.IGNORECASE,
)
FIELD = {"fra": "from", "til": "to", "vedr": "subject", "vedrørende": "subject"}


def header_subject(text):
    """The subject parseHeader (web/lib/present.ts) finds in a first page, or None.

    The same scan as the web app: the first 120 lines, labelled fields, indented continuation lines,
    and the scan stops at the first blank line after a subject. Used to decide that a Danish copy adds
    nothing to the header the web app shows (it prefers the English copy of the same component).
    """
    fields, current = {}, None
    for raw in (text or "").split("\n")[:120]:
        line = raw.rstrip()
        label = LABEL.match(line)
        if label:
            key = label[1].lower().removesuffix(".")
            current = FIELD.get(key, key)
            fields[current] = label[2].strip()
            continue
        if not line.strip():
            if current == "subject" and fields.get("subject"):
                break
            current = None
            continue
        if current and re.match(r"^\s{6,}\S", line):
            fields[current] = (fields[current] + " " + line.strip()).strip()
            continue
        current = None
    subject = " ".join((fields.get("subject") or "").split())
    return subject or None


FINISHED = {"indexed", "partial_text", "no_text"}
# A Danish copy that is not downloaded because the English copy of the same version and component
# already gives the web app its header (the app shows the English header first, web/lib/documents.ts).
NOT_NEEDED = "not_needed"
ACCEPT = "application/pdf,application/octet-stream,*/*;q=0.1"


def english_copy(key):
    """The key of the English copy of the same version and component as a Danish file, else None."""
    doc, _, rest = key.rpartition("@")
    lang, mark, part = rest.partition("#")
    return f"{doc}@en{mark}{part}" if doc and lang == "da" else None


def english_headers(db):
    """English files whose stored first page has a header subject: {key: sha256 of the file}."""
    return {
        key: digest
        for key, text, digest in db.execute(
            """SELECT p.key,p.text,i.sha256 FROM pages p JOIN indexed i USING(key)
               WHERE p.page=1 AND i.status IN ('indexed','partial_text','no_text') AND p.key LIKE '%@en%'"""
        )
        if header_subject(text)
    }


def index_one(store, client, key, info):
    url = info["url"]
    start = monotonic()
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        # CELLAR answers 406 to "application/pdf" for PDF/A files (application/pdf;type=pdfa2a); the
        # low-priority wildcard is safe because extraction requires the PDF signature. The whole file
        # is downloaded (at most 16 MiB); only its first page is converted and kept.
        data = client.get("pdf", url, ACCEPT, 16 * 1024**2)
        result = extract_header(data)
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

    Header processing: the English copy of a version and component is read first; the web app shows
    its header (web/lib/documents.ts). The Danish copy is downloaded only when the English copy is not
    published, failed, or has no header subject. While the English copy gives the header, the Danish
    copy is recorded as not needed (NOT_NEEDED) and is not downloaded. A Danish copy whose English copy
    is read in the same batch is decided after it, if the batch has room left.
    """
    from .report import case_versions, relations

    if not 0 <= limit <= 48:
        raise ValueError("PDF batch must be between 0 and 48")
    view = store.view()
    previous = {
        r["key"]: r
        for r in store.db.execute(
            """SELECT i.key,i.status,i.detail,a.attempted FROM indexed i LEFT JOIN pdf_attempts a USING(key)"""
        )
    }
    headers = english_headers(store.db)
    retry_before = datetime.fromisoformat(client.batch.observed) - timedelta(days=1)
    groups = defaultdict(deque)
    retries = {}
    skipped = {}
    waiting = []
    releases = files(view)
    rank = {}

    def skip(key, prev):
        """Record a Danish copy as not needed while its English copy gives the header. A copy whose
        text is already stored keeps it."""
        digest = headers[english_copy(key)]
        if not prev or prev["status"] not in FINISHED | {NOT_NEEDED} or (
            prev["status"] == NOT_NEEDED and prev["detail"] != digest
        ):
            skipped[key] = (releases[key]["url"], digest)

    for case in cases:
        versions = case_versions(view, case)
        levels = {r["right"]: r["confidence"] for r in relations(view, "case_document", case)}
        for key, info in sorted(releases.items()):
            doc, lang = info["document"], info["language"]
            if doc not in versions or lang not in ("da", "en") or not info.get("url"):
                continue
            version = versions[doc]
            prev = previous.get(key)
            english = english_copy(key) if lang == "da" else None
            if english and releases.get(english, {}).get("url"):
                if english in headers:
                    skip(key, prev)
                    continue
                if prev and prev["status"] == NOT_NEEDED:
                    prev = None  # The English header it relied on is gone: the Danish copy is needed.
                if english not in previous:
                    if not prev:
                        waiting.append(key)  # Decided after its English copy has been read.
                    continue
            if prev and (
                prev["status"] in FINISHED | {NOT_NEEDED}
                or (prev["attempted"] and datetime.fromisoformat(prev["attempted"]) > retry_before)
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
    cut = False  # The run's time budget ended the batch; unread files stay queued for the next run.
    while rotating and len(done) < limit:
        if deadline.expired():
            cut = True
            break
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
    # Fresh Danish copies whose English copy was read in this batch, decided on its header.
    waiting = [key for key in dict.fromkeys(waiting) if english_copy(key) in done]
    if waiting:
        headers = english_headers(store.db)
        read = {r[0] for r in store.db.execute("SELECT key FROM indexed")}
        for key in waiting:
            if english_copy(key) in headers:
                skip(key, None)
            elif english_copy(key) in read and len(done) < limit:
                if deadline.expired():
                    cut = True
                    break
                index_one(store, client, key, releases[key])
                done.add(key)
    if skipped and (marked := store.skip_copies([(key, *skipped[key]) for key in sorted(skipped)])):
        client.batch.check(
            "pdf", "", NOT_NEEDED, copies=marked,
            reason="Danish copies not downloaded: the English copy of the same version and component gives the header",
        )
    # Fresh files anywhere in the queue take precedence. Retry the oldest attempts first.
    for key in sorted(retries, key=lambda k: (retries[k], k))[: limit - len(done)]:
        if deadline.expired():
            cut = True
            break
        index_one(store, client, key, releases[key])
        done.add(key)
    if cut:
        client.batch.check("pdf", "", "budget", read=len(done), limit=limit, error=deadline.REASON)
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
