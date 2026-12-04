"""One transaction per observation batch. Missing observations are never tombstones."""

import json
import sqlite3
from collections import defaultdict

from . import feeds
from .access import ACCESS, RANK, assertion, files, instant, resolve
from .model import LEVELS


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
          CREATE TABLE IF NOT EXISTS access_log (
            kind TEXT, key TEXT, source TEXT, url TEXT, locator TEXT, basis TEXT, observed TEXT,
            access TEXT, file_url TEXT, release TEXT, strong INTEGER,
            PRIMARY KEY(kind,key,source,url,locator,observed,access,file_url));
          CREATE TABLE IF NOT EXISTS relation_reviews (
            relation_key TEXT, observed TEXT, decision TEXT CHECK(decision IN ('approved','rejected','reset')),
            reviewer TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(relation_key,observed));
          CREATE TABLE IF NOT EXISTS pdf_attempts (key TEXT PRIMARY KEY, attempted TEXT, attempts INTEGER);
        """)
        feeds.schema(self.db)
        if self.db.execute("PRAGMA user_version").fetchone()[0] < 1:
            with self.db:
                for row in self.db.execute("SELECT * FROM facts WHERE kind IN ('language','version')"):
                    assertion(
                        self.db,
                        *(
                            row[k]
                            for k in ("kind", "key", "source", "url", "locator", "basis", "observed")
                        ),
                        json.loads(row["data"]),
                    )
                self.clean_index(self.view())
                self.db.execute("PRAGMA user_version=1")

    def review(self, key, decision, reviewer, reason, observed):
        if not reviewer.strip() or not reason.strip() or key not in self.view()["relation"]:
            raise ValueError("Review requires an existing relation, a reviewer and a reason")
        with self.db:
            self.db.execute(
                "INSERT INTO relation_reviews VALUES (?,?,?,?,?)",
                (key, instant(observed), decision, reviewer, reason),
            )

    def clean_index(self, view, before=None):
        current = files(view)
        old = files(before) if before else {}
        for row in self.db.execute("SELECT key,url FROM indexed").fetchall():
            key = row["key"]
            lang = current.get(key, {})
            previous = old.get(key, {})
            if (
                not lang.get("url")
                or lang["url"] != row["url"]
                or (
                    before
                    and (previous.get("release"), previous.get("release_epoch"))
                    != (lang.get("release"), lang.get("release_epoch"))
                )
            ):
                self.db.execute("DELETE FROM pages WHERE key=?", (key,))
                self.db.execute("DELETE FROM indexed WHERE key=?", (key,))
                self.db.execute("DELETE FROM pdf_attempts WHERE key=?", (key,))
        self.release_copies()

    def release_copies(self):
        """A Danish copy recorded as not needed is queued again once the English header it relied on
        (the English file with that SHA-256) is gone."""
        from .pdf import NOT_NEEDED, english_copy

        english = dict(self.db.execute("SELECT key,sha256 FROM indexed WHERE key LIKE '%@en%'").fetchall())
        stale = [
            (key,)
            for key, digest in self.db.execute("SELECT key,detail FROM indexed WHERE status=?", (NOT_NEEDED,))
            if english.get(english_copy(key)) != digest
        ]
        self.db.executemany("DELETE FROM indexed WHERE key=?", stale)
        return len(stale)

    def skip_copies(self, copies):
        """Record Danish copies that are not downloaded because the English copy of the same version
        and component gives the header: [(key, url, english sha256)]. A copy whose text is already
        stored keeps it. Returns the number recorded."""
        from .pdf import NOT_NEEDED

        marked = 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for key, url, digest in copies:
                if self.db.execute("SELECT 1 FROM pages WHERE key=?", (key,)).fetchone():
                    continue
                self.db.execute(
                    "INSERT OR REPLACE INTO indexed VALUES (?,?,?,?,?,?)", (key, NOT_NEEDED, url, "", 0, digest)
                )
                marked += 1
        return marked

    def view(self):
        groups = defaultdict(list)
        for row in self.db.execute("SELECT * FROM facts ORDER BY kind,key,source,url,locator"):
            groups[row["kind"], row["key"]].append((row, json.loads(row["data"])))
        view = {
            k: {}
            for k in (
                "case",
                "version",
                "language",
                "component",
                "meeting",
                "event",
                "relation",
                "milestone",
            )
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
            record["evidence"] = evidence
            view[kind][key] = record
        resolve(self.db, view)
        for row in self.db.execute("SELECT * FROM relation_reviews ORDER BY observed"):
            rel = view["relation"].get(row["relation_key"])
            if rel:
                rel.setdefault("automatic_confidence", rel["confidence"])
                rel["review"] = dict(row)
                rel["confidence"] = (
                    "confirmed" if row["decision"] == "approved" else rel["automatic_confidence"]
                )
        return view

    def apply(self, batch, hook=None):
        """Store the batch in one transaction. `after(db)` writes source state (for example a source's
        task queue) in the same transaction, so facts and queue are published together or not at all."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            before = self.view()
            run = self.db.execute(
                "INSERT INTO runs(observed,checks) VALUES (?,?)", (batch.observed, dump(batch.checks))
            ).lastrowid
            for feed, observed, entries in batch.feed_windows:
                feeds.save(self.db, feed, observed, entries)
                self.db.execute(
                    "INSERT INTO feed_samples VALUES (?,?,?)", (run, feed, instant(observed))
                )
            for index, (kind, key, ev, data) in enumerate(batch.facts):
                old = self.db.execute(
                    """SELECT data,observed FROM facts
                    WHERE kind=? AND key=? AND source=? AND url=? AND locator=?""",
                    (kind, key, ev.source, ev.url, ev.locator),
                ).fetchone()
                observed = instant(batch.fact_times.get(index) or batch.captured.get(ev.url, batch.observed))
                assertion(self.db, kind, key, ev.source, ev.url, ev.locator, ev.basis, observed, data)
                if old and instant(old["observed"]) > observed:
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
            self.clean_index(after, before)
            if hook:
                hook(self.db)
        return run, changes

    def save_text(self, key, url, result, release="full", observed=None, epoch=None):
        from .model import utcnow

        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = files(self.view()).get(key, {})
            if (
                current.get("release") != release
                or current.get("url") != url
                or (epoch is not None and epoch != current.get("release_epoch"))
            ):
                return
            self.db.execute(
                """INSERT INTO pdf_attempts VALUES (?,?,1) ON CONFLICT(key) DO UPDATE
                            SET attempted=excluded.attempted, attempts=attempts+1""",
                (key, instant(observed or utcnow())),
            )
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
        if previous:
            # Agenda headings and agenda document versions that a source adds to a known meeting.
            for field in ("agenda", "agenda_versions"):
                before = set(previous.get(field) or [])
                for item in sorted(set(meeting.get(field) or []) - before):
                    changes.append(("new_agenda_item", key, field, item))
    for key, rel in new["relation"].items():
        previous = old["relation"].get(key, {})
        if rel["relation"] == "meeting_document":
            if previous.get("confidence") != rel["confidence"]:
                changes.append(
                    ("meeting_document_link", key, previous.get("confidence"), rel["confidence"])
                )
        elif rel["relation"] == "case_document" and rel["right"] in old["version"]:
            # A known version newly linked to a case, or a link that became confirmed.
            if not previous or (
                rel["confidence"] == "confirmed" and previous.get("confidence") != "confirmed"
            ):
                changes.append(
                    ("case_document_link", key, previous.get("confidence"), rel["confidence"])
                )
    return changes
