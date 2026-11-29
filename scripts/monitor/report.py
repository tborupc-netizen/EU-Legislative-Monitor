from collections import Counter, defaultdict
from datetime import date

from .access import files


def relations(view, kind, left=None):
    return [
        r
        for r in view["relation"].values()
        if r.get("review", {}).get("decision") != "rejected"
        and r["relation"] == kind
        and (left is None or r["left"] == left)
    ]


def case_versions(view, case):
    return {r["right"]: view["version"][r["right"]] for r in relations(view, "case_document", case)}


def coverage(view, case, today=None):
    today = (today or date.today()).isoformat()
    versions = case_versions(view, case)
    bases = {d["base"] for d in versions.values()}
    meetings = {r["right"]: r["confidence"] for r in relations(view, "case_meeting", case)}
    meeting_links = [
        r
        for r in relations(view, "meeting_document")
        if r["left"] in meetings and r["right"] in versions
    ]
    linked = {versions[r["right"]]["base"] for r in meeting_links if r["confidence"] == "confirmed"}
    any_link = {versions[r["right"]]["base"] for r in meeting_links}
    sources = defaultdict(set)
    for v in versions.values():
        sources[v["base"]].update(e["source"] for e in v["evidence"])
    exclusive = defaultdict(list)
    for base, origins in sources.items():
        if len(origins) == 1:
            exclusive[next(iter(origins))].append(base)
    langs = [v for v in view["language"].values() if v["document"] in versions]
    return {
        "case": case,
        "bases": len(bases),
        "versions": len(versions),
        "version_access": dict(Counter(d["access"] for d in versions.values())),
        "base_access": {
            status: len({d["base"] for d in versions.values() if d["access"] == status})
            for status in ("public", "partial", "not_public", "unknown")
        },
        "languages": dict(Counter(v["language"] for v in langs if v["language"] in ("da", "en"))),
        "public_pdf_languages": dict(
            Counter(v["language"] for v in langs if v.get("url") and v["language"] in ("da", "en"))
        ),
        "meetings": dict(
            Counter(
                "cancelled"
                if view["meeting"][k].get("status") == "cancelled"
                else "past"
                if view["meeting"][k]["date"] < today
                else "upcoming_or_today"
                for k in meetings
            )
        ),
        "case_meeting_confidence": dict(Counter(meetings.values())),
        "confirmed_meeting_bases": len(linked),
        "no_meeting_bases": len(bases - any_link),
        "probable_only_meeting_bases": len(any_link - linked),
        "timelines": sum(1 for e in view["event"].values() if e["case"] == case),
        "source_bases": {
            s: sum(s in v for v in sources.values()) for s in sorted(set().union(*sources.values()))
        },
        "exclusive_bases": {s: sorted(items) for s, items in exclusive.items()},
    }


def search(store, case, query):
    view = store.view()
    versions = case_versions(view, case)
    db = store.db
    db.execute("DROP TABLE IF EXISTS temp.search_index")
    db.execute(
        "CREATE VIRTUAL TABLE temp.search_index USING fts5(doc UNINDEXED, lang UNINDEXED, page UNINDEXED, text, part UNINDEXED)"
    )
    for key, doc in versions.items():
        fields = [
            key,
            doc.get("title", ""),
            doc.get("category", ""),
            doc.get("date", ""),
            doc["access"],
            *doc.get("fields", {}).values(),
        ]
        db.execute(
            "INSERT INTO search_index VALUES (?,?,?,?,?)", (key, "", None, " ".join(fields), None)
        )
    for key, lang in files(view).items():
        doc = lang["document"]
        if doc not in versions or lang["language"] not in ("en", "da"):
            continue
        if lang.get("title"):
            db.execute(
                "INSERT INTO search_index VALUES (?,?,?,?,?)",
                (doc, lang["language"], None, lang["title"], None),
            )
        if lang.get("url"):
            db.executemany(
                "INSERT INTO search_index VALUES (?,?,?,?,?)",
                (
                    (
                        doc,
                        lang["language"],
                        row["page"],
                        row["text"],
                        lang.get("part") or (lang.get("url", "").rsplit("/", 1)[-1]),
                    )
                    for row in db.execute("SELECT page,text FROM pages WHERE key=?", (key,))
                ),
            )
    result = defaultdict(list)
    for row in db.execute(
        """SELECT doc,lang,page,part,snippet(search_index,3,'[',']',' … ',14) AS excerpt
        FROM search_index WHERE search_index MATCH ? ORDER BY doc,lang,page""",
        (query,),
    ):
        result[versions[row["doc"]]["base"]].append(dict(row))
    db.commit()
    return dict(result)


def sample(store, case, selected, limit=4):
    view = store.view()
    versions = case_versions(view, case)

    def summary(record):
        # Keep the portable example small while retaining verifiable evidence.
        sources = {}
        for ev in record.get("evidence", []):
            sources.setdefault(ev["source"], ev)
        return {**record, "evidence": list(sources.values())}

    docs, meeting_ids = {}, set()
    selected = list(dict.fromkeys(selected))
    for key in selected or sorted(versions)[:limit]:
        doc = versions[key]
        links = [summary(r) for r in relations(view, "meeting_document") if r["right"] == key]
        meeting_ids.update(link["left"] for link in links)
        langs = {}
        for lang in ("da", "en"):
            lk = f"{key}@{lang}"
            if lk not in view["language"]:
                continue
            langs[lang] = summary(view["language"][lk])
            idx = store.db.execute(
                "SELECT status,bytes,sha256 FROM indexed WHERE key=?", (lk,)
            ).fetchone()
            if idx and langs[lang].get("url"):
                page = store.db.execute(
                    "SELECT page,substr(text,1,180) AS excerpt FROM pages "
                    "WHERE key=? AND trim(text)!='' ORDER BY page LIMIT 1",
                    (lk,),
                ).fetchone()
                langs[lang]["index"] = {**dict(idx), "sample": dict(page) if page else None}
        docs.setdefault(doc["base"], {})[doc["version"]] = {
            **summary(doc),
            "languages": langs,
            "case_links": [summary(r) for r in relations(view, "case_document") if r["right"] == key],
            "meeting_links": links,
        }
    meetings = {
        k: {f: v for f, v in summary(view["meeting"][k]).items() if f != "register_references"}
        for k in sorted(meeting_ids)
    }
    for key, meeting in meetings.items():
        meeting["case_links"] = [
            summary(r) for r in relations(view, "case_meeting", case) if r["right"] == key
        ]
    return {
        "attribution": "© European Union. Selected, normalized source metadata and short page excerpts.",
        "case": {case: summary(view["case"][case])},
        "documents": docs,
        "meetings": meetings,
    }
