"""Keep dated disclosure assertions separate from descriptive metadata and transport results."""

import re
from collections import defaultdict
from datetime import UTC, datetime

from .model import RSS_DOCUMENT_BASIS, pdf_ref

RANK = {
    "cellar": 20,
    "tracker": 30,
    "calendar": 35,
    "rss": 40,
    "meeting": 50,
    "eurlex": 55,
    "register": 60,
}
ACCESS = {"unknown": 0, "public": 1, "partial": 2, "not_public": 3}
CELLAR_ITEM = re.compile(
    r"https://publications\.europa\.eu/resource/cellar/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}"
    r"-[0-9a-f]{12}\.\d{4}\.\d{2}/DOC_\d+"
)


def instant(value):
    dt = datetime.fromisoformat(value)
    if not dt.tzinfo:
        raise ValueError("Observation needs a timezone")
    return dt.astimezone(UTC).isoformat(timespec="microseconds")


def assertion(db, kind, key, source, url, locator, basis, observed, data):
    status = data.get("access")
    if kind not in ("version", "language") or status not in ("public", "partial", "not_public"):
        return
    link = data.get("url", "")
    release = ""
    if kind == "language":
        identity = pdf_ref(link, document_feed=bool(data.get('rss_channel')))
        council = identity and f"{identity[0].key}@{identity[1]}" == key
        cellar = (
            source == "cellar"
            and CELLAR_ITEM.fullmatch(link)
            and link.rpartition("/")[0] == data.get("manifestation", "").replace("http:", "https:", 1)
        )
        if council or cellar:
            if status == "public":
                release = "full"
            elif status == "partial" and data.get("published_partial"):
                release = "partial"
    # A verified Council release or explicit Council disclosure can supersede an older register.
    # A catalogue item or an unsupported public claim cannot lift an official restriction.
    strong = source == "register" or (
        source in ("rss", "meeting") and (status != "public" or release or data.get("listed_pdf"))
    )
    db.execute(
        """INSERT OR IGNORE INTO access_log
        (kind,key,source,url,locator,basis,observed,access,file_url,release,strong)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            kind,
            key,
            source,
            url,
            locator,
            basis,
            instant(observed),
            status,
            link if release else "",
            release,
            int(bool(strong)),
        ),
    )


def priority(row):
    return (
        row["strong"],
        row["observed"],
        RANK.get(row["source"], 0),
        ACCESS[row["access"]],
        row["file_url"],
        row["url"],
        row["locator"],
    )


def announcements(rows):
    # A GUID still present in the rolling feed is the same announcement. Its repeated
    # appearance does not re-announce publication after a subsequent register withdrawal.
    previous_rss = {}
    seen_signatures = set()
    for r in sorted(rows, key=lambda r: (r["observed"], priority(r))):
        if r["source"] == "rss":
            origin = (r["url"], r["locator"])
            signature = (r["access"], r["file_url"], r["release"])
            repeated = previous_rss.get(origin) == signature
            mirrored = (r.get("basis") == RSS_DOCUMENT_BASIS
                        and origin not in previous_rss and (r["locator"], signature) in seen_signatures)
            previous_rss[origin] = signature
            seen_signatures.add((r["locator"], signature))
            if repeated or mirrored:
                continue
        yield r


def state(rows):
    """Resolve a chronological series, retaining the start of the current disclosure period."""
    winner = None
    epoch = ""
    for r in announcements(rows):
        if winner and priority(r) <= priority(winner):
            continue
        if winner and winner["access"] != r["access"]:
            epoch = r["observed"]
        winner = r
    return winner, epoch


def describe(record, winner, rows):
    record.pop("url", None)
    record["access"] = winner["access"] if winner else "unknown"
    if winner:
        record["access_evidence"] = winner
    if len({r["access"] for r in rows}) > 1:
        record["access_observations"] = rows


def resolve(db, view):
    logs = defaultdict(list)
    for row in db.execute("SELECT * FROM access_log ORDER BY observed,source,url,locator,access"):
        logs[row["kind"], row["key"]].append(dict(row))
    # Older adapters recorded the exact URL on the language row of the same observation.
    # Pair it with the explicit version claim without promoting a bare public label.
    published = {
        (r["key"].rsplit("@", 1)[0], r["source"], r["url"], r["locator"], r["observed"])
        for (kind, _), rows in logs.items()
        if kind == "language"
        for r in rows
        if r["release"] == "full" and r["strong"]
    }
    for (kind, key), rows in logs.items():
        if kind == "version":
            for r in rows:
                if (
                    r["access"] == "public"
                    and (key, r["source"], r["url"], r["locator"], r["observed"]) in published
                ):
                    r["strong"] = 1
    parents = {}
    for key, record in view["version"].items():
        rows = logs["version", key]
        winner, epoch = state(rows)
        parents[key] = (winner, epoch)
        describe(record, winner, rows)
    for key, record in view["language"].items():
        rows = logs["language", key]
        doc = record["document"]
        parent, since = parents[doc]
        # Only language evidence from the current version disclosure period can attest a file.
        current = [r for r in announcements(rows) if r["observed"] >= since]
        winner, own_epoch = state(current)
        if parent and (
            parent["access"] == "not_public"
            or (parent["access"] == "partial" and (not winner or winner["access"] != "not_public"))
        ):
            winner = parent
        describe(record, winner, rows + logs["version", doc])
        if not winner or winner["access"] == "not_public":
            continue
        eligible = [
            r
            for r in current
            if r["release"] and r["access"] == winner["access"] and r["observed"] >= own_epoch
        ]
        link, _ = state(eligible)
        if link:
            record.update(
                url=link["file_url"], release=link["release"], release_epoch=max(since, own_epoch)
            )


def files(view):
    """A manifestation may contain several independently downloadable files, each with page 1."""
    result = dict(view["language"])
    for key, part in view["component"].items():
        parent = result.get(part["parent"], {})
        url = part.get("url", "")
        manifest = parent.get("url", "").rpartition("/")[0]
        if (
            parent.get("release") == "full"
            and CELLAR_ITEM.fullmatch(url)
            and url.rpartition("/")[0] == manifest
            and any(e["source"] == "cellar" for e in part["evidence"])
        ):
            result[key] = {
                **part,
                "access": "public",
                "release": "full",
                "release_epoch": parent["release_epoch"],
            }
    return result
