"""Poppler reads the PDF on stdin. Only page text reaches the temporary file."""

import resource
import subprocess
from dataclasses import dataclass, field
from hashlib import sha256
from tempfile import TemporaryFile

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


def index(store, client, requested, refresh=False):
    view = store.view()
    for doc in requested:
        for lang in ("da", "en"):
            key = f"{doc}@{lang}"
            info = view["language"].get(key, {})
            url = info.get("url")
            identity = pdf_ref(url) if url else None
            if (
                info.get("access") != "public"
                or not identity
                or (identity[0].key, identity[1]) != (doc, lang)
            ):
                client.batch.check(
                    "pdf",
                    url or "",
                    "skipped",
                    document=doc,
                    language=lang,
                    reason="No attested public PDF for this version/language",
                )
                continue
            previous = store.db.execute("SELECT status,url FROM indexed WHERE key=?", (key,)).fetchone()
            if (
                not refresh
                and previous
                and previous["url"] == url
                and previous["status"] in ("indexed", "partial_text", "no_text")
            ):
                client.batch.check("pdf", url, "already_indexed", document=doc, language=lang)
                continue
            try:
                data = client.get("pdf", url, "application/pdf,application/octet-stream", 16 * 1024**2)
                result = extract(data)
                del data
            except ValueError as err:
                result = Extraction("download_error", detail=str(err))
            store.save_text(key, url, result)
            client.batch.check(
                "pdf",
                url,
                result.status,
                document=doc,
                language=lang,
                pages=len(result.pages),
                bytes=result.size,
                sha256=result.sha256,
                utf8_bytes=sum(len(p.encode()) for p in result.pages),
                error=result.detail,
            )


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
