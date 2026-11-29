"""One transaction per observation batch. Missing observations are never tombstones."""

import json
import sqlite3
from collections import defaultdict

from .model import LEVELS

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


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS facts (
            kind TEXT, key TEXT, source TEXT, url TEXT, locator TEXT, basis TEXT,
            observed TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(kind,key,source,url,locator));
          CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, observed TEXT, checks TEXT);
          CREATE TABLE IF NOT EXISTS changes (run INTEGER, type TEXT, key TEXT, old TEXT, new TEXT);
          CREATE TABLE IF NOT EXISTS indexed (
            key TEXT PRIMARY KEY, status TEXT, url TEXT, sha256 TEXT, bytes INTEGER, detail TEXT);
          CREATE TABLE IF NOT EXISTS pages (
            key TEXT, page INTEGER, text TEXT, PRIMARY KEY(key,page));
        """)

    def view(self):
        groups = defaultdict(list)
        for row in self.db.execute("SELECT * FROM facts ORDER BY kind,key,source,url,locator"):
            groups[row["kind"], row["key"]].append((row, json.loads(row["data"])))
        view = {
            k: {} for k in ("case", "version", "language", "meeting", "event", "relation", "milestone")
        }
        for (kind, key), facts in groups.items():
            # Source priority, then observation time. For ties prefer explicit restrictions.
            facts.sort(
                key=lambda f: (
                    RANK.get(f[0]["source"], 0),
                    f[0]["observed"],
                    ACCESS.get(f[1].get("access"), 0),
                )
            )
            record = {}
            evidence = []
            for row, values in facts:
                record.update({k: v for k, v in values.items() if v not in (None, "", "unknown")})
                evidence.append({k: row[k] for k in ("source", "url", "locator", "basis", "observed")})
            if kind in ("language", "version"):
                record.setdefault("access", "unknown")
            if kind == "relation":
                record["confidence"] = max((v["confidence"] for _, v in facts), key=LEVELS.get)
            if kind == "meeting":
                dated = [
                    (r["observed"], RANK.get(r["source"], 0), v["date"])
                    for r, v in facts
                    if v.get("date")
                ]
                if dated:
                    record["date"] = max(dated)[2]
            if (
                kind in ("version", "language")
                and len({v["access"] for _, v in facts if v.get("access")}) > 1
            ):
                record["access_observations"] = [
                    {
                        "source": r["source"],
                        "url": r["url"],
                        "access": v["access"],
                        "observed": r["observed"],
                    }
                    for r, v in facts
                    if v.get("access")
                ]
            record["evidence"] = evidence
            view[kind][key] = record
        for lang in view["language"].values():
            doc = view["version"][lang["document"]]
            if doc["access"] in ("partial", "not_public"):
                lang["access"] = doc["access"]
            if lang["access"] != "public":
                lang.pop("url", None)
        return view

    def apply(self, batch):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            before = self.view()
            run = self.db.execute(
                "INSERT INTO runs(observed,checks) VALUES (?,?)", (batch.observed, dump(batch.checks))
            ).lastrowid
            for kind, key, ev, data in batch.facts:
                old = self.db.execute(
                    """SELECT data,observed FROM facts
                    WHERE kind=? AND key=? AND source=? AND url=? AND locator=?""",
                    (kind, key, ev.source, ev.url, ev.locator),
                ).fetchone()
                observed = batch.captured.get(ev.url, batch.observed)
                if old and old["observed"] > observed:
                    continue
                values = json.loads(old["data"]) if old else {}
                values.update({k: v for k, v in data.items() if v not in (None, "", "unknown")})
                self.db.execute(
                    "INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?,?,?,?)",
                    (kind, key, ev.source, ev.url, ev.locator, ev.basis, observed, dump(values)),
                )
            after = self.view()
            changes = diff(before, after) if any(before.values()) else []
            self.db.executemany(
                "INSERT INTO changes VALUES (?,?,?,?,?)",
                [(run, t, k, dump(a), dump(b)) for t, k, a, b in changes],
            )
            for row in self.db.execute("SELECT key FROM indexed").fetchall():
                if after["language"].get(row["key"], {}).get("access") != "public":
                    self.db.execute("DELETE FROM pages WHERE key=?", (row["key"],))
                    self.db.execute("DELETE FROM indexed WHERE key=?", (row["key"],))
        return run, changes

    def save_text(self, key, url, result):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.view()["language"].get(key, {})
            if current.get("access") != "public" or current.get("url") != url:
                return
            if result.status in ("download_error", "extract_error"):
                old = self.db.execute("SELECT sha256,bytes FROM indexed WHERE key=?", (key,)).fetchone()
                if old:
                    self.db.execute(
                        "UPDATE indexed SET status=?,detail=? WHERE key=?",
                        (result.status, result.detail, key),
                    )
                    return
            self.db.execute(
                "INSERT OR REPLACE INTO indexed VALUES (?,?,?,?,?,?)",
                (key, result.status, url, result.sha256, result.size, result.detail),
            )
            # Preserve a previously readable index across transient transport failures.
            if result.status not in ("download_error", "extract_error"):
                self.db.execute("DELETE FROM pages WHERE key=?", (key,))
                self.db.executemany(
                    "INSERT INTO pages VALUES (?,?,?)",
                    [(key, n, text) for n, text in enumerate(result.pages, 1)],
                )


def diff(old, new):
    changes = []
    old_bases = {d["base"] for d in old["version"].values()}
    bases = {d["base"] for d in new["version"].values()}
    for base in sorted(bases - old_bases):
        changes.append(("new_document", base, None, base))
    for key, doc in new["version"].items():
        if key not in old["version"]:
            if doc["base"] in old_bases or doc["version"] not in ("INIT", "FINAL", "UNSPECIFIED"):
                tokens = doc["version"].split()
                kind = {"ADD": "new_addendum", "COR": "new_corrigendum", "REV": "new_revision"}.get(
                    tokens[-2] if len(tokens) >= 2 else "", "new_version"
                )
                changes.append((kind, key, None, doc["version"]))
        elif old["version"][key]["access"] != doc["access"]:
            changes.append(("access_changed", key, old["version"][key]["access"], doc["access"]))
    for key, lang in new["language"].items():
        if key not in old["language"]:
            changes.append(("new_language", key, None, lang["language"]))
        elif old["language"][key]["access"] != lang["access"]:
            changes.append(
                ("language_access_changed", key, old["language"][key]["access"], lang["access"])
            )
    for key, meeting in new["meeting"].items():
        previous = old["meeting"].get(key)
        if not previous:
            changes.append(("new_meeting", key, None, meeting.get("date")))
        else:
            for field, kind in (("date", "meeting_moved"), ("status", "meeting_status_changed")):
                if previous.get(field) != meeting.get(field):
                    if field == "status" and meeting.get(field) == "cancelled":
                        kind = "meeting_cancelled"
                    changes.append((kind, key, previous.get(field), meeting.get(field)))
    for key, rel in new["relation"].items():
        if rel["relation"] == "meeting_document":
            previous = old["relation"].get(key, {})
            if previous.get("confidence") != rel["confidence"]:
                changes.append(
                    ("meeting_document_link", key, previous.get("confidence"), rel["confidence"])
                )
    return changes
