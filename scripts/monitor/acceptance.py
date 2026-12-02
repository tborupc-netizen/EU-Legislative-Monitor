"""Phase 6E/7A acceptance measurement: references, end-to-end collection and comparison.

Commands (run from the repository root; private directories must be outside the repository):

  references  Build the dated reference lists from sources outside the collection algorithm: the
              Council's public WK lists (read in memory, reviewed with a stated rule), the Legislative
              Observatory, earlier documented register and meeting-page finds, and Council documents
              cited in the public text of a case's own documents.
  pipeline    Run the production pipeline end to end in a disposable local PostgreSQL database: recover
              the frozen production checkpoint, follow the three existing cases and request the new
              cases through the user flow, load a fixed RSS snapshot, and repeat production runs with a
              cached Austrian EU database snapshot until its queue is complete or the run limit is met.
  compare     Measure production, phase 6C/6D (old adapter on the same snapshots) and phase 6E per
              case, recall against the frozen references, meeting blocks before and after, and write
              JSON and CSV reports.

Nothing here writes to a production database: the pipeline refuses any host other than localhost.
PDFs are never stored; WK lists are read into memory and only their rows are kept.
"""

import argparse
import csv
import hashlib
import html
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import uuid
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from .http import Client
from .model import LEVELS, Batch, reference, utcnow
from .report import case_versions, relations

ROOT = Path(__file__).resolve().parents[2]
PRIMARY, AI, CUSTOMS, DATA_ACT, ECF = (
    "2026/0265(COD)", "2021/0106(COD)", "2023/0156(COD)", "2022/0047(COD)", "2025/0555(COD)")
EXISTING = (PRIMARY, AI, CUSTOMS)
NEW = (ECF, DATA_ACT)
CASES = EXISTING + NEW
OLD_COMMIT = "d22bdd24a6252e568cf06023e0d0f04c52c364ea"  # main before phase 6E (phase 6D adapter)
WK_LIST = "https://data.consilium.europa.eu/doc/document/{}/en/pdf"
OEIL = "https://oeil.europarl.europa.eu/oeil/en/procedure-file?reference={}"
TELECOM_LISTS = ["ST-7921-2021-INIT", "ST-11378-2021-INIT", "ST-6172-2022-INIT", "ST-5530-2023-INIT",
                 "ST-5635-2023-INIT", "ST-5446-2024-INIT", "ST-6555-2024-INIT"]
CUSTOMS_LISTS = ["ST-11462-2023-INIT"]

# Documented earlier finds (dated, with their source) for the public procurement case. These come
# from the dated register lookups of 29 November 2026 (phase 1/6B), the meeting page of the Council
# of 3 December and EU Law Tracker, and the phase 6E task's list of regression documents.
PRIMARY_DOCUMENTED = [
    ("CM 4828/2026", None, "register 2026-11-29 (phase 1, docs/phase-1-report.md)", "Register case search: register-only base document"),
    ("ST 15211/2026", None, "register 2026-11-29 (phase 1)", "Register case search: register-only base document"),
    ("ST 15694/2026", None, "register 2026-11-29 (phase 1)", "Register case search: register-only base document"),
    ("WK 15018/2026", None, "register 2026-11-29 (phase 1)", "Register search: register-only base document"),
    ("WK 15445/2026", None, "register 2026-11-29 (phase 1)", "Register search: register-only base document"),
    ("WK 16163/2026", None, "register 2026-11-29 (phase 1)", "Register case search: register-only base document"),
    ("WK 18045/2026", "WK 18045/2026 INIT", "register 2026-11-29 (docs/data-sources.md)", "Title search, explicitly not public"),
    ("WK 18045/2026", "WK 18045/2026 ADD 1", "register 2026-11-29 (docs/data-sources.md)", "Title search, explicitly not public"),
    ("WK 16561/2026", "WK 16561/2026 INIT", "register 2026-11-29 (docs/data-sources.md)", "Register case search"),
    ("WK 16561/2026", "WK 16561/2026 REV 1", "register 2026-11-29 (docs/data-sources.md)", "Register case search"),
    ("WK 15255/2026", "WK 15255/2026 INIT", "register 2026-11-29 (docs/data-sources.md)", "Register case search"),
    ("WK 17660/2026", "WK 17660/2026 INIT", "register 2026-11-29 (docs/data-sources.md)", "Register case search"),
    ("CM 4835/2026", "CM 4835/2026 REV 1", "register and meeting page 2026-11-29 (examples/phase-1.json)", "Agenda of a case meeting"),
    ("CM 4835/2026", "CM 4835/2026 REV 2", "register and meeting page 2026-11-29 (examples/phase-1.json)", "Agenda of a case meeting"),
    ("CM 4853/2026", None, "Council meeting page 2026-12-03 (docs/data-sources.md)", "Agenda of the Competitiveness Council with the case on the agenda"),
    ("CM 4853/2026", "CM 4853/2026 REV 1", "Council meeting page 2026-12-03 (docs/data-sources.md)", "Agenda version linked on the meeting page"),
    ("ST 12969/2026", "ST 12969/2026 INIT", "register 2026-11-29 and meeting page", "Council transmission of the Commission proposal"),
    ("ST 12969/2026", "ST 12969/2026 ADD 1", "register 2026-11-29 (docs/data-sources.md)", "Annex of the Commission proposal"),
    ("ST 12969/2026", "ST 12969/2026 ADD 4", "register 2026-11-29 (examples/phase-1.json)", "Annex of the Commission proposal"),
    ("CM 4104/2026", "CM 4104/2026 INIT", "EU Law Tracker 2026-11-29 (docs/data-sources.md)", "Agenda of the working party on 17-18 September"),
]
# Phase 1B: AI Council documents that only CELLAR knew (docs/phase-6b-report.md).
AI_DOCUMENTED = [(f"ST {n}", None, "CELLAR, phase 1B (docs/phase-6b-report.md)", "Council document linked to the procedure in CELLAR")
                 for n in ("8115/2021", "9661/2021", "9797/2021", "11205/2021", "11217/2021", "12778/2021",
                           "8364/2022", "15698/2022", "7536/2024", "10199/2024")]
OEIL_DOCUMENTED = {
    AI: [("PE-CONS 24/2024", None)],
    DATA_ACT: [("PE-CONS 49/2023", None)],
    CUSTOMS: [("PE-CONS 62/2026", None), ("ST 8190/2026", "ST 8190/2026 REV 2")],
}
# The stated review rule for WK-list rows: the row's own cell names the act by its official short title
# or common abbreviation, and the row is not about a different process.
REVIEW = {
    AI: (re.compile(r"(?<!\w)(artificial intelligence act|ai act)(?!\w)", re.I),
         re.compile(r"trade and technology council", re.I)),
    DATA_ACT: (re.compile(r"(?<!\w)(data act|harmonised rules on fair access to and use of data)(?!\w)", re.I), None),
}
CITATION = re.compile(r"\b(?:doc(?:ument)?s?\.?\s*(?:ST\s*)?|ST\s+)(\d{3,5})/(?:(\d)/)?(\d{2})(?:\s+(REV|ADD|COR)\s*(\d+))?", re.I)


def base_of(key):
    return " ".join(key.split()[:2])


# --- References -----------------------------------------------------------------------------------


def read_wk_lists(client, keys):
    from .sources.wk_lists import parse_words, words_of

    out = {}
    for key in keys:
        url = WK_LIST.format(key)
        for attempt in range(3):
            try:
                data = client.get("pdf", url, "application/pdf,application/octet-stream", 16 * 1024**2)
                break
            except ValueError:
                if attempt == 2:
                    raise
        digest = hashlib.sha256(data).hexdigest()
        try:
            parsed = parse_words(words_of(data))
        finally:
            del data
        out[key] = (url, digest, parsed)
    return out


def fetch_page(url):
    """A public reference page outside the collector's source list (measurement only)."""
    from urllib.request import Request, urlopen

    req = Request(url, headers={"User-Agent": "EU-Legislative-Monitor/0.1 (acceptance measurement)"})
    with urlopen(req, timeout=40) as res:  # noqa: S310 - fixed HTTPS reference page
        return res.read(5_000_000).decode("utf-8", "replace")


def oeil_references(case):
    url = OEIL.format(case)
    text = html.unescape(fetch_page(url))
    found = []
    for m in re.finditer(r"\b(\d{5})/(?:(\d)/)?(\d{4})\b", text):
        number, rev, year = int(m[1]), m[2], int(m[3])
        context = re.sub(r"<[^>]+>", " ", text[max(0, m.start() - 300): m.end() + 10])
        series = "PE-CONS" if "/LEX" in text[m.end(): m.end() + 5] else "ST"
        version = f"REV {rev}" if rev else None
        found.append((f"{series} {number}/{year}", f"{series} {number}/{year} {version}" if version else None,
                      " ".join(context.split())[-160:]))
    return url, found


def text_citations(checkpoint, case, confirmed_from=None):
    """Council documents cited in the public text of the case's confirmed Council documents.

    `confirmed_from` (a checkpoint) chooses the cited-in documents, `checkpoint` provides their text:
    the documents are those confirmed before phase 6E, so the selection does not depend on 6E.
    """
    from scripts.backend.importer import snapshot

    out = {}
    if confirmed_from:
        with snapshot(confirmed_from) as (store, _):
            view = store.view()
            confirmed = {r["right"] for r in relations(view, "case_document", case) if r["confidence"] == "confirmed"}
    with snapshot(checkpoint) as (store, _):
        if not confirmed_from:
            view = store.view()
            confirmed = {r["right"] for r in relations(view, "case_document", case) if r["confidence"] == "confirmed"}
        pages = defaultdict(list)
        for key, page, text in store.db.execute("SELECT key,page,text FROM pages"):
            doc = key.rsplit("@", 1)[0]
            if doc in confirmed and doc.split()[0] in ("ST", "CM", "PE-CONS"):
                pages[doc].append((page, text))
    year0 = int(case[:4])
    for doc, items in pages.items():
        for page, text in items:
            for m in CITATION.finditer(text or ""):
                number, rev, yy = int(m[1]), m[2], int(m[3])
                year = 2000 + yy
                if year < year0 or year > datetime.now(UTC).year:
                    continue
                version = f"REV {rev}" if rev else (f"{m[4].upper()} {m[5]}" if m[4] else None)
                key = f"ST {number}/{year}"
                if base_of(doc) == key:
                    continue
                context = " ".join((text[max(0, m.start() - 120): m.end() + 40]).split())
                out.setdefault((key, f"{key} {version}" if version else None),
                               {"cited_in": f"{doc} p.{page}", "context": context})
    return out


def build_references(output, checkpoint, folder=None):
    batch = Batch()
    client = Client(batch, interval=2)
    refs = []

    def add(case, base, version, source, basis, relevance="verified", **extra):
        refs.append({"case": case, "base": base, "version": version, "source": source, "basis": basis,
                     "relevance": relevance, **extra})

    for case, items in ((PRIMARY, PRIMARY_DOCUMENTED), (AI, AI_DOCUMENTED)):
        for base, version, source, basis in items:
            add(case, base, version, source, basis)
    lists = read_wk_lists(client, TELECOM_LISTS + CUSTOMS_LISTS)
    list_meta = {}
    for key, (url, digest, parsed) in lists.items():
        list_meta[key] = {"url": url, "pdf_sha256": digest, "rows": len(parsed.rows), "layout": parsed.layout,
                          "unparsed": parsed.unparsed, "title": parsed.title}
        for case, (pattern, exclude) in REVIEW.items():
            for row in parsed.rows:
                if row.ref.year < int(case[:4]) or not pattern.search(row.subject):
                    continue
                relevance = "irrelevant" if exclude and exclude.search(row.subject) else "verified"
                add(case, row.ref.base, row.ref.key, f"Council WK list {key} ({url})",
                    "Row subject names the act (review rule in acceptance.REVIEW)", relevance,
                    created=row.created, subject=row.subject[:300], parse_method=row.method)
    for case in CASES:
        try:
            url, found = oeil_references(case)
        except (ValueError, OSError) as error:
            add(case, None, None, OEIL.format(case), f"Legislative Observatory not readable: {error}", "unverifiable")
            continue
        for base, version, context in found:
            add(case, base, version, f"Legislative Observatory ({url})", "Council document on the procedure page",
                context=context)
    for case in CASES:
        for (base, version), info in text_citations(checkpoint, case).items():
            add(case, base, version, f"Public text of {info['cited_in']} (frozen checkpoint)",
                "Council document cited in a confirmed case document", "cited", context=info["context"][:240])
    # One entry per case, base and version: the strongest relevance and every source are kept.
    merged = {}
    rank = {"verified": 3, "cited": 2, "irrelevant": 1, "unverifiable": 0}
    for r in refs:
        key = (r["case"], r["base"], r["version"])
        m = merged.setdefault(key, {**r, "sources": []})
        m["sources"].append(r["source"])
        if rank[r["relevance"]] > rank[m["relevance"]]:
            m["relevance"] = r["relevance"]
    data = {
        "frozen_at": utcnow(),
        "method": ("Independent of the phase 6E collection algorithm: official WK lists reviewed with a stated "
                   "rule, Legislative Observatory, earlier dated register/meeting-page/CELLAR finds and Council "
                   "documents cited in public case texts. Version-level entries have a version; base-level ones not."),
        "wk_lists": list_meta,
        "references": sorted(merged.values(), key=lambda r: (r["case"], r["base"] or "", r["version"] or "")),
    }
    Path(output).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return data


def build_citations(output, frozen, final):
    """A second, separately dated reference list: Council documents cited in the public text of the
    documents confirmed in the frozen checkpoint. The texts were extracted during the 6E acceptance
    run (the frozen checkpoint only had the proposals' texts); the selection is the frozen one."""
    refs = []
    texts = {}
    for case in CASES:
        found = text_citations(final, case, confirmed_from=frozen)
        for (base, version), info in sorted(found.items(), key=lambda x: (x[0][0], x[0][1] or "")):
            texts.setdefault(case, set()).add(info["cited_in"].rsplit(" p.", 1)[0])
            refs.append({"case": case, "base": base, "version": version, "relevance": "cited",
                         "source": f"Public text of {info['cited_in']}",
                         "sources": [f"Public text of {info['cited_in']}"],
                         "basis": "Council document cited in a document confirmed before phase 6E",
                         "context": info["context"][:240]})
    data = {
        "frozen_at": utcnow(),
        "method": ("Documents confirmed for the case in the frozen production checkpoint (1 December 2026 "
                   "11:28 UTC) whose public DA/EN text was extracted during the phase 6E acceptance run. Every "
                   "ST number cited in that text (pattern acceptance.CITATION) from the procedure year on is "
                   "a reference. Citations are not checked for relevance; they are reported separately "
                   "from the verified list."),
        "cited_in": {c: sorted(v) for c, v in texts.items()},
        "references": refs,
    }
    Path(output).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return data


# --- Pipeline -------------------------------------------------------------------------------------


def _local(url):
    host = urlsplit(url).hostname
    if host not in ("localhost", "127.0.0.1"):
        raise SystemExit("The acceptance pipeline only runs against a disposable local database")
    return url


def patch_at_cache(cache):
    """The Austrian adapter reads through the private response cache: same snapshot for every run."""
    from .at_audit import CachingClient
    from .sources import parlament_at

    real = Client

    def factory(batch, interval=4.0):
        return CachingClient(real(batch, interval=interval), cache)

    parlament_at.Client = factory


def load_rss(conn, folder):
    from scripts.backend.rss_inbox import save_window
    from .sources.document_feeds import parse

    meta = json.loads((Path(folder) / "meta.json").read_text())
    loaded = {}
    for channel, info in meta.items():
        if "file" not in info:
            continue
        rows = parse((Path(folder) / info["file"]).read_bytes())
        loaded[channel] = (save_window(conn, channel, info["observed"], rows), len(rows))
    return loaded


def seed_wk_state(checkpoint, source, target):
    """A copy of the frozen checkpoint with the WK-list state (list register, extracted rows, Austrian
    list-search progress) of an earlier 6E run with the same parser, so that the same public lists are
    not downloaded again. Only extracted rows are copied; no PDF exists anywhere."""
    from .sources import wk_lists

    shutil.copyfile(checkpoint, target)
    with closing(sqlite3.connect(target)) as db, closing(sqlite3.connect(source)) as src:
        wk_lists.load(db)  # creates the tables in the current layout
        wk_lists._at_schema(db)
        versions = {r[0] for r in src.execute("SELECT DISTINCT parser FROM wk_lists WHERE parser IS NOT NULL")}
        if versions - {wk_lists.PARSER_VERSION}:
            raise SystemExit(f"The WK state was read with parser {sorted(versions)}, not {wk_lists.PARSER_VERSION}")
        for table in ("wk_lists", "wk_list_rows", "wk_at_searches"):
            cols = [c[1] for c in src.execute(f"PRAGMA table_info({table})")]
            rows = src.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()
            db.executemany(f"INSERT OR REPLACE INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
        db.commit()
        return {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("wk_lists", "wk_list_rows", "wk_at_searches")}


def pipeline(database, checkpoint, cache, rss, output, runs=6, at_budget=1500, pdf_limit=24, wk_lists=20,
             seed_wk=None, min_runs=1):
    import psycopg

    from scripts.backend import checkpoints, production
    from scripts.backend.mail import MailSettings
    from .sources.parlament_at import AtSettings
    from .sources.wk_lists import WkSettings

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    patch_at_cache(cache)
    os.environ["MONITOR_RSS_ENABLED"] = "true"
    log = {"started": utcnow(), "runs": []}
    if seed_wk:
        seeded = output / "seeded.sqlite"
        log["seeded_wk_state"] = {"from": str(seed_wk), **seed_wk_state(checkpoint, seed_wk, seeded)}
        checkpoint = seeded
    with psycopg.connect(_local(database), autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM monitor.collector_lineage LIMIT 1").fetchone():
            log["recover"] = {k: v for k, v in checkpoints.recover(conn, Path(checkpoint)).items() if k != "configured"}
            user = uuid.UUID(int=6000)
            conn.execute("INSERT INTO auth.users(id,email) VALUES (%s,'accept@example.invalid') ON CONFLICT DO NOTHING",
                         (user,))
            with conn.transaction():
                conn.execute("SET LOCAL ROLE authenticated")
                conn.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps({"sub": str(user)}),))
                log["follow"] = {c: conn.execute("SELECT public.monitor_follow_or_request(%s)", (c,)).fetchone()[0]
                                 for c in CASES}
            log["rss_snapshot"] = load_rss(conn, rss)
        settings = AtSettings(mode="live", interval=4.0, max_requests=at_budget, max_items=at_budget)
        mail = MailSettings("dry-run", None, "https://monitor.example", None, None)
        for i in range(runs):
            out = output / f"run{i + 1}"
            summary = production.run(conn, out, trigger="manual", pdf_limit=pdf_limit, priority_limit=pdf_limit,
                                     mail=mail, parliament_at=settings, wk=WkSettings("on", wk_lists),
                                     checkpoint_copy=output / "monitor.sqlite")
            history = (summary.get("parliament_at") or {}).get("history") or {}
            log["runs"].append({"run": i + 1, "status": summary.get("status"), "error": summary.get("error"),
                                "requests": summary.get("requests"),
                                "parliament_at": {k: v for k, v in (summary.get("parliament_at") or {}).items()},
                                "wk_lists": summary.get("wk_lists"), "finished": utcnow()})
            (output / "pipeline.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=str))
            done = history and all(h.get("historical_complete") for h in history.values()) and set(history) >= set(CASES)
            # The WK lists naming a case's working party must also have been read.
            backlog = ((summary.get("wk_lists") or {}).get("backlog") or {}).get("working_party_lists", 0)
            # ... and the Austrian search for lists must have covered every year of the cases.
            with closing(sqlite3.connect(output / "monitor.sqlite")) as db:
                years = {y: (s, p) for y, s, p in db.execute("SELECT year,searched,next_page FROM wk_at_searches")} \
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='wk_at_searches'").fetchone() else {}
            first = min(int(c[:4]) for c in CASES)
            open_years = [y for y in range(first, datetime.now(UTC).year + 1) if not (years.get(y) or ("", 1))[0]
                          or years[y][1] > 1]
            log["runs"][-1]["open_list_search_years"] = open_years
            (output / "pipeline.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=str))
            if i + 1 >= min_runs and done and not backlog and not open_years \
                    and summary.get("status") in ("succeeded", "partial"):
                break
    log["finished"] = utcnow()
    (output / "pipeline.json").write_text(json.dumps(log, ensure_ascii=False, indent=1, default=str))
    return log


# --- Phase 6C/6D on the same snapshots -----------------------------------------------------------


def old_adapter():
    """The phase 6D Austrian adapter as it was on main before phase 6E, loaded from git history."""
    source = subprocess.run(["git", "show", f"{OLD_COMMIT}:scripts/monitor/sources/parlament_at.py"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout
    name = "scripts.monitor.sources._parlament_at_6d"
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__package__ = "scripts.monitor.sources"
    exec(compile(source, "parlament_at_6d.py", "exec"), module.__dict__)  # noqa: S102 - repository code
    return module


def studies_for(view, titles):
    from .studies import STUDIES
    from .targets import Study

    out = {}
    for case in CASES:
        info = view["case"].get(case, {})
        com = info.get("commission_reference")
        celex, keywords, bodies = STUDIES.get(case, (info.get("celex"), [], []))
        words = [case]
        if com:
            r = reference(com)
            words += [com, f"COM({r.year}) {r.number}"]
        if celex:
            words.append(celex)
        out[case] = Study(celex, list(dict.fromkeys(words + keywords)), bodies or [], com)
    return out


def level_6cd(frozen, final, cache, rss, output):
    """Frozen checkpoint + phase 6D adapter (same cached snapshot) + phase 6C feed matching (same RSS
    snapshot). Titles and identities of the new cases come from the 6E run's case facts."""
    from scripts.backend.importer import snapshot
    from .at_audit import CachingClient
    from .sources.document_feeds import Matcher, parse, project
    from .store import Store

    with snapshot(final) as (store, _):
        final_view = store.view()
    target = Path(output)
    shutil.copyfile(frozen, target)
    state = Store(target)
    prior = state.view()
    view_cases = {**final_view["case"], **prior["case"]}
    titles = {c: view_cases.get(c, {}).get("title", "") for c in CASES}
    studies = studies_for({"case": view_cases}, titles)
    known = {c: {r["right"] for r in relations(prior, "case_document", c) if r["confidence"] == "confirmed"} for c in CASES}
    old = old_adapter()
    batch = Batch()
    client = CachingClient(Client(batch, interval=4.0), cache)
    settings = old.AtSettings(mode="live", interval=4.0, max_requests=1500, max_items=1500)
    with closing(sqlite3.connect(":memory:")) as db:
        outcome = old.collect(batch, type("S", (), {"db": db})(), studies, known, settings, titles=titles,
                              priority_cases=CASES, client=client)
    meta = json.loads((Path(rss) / "meta.json").read_text())
    matchers = [Matcher.build(c, studies[c], known[c], titles[c]) for c in CASES]
    hits = Counter()
    for channel, info in meta.items():
        if "file" not in info:
            continue
        for row in parse((Path(rss) / info["file"]).read_bytes()):
            matches = {m.case: e for m in matchers if (e := m.match(row))}
            if matches:
                project(batch, channel, info["observed"], row, matches)
                hits.update(matches.keys())
    state.apply(batch)
    state.db.close()
    return {"at": outcome.summary(), "at_live_requests": client.live, "at_cached": client.cached,
            "rss_matches": dict(hits)}


# --- Measurement ----------------------------------------------------------------------------------


def families(sources):
    return {"law_tracker" if s in ("tracker", "tracker_xml") else s for s in sources}


def measure(path, case, references=None):
    from scripts.backend.importer import snapshot

    with snapshot(path) as (store, _):
        view = store.view()
        indexed = {r[0]: r[1] for r in store.db.execute("SELECT key,status FROM indexed")}
        pages = Counter()
        for key, n in store.db.execute("SELECT key,count(*) FROM pages WHERE text<>'' GROUP BY key"):
            pages[key] = n
        queue = None
        if store.db.execute("SELECT 1 FROM sqlite_master WHERE name='parlament_at_tasks'").fetchone():
            from .sources import parlament_at

            queue = parlament_at.progress(parlament_at.load_queue(store.db), case)
    versions = case_versions(view, case)
    links = {r["right"]: r for r in relations(view, "case_document", case)}
    meeting_docs = defaultdict(set)
    for r in relations(view, "case_meeting", case):
        for d in relations(view, "meeting_document", r["right"]):
            meeting_docs[d["right"]].add(r["right"])
    bases = {v["base"] for v in versions.values()}
    series = Counter(k.split()[0] for k in versions)
    series_bases = Counter(b.split()[0] for b in bases)

    def vtype(label):
        tokens = label.split()
        if label in ("INIT", "FINAL", "UNSPECIFIED"):
            return label
        kinds = [t for t in tokens if t in ("REV", "ADD", "COR", "EXT", "AMD", "DCL")]
        return "+".join(kinds) if len(kinds) > 1 else (kinds[0] if kinds else label)

    access = Counter(v.get("access", "unknown") for v in versions.values())
    markings = Counter("LIMITE" for v in versions.values() if "LIMITE" in (v.get("markings") or []))
    langs = defaultdict(set)
    text_pages = Counter()
    for key, status in indexed.items():
        doc, lang = key.rsplit("@", 1)[0], key.rsplit("@", 1)[-1].split("#")[0]
        if doc in versions and lang in ("da", "en") and status in ("indexed", "partial_text"):
            langs[lang].add(doc)
            text_pages[lang] += pages.get(key, 0)
    by_source, conf = defaultdict(set), Counter()
    for key in versions:
        rel = links.get(key)
        conf[rel["confidence"] if rel else "unrelated"] += 1
        for ev in (rel or {}).get("evidence", []):
            by_source[ev["source"]].add(key)
    fam = defaultdict(set)
    for s, keys in by_source.items():
        for k in keys:
            fam["law_tracker" if s in ("tracker", "tracker_xml") else s].add(k)
    single = Counter()
    for k in versions:
        owners = [f for f, keys in fam.items() if k in keys]
        if len(owners) == 1:
            single[owners[0]] += 1
    with_meeting = {k for k in versions if meeting_docs.get(k)}
    result = {
        "bases": len(bases), "versions": len(versions),
        "series_bases": dict(series_bases), "series_versions": dict(series),
        "version_types": dict(Counter(vtype(v["version"]) for v in versions.values())),
        "access": dict(access), "limite": markings.get("LIMITE", 0),
        "fulltext_versions": {l: len(v) for l, v in langs.items()}, "text_pages": dict(text_pages),
        "confidence": dict(conf),
        "with_meeting": len(with_meeting), "without_meeting": len(versions) - len(with_meeting),
        "by_source_versions": {s: len(v) for s, v in sorted(fam.items())},
        "single_source_versions": dict(single),
        "history_queue": queue,
    }
    return result, versions, links


def recall(references, case, versions, links):
    """Reference recall by base and exact version, per series, confidence and period."""
    rows = []
    bases = {v["base"] for v in versions.values()}
    for r in references:
        if r["case"] != case or not r["base"] or r["relevance"] not in ("verified", "cited"):
            continue
        found_base = r["base"] in bases
        found_version = (r["version"] in versions) if r["version"] else None
        level = links.get(r["version"], {}).get("confidence") if r["version"] else max(
            (links[k]["confidence"] for k in versions if versions[k]["base"] == r["base"] and k in links),
            key=lambda x: LEVELS[x], default=None)
        rows.append({**{k: r[k] for k in ("base", "version", "relevance")}, "found_base": found_base,
                     "found_version": found_version, "confidence": level,
                     "created": r.get("created"), "source": r["sources"][0] if r.get("sources") else r["source"],
                     "sources": r.get("sources") or [r["source"]]})
    return rows


def _ref_kind(row):
    return "wk_list" if all("WK list" in src for src in row.get("sources") or [row["source"]]) else "other"


def summarise_recall(rows):
    def rate(sel, field):
        items = [r for r in rows if sel(r) and r[field] is not None]
        hit = sum(1 for r in items if r[field])
        return {"found": hit, "total": len(items), "share": round(hit / len(items), 4) if items else None}

    out = {}
    for relevance in ("verified", "cited"):
        sel = lambda r, rel=relevance: r["relevance"] == rel  # noqa: E731
        out[relevance] = {
            "bases": rate(lambda r: sel(r), "found_base"),
            "versions": rate(lambda r: sel(r) and r["version"], "found_version"),
            "by_series": {s: rate(lambda r, s=s: sel(r) and r["base"].split()[0] == s, "found_base")
                          for s in sorted({r["base"].split()[0] for r in rows if sel(r)})},
            "before_2025_10": rate(lambda r: sel(r) and (r.get("created") or "9999") < "2025-10-01", "found_base"),
            "from_2025_10": rate(lambda r: sel(r) and (r.get("created") or "0000") >= "2025-10-01", "found_base"),
            "by_confidence": dict(Counter(r["confidence"] or "not_found" for r in rows if sel(r))),
            # WK-list references share their source with the 6E collector (only the review rule is
            # independent); the others come from sources the collector does not read in this way.
            "by_reference_source": {kind: rate(lambda r, kind=kind: sel(r) and _ref_kind(r) == kind, "found_base")
                                    for kind in ("wk_list", "other")},
            "versions_by_reference_source": {
                kind: rate(lambda r, kind=kind: sel(r) and r["version"] and _ref_kind(r) == kind, "found_version")
                for kind in ("wk_list", "other")},
        }
    return out


def compare(frozen, level2, final, references, output):
    refs = []
    for path in references if isinstance(references, (list, tuple)) else [references]:
        refs += json.loads(Path(path).read_text())["references"]
    out = {"generated": utcnow(), "inputs": {
        "frozen": hashlib.sha256(Path(frozen).read_bytes()).hexdigest(),
        "phase_6cd": hashlib.sha256(Path(level2).read_bytes()).hexdigest(),
        "phase_6e": hashlib.sha256(Path(final).read_bytes()).hexdigest()}, "cases": {}}
    rows_csv = []
    for case in CASES:
        levels = {}
        found = {}
        for name, path in (("production", frozen), ("phase_6cd", level2), ("phase_6e", final)):
            metrics, versions, links = measure(path, case)
            rec = recall(refs, case, versions, links)
            metrics["recall"] = summarise_recall(rec)
            levels[name] = metrics
            found[name] = (versions, links, rec)
        p, e = levels["production"], levels["phase_6e"]
        delta = {k: e[k] - p[k] for k in ("bases", "versions")}
        growth = {k: (round(100 * delta[k] / p[k], 1) if p[k] else None) for k in delta}
        out["cases"][case] = {"levels": levels, "difference_6e_vs_production": delta,
                              "growth_percent_not_coverage": growth,
                              "reference_rows": found["phase_6e"][2]}
        for r in found["phase_6e"][2]:
            rows_csv.append({"case": case, **r})
    Path(output).mkdir(parents=True, exist_ok=True)
    (Path(output) / "comparison.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    with open(Path(output) / "reference-recall.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case", "base", "version", "relevance", "reference_kind", "found_base",
                                          "found_version", "confidence", "created", "source"], extrasaction="ignore")
        w.writeheader()
        w.writerows({**r, "reference_kind": _ref_kind(r)} for r in rows_csv)
    return out


def review_sample(frozen, final, output, per_stratum=25, seed=6):
    """A seeded, stratified sample for the precision review: every case, every confidence level of the
    finds that production did not have, plus rejected Austrian items and unmatched WK-list rows."""
    import random

    from scripts.backend.importer import snapshot
    from .sources import parlament_at

    with snapshot(frozen) as (store, _):
        before = store.view()
    with snapshot(final) as (store, _):
        after = store.view()
        queue = parlament_at.load_queue(store.db) if store.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='parlament_at_pending'").fetchone() else None
        wk_rows = store.db.execute("SELECT list_key,wk_key,created,subject FROM wk_list_rows").fetchall() \
            if store.db.execute("SELECT 1 FROM sqlite_master WHERE name='wk_list_rows'").fetchone() else []
    rnd = random.Random(seed)
    out = {"seed": seed, "per_stratum": per_stratum, "cases": {}}
    for case in CASES:
        old = set(case_versions(before, case))
        rels = {r["right"]: r for r in relations(after, "case_document", case)}
        new = {k: r for k, r in rels.items() if k not in old}
        strata = {}
        for level in ("confirmed", "probable", "possible"):
            keys = sorted(k for k, r in new.items() if r["confidence"] == level)
            pick = keys if len(keys) <= per_stratum else sorted(rnd.sample(keys, per_stratum))
            strata[level] = {"population": len(keys), "sample": [
                {"version": k, "title": (after["version"].get(k, {}).get("title") or "")[:200],
                 "basis": sorted({e["basis"][:140] for e in new[k]["evidence"]}),
                 "sources": sorted({e["source"] for e in new[k]["evidence"]})} for k in pick]}
        rejected = []
        if queue:
            items = [p for (c, _), p in queue.pending.items() if c == case and p.result == "irrelevant"]
            for p in sorted(rnd.sample(items, min(per_stratum, len(items))), key=lambda p: p.item):
                rejected.append({"item": p.item, "number": p.number or p.info.get("ref"), "title": (p.title or "")[:200],
                                 "origin": p.origin})
            held = sum(1 for (c, _), p in queue.pending.items() if c == case and p.state == "held")
        else:
            held = None
        strata["rejected_austrian_items"] = {"population": len(rejected) and sum(
            1 for (c, _), p in queue.pending.items() if c == case and p.result == "irrelevant"), "held_rows": held,
            "sample": rejected}
        out["cases"][case] = strata
    if wk_rows:
        out["unmatched_wk_rows_naming_acts"] = {}
        for case, (pattern, _) in REVIEW.items():
            found = set(relations(after, "case_document", case) and
                        (r["right"] for r in relations(after, "case_document", case)))
            miss = [r for r in wk_rows if pattern.search(r[3] or "") and r[1] not in found and int(r[1].split("/")[1][:4]) >= int(case[:4])]
            out["unmatched_wk_rows_naming_acts"][case] = [{"list": r[0], "wk": r[1], "created": r[2], "subject": r[3][:200]}
                                                         for r in miss[:50]]
    Path(output).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return out


# The task's regression documents (section 11.4) for the public procurement case: base documents
# (all versions) or exact versions.
REGRESSION = [("CM 4828/2026", None), ("ST 15211/2026", None), ("ST 15694/2026", None), ("WK 15018/2026", None),
              ("WK 15445/2026", None), ("WK 16163/2026", None), ("WK 18045/2026", "WK 18045/2026 INIT"),
              ("WK 18045/2026", "WK 18045/2026 ADD 1"), ("WK 16561/2026", "WK 16561/2026 REV 1"),
              ("CM 4835/2026", "CM 4835/2026 REV 1"), ("CM 4853/2026", None)]


def _level_state(path, cases):
    from scripts.backend.importer import snapshot
    from .sources import parlament_at

    with snapshot(path) as (store, _):
        view = store.view()
        has = lambda name: store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone()  # noqa: E731
        queue = parlament_at.load_queue(store.db) if has("parlament_at_pending") else None
        wk_rows = defaultdict(list)
        lists = {}
        if has("wk_list_rows"):
            for list_key, wk_key in store.db.execute("SELECT list_key,wk_key FROM wk_list_rows"):
                wk_rows[wk_key].append(list_key)
            lists = dict(store.db.execute("SELECT list_key,state FROM wk_lists").fetchall())
        indexed = defaultdict(set)
        for key, status in store.db.execute("SELECT key,status FROM indexed"):
            if status in ("indexed", "partial_text"):
                indexed[key.rsplit("@", 1)[0]].add(key.rsplit("@", 1)[-1].split("#")[0])
    out = {}
    for case in cases:
        versions = case_versions(view, case)
        links = {r["right"]: r for r in relations(view, "case_document", case)}
        meetings = defaultdict(set)
        for r in relations(view, "case_meeting", case):
            for d in relations(view, "meeting_document", r["right"]):
                meetings[d["right"]].add(r["right"])
        at_items = defaultdict(list)
        if queue:
            for (c, _), p in queue.pending.items():
                ref = (p.info or {}).get("ref")
                if c == case and ref:
                    at_items[ref].append({"state": p.state, "result": p.result, "origin": p.origin})
        out[case] = (view, versions, links, meetings, at_items)
    return out, wk_rows, lists, indexed


def _describe(state, case, base, version, wk_rows, lists, indexed):
    view, versions, links, meetings, at_items = state[case]
    keys = [version] if version else sorted(k for k, v in versions.items() if v["base"] == base)
    keys = [k for k in keys if k in versions]
    if not keys:
        return {"found": False}
    best = max((links[k]["confidence"] for k in keys if k in links), key=lambda x: LEVELS[x], default=None)
    sources = sorted({families([e["source"]]).pop() for k in keys for e in links.get(k, {}).get("evidence", [])})
    return {
        "found": True, "versions": keys, "confidence": best, "sources": sources,
        "access": sorted({view["version"][k].get("access") or "unknown" for k in keys}),
        "limite": any("LIMITE" in (view["version"][k].get("markings") or []) for k in keys),
        "meetings": len({m for k in keys for m in meetings.get(k, ())}),
        "text_languages": sorted({lang for k in keys for lang in indexed.get(k, ()) if lang in ("da", "en")}),
    }


def _cause(final, case, base, version, wk_rows, lists, list_hint=None):
    """Why an item is missing or weak in the 6E result, from the collector's own state."""
    keys = [version] if version else [k for k in wk_rows if base_of(k) == base]
    reasons = []
    in_lists = sorted({lst for k in keys for lst in wk_rows.get(k, [])})
    if in_lists:
        reasons.append(f"Står i læst WK-liste {', '.join(in_lists)}, men rækken opfylder ikke reglen for en relation")
    elif list_hint:
        state = lists.get(list_hint)
        reasons.append(f"WK-listen {list_hint} er {'ikke opdaget' if state is None else 'opdaget, men ikke læst (budget)' if state == 'pending' else state}")
    at_rows = [r for k, rows in final[case][4].items() if (k == version or base_of(k) == base) for r in rows]
    if at_rows:
        reasons.append("Østrigs EU-database: " + ", ".join(sorted({f"{r['state']}/{r['result'] or '-'}" for r in at_rows})))
    if not reasons:
        reasons.append("Ingen tilgængelig kilde i indsamlingen nævner dokumentet")
    return reasons


def classify(frozen, level2, final, audit, output):
    """Regression documents (11.4) and the 92 AI WK candidates of phase 6D at all three levels."""
    levels = {}
    for name, path in (("production", frozen), ("phase_6cd", level2), ("phase_6e", final)):
        levels[name] = _level_state(path, CASES)
    final_state, wk_rows, lists, _ = levels["phase_6e"]
    rows = []
    for base, version in REGRESSION:
        row = {"group": "regression_11_4", "case": PRIMARY, "base": base, "version": version}
        for name, (state, rows_, lists_, idx) in levels.items():
            row[name] = _describe(state, PRIMARY, base, version, rows_, lists_, idx)
        if not row["phase_6e"]["found"] or row["phase_6e"]["confidence"] != "confirmed":
            row["cause"] = _cause(final_state, PRIMARY, base, version, wk_rows, lists)
        rows.append(row)
    seen = set()
    for lst in json.loads(Path(audit).read_text())["wk_lists"]:
        for cand in lst["cases"].get(AI, {}).get("candidates", []):
            if cand["version"] in seen:
                continue
            seen.add(cand["version"])
            row = {"group": "ai_wk_candidates_6d", "case": AI, "base": base_of(cand["version"]),
                   "version": cand["version"], "list": lst["document"], "created": cand.get("created"),
                   "subject": cand.get("context", "")[:200]}
            for name, (state, rows_, lists_, idx) in levels.items():
                row[name] = _describe(state, AI, row["base"], cand["version"], rows_, lists_, idx)
            if not row["phase_6e"]["found"] or row["phase_6e"]["confidence"] != "confirmed":
                row["cause"] = _cause(final_state, AI, row["base"], cand["version"], wk_rows, lists, lst["document"])
            rows.append(row)

    def bucket(r):
        e = r["phase_6e"]
        return e["confidence"] if e["found"] and e["confidence"] else ("found_unrelated" if e["found"] else "not_found")

    summary = {g: dict(Counter(bucket(r) for r in rows if r["group"] == g)) for g in ("regression_11_4", "ai_wk_candidates_6d")}
    data = {"generated": utcnow(), "summary": summary, "rows": rows}
    Path(output).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return data


MEETING_SQL = {
    "registrations": "SELECT count(*) FROM public.monitor_meeting_registrations WHERE case_id=%(c)s",
    "registration_dates": "SELECT count(DISTINCT meeting_date) FROM public.monitor_meeting_registrations WHERE case_id=%(c)s",
    "undated_registrations": "SELECT count(*) FROM public.monitor_meeting_registrations WHERE case_id=%(c)s AND meeting_date IS NULL",
    "blocks": "SELECT count(*) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s",
    "blocks_with_merged_registrations": "SELECT count(*) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s AND registration_count>1",
    "merged_registrations": "SELECT coalesce(sum(registration_count-1),0) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s",
    "blocks_with_several_bodies": "SELECT count(*) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s AND body_count>1",
    "repeated_dated_blocks": """SELECT count(*) FROM (SELECT meeting_date FROM public.monitor_meeting_blocks
        WHERE case_id=%(c)s AND meeting_date IS NOT NULL GROUP BY meeting_date HAVING count(*)>1) x""",
    "procedure_event_only_blocks": "SELECT count(*) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s AND NOT meeting_evidence",
    "cancelled_blocks": "SELECT count(*) FROM public.monitor_meeting_blocks WHERE case_id=%(c)s AND timing='cancelled'",
    "relations_before": "SELECT count(*) FROM public.monitor_meeting_documents WHERE case_id=%(c)s",
    "relations_after": "SELECT coalesce(sum(cardinality(meeting_ids)),0) FROM public.monitor_meeting_block_documents WHERE case_id=%(c)s",
    "versions_before": "SELECT count(DISTINCT version_id) FROM public.monitor_meeting_documents WHERE case_id=%(c)s",
    "versions_after": "SELECT count(DISTINCT version_id) FROM public.monitor_meeting_block_documents WHERE case_id=%(c)s",
    "registration_sources_before": """SELECT count(*) FROM (SELECT DISTINCT r.meeting_id,o.source FROM public.monitor_meeting_registrations r
        JOIN monitor.source_observation o ON o.kind='meeting' AND o.entity_key=r.meeting_id WHERE r.case_id=%(c)s) x""",
    "registration_sources_after": """SELECT count(*) FROM (SELECT DISTINCT reg->>'meeting_id', s FROM public.monitor_meeting_blocks b,
        jsonb_array_elements(b.bodies) body, jsonb_array_elements(body->'registrations') reg,
        jsonb_array_elements_text(reg->'sources') s WHERE b.case_id=%(c)s) x""",
}


def meeting_measure(database, cases=CASES):
    """Meeting registrations and blocks before and after consolidation, read from PostgreSQL views."""
    import psycopg

    out = {}
    with psycopg.connect(_local(database)) as conn:
        for case in cases:
            row = {k: conn.execute(q, {"c": case}).fetchone()[0] for k, q in MEETING_SQL.items()}
            row["block_confidence"] = dict(conn.execute(
                "SELECT confidence::text,count(*) FROM public.monitor_meeting_blocks WHERE case_id=%s GROUP BY 1", (case,)).fetchall())
            row["registration_confidence"] = dict(conn.execute(
                "SELECT confidence::text,count(*) FROM public.monitor_meeting_registrations WHERE case_id=%s GROUP BY 1",
                (case,)).fetchall())
            row["lost_relations"] = row["relations_before"] - row["relations_after"]
            row["lost_versions"] = row["versions_before"] - row["versions_after"]
            row["lost_source_registrations"] = row["registration_sources_before"] - row["registration_sources_after"]
            out[case] = row
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("references")
    r.add_argument("--checkpoint", type=Path, required=True)
    r.add_argument("--output", type=Path, required=True)
    pl = sub.add_parser("pipeline")
    pl.add_argument("--database", required=True)
    pl.add_argument("--checkpoint", type=Path, required=True)
    pl.add_argument("--at-cache", type=Path, required=True)
    pl.add_argument("--rss", type=Path, required=True)
    pl.add_argument("--output", type=Path, required=True)
    pl.add_argument("--runs", type=int, default=6)
    pl.add_argument("--at-budget", type=int, default=1500)
    pl.add_argument("--pdf-limit", type=int, default=24)
    pl.add_argument("--min-runs", type=int, default=1, help="Runs before stopping (the PDF backlog advances per run)")
    pl.add_argument("--seed-wk", type=Path, help="Checkpoint of an earlier 6E run whose WK-list state is reused")
    cl = sub.add_parser("classify")
    cl.add_argument("--frozen", type=Path, required=True)
    cl.add_argument("--phase-6cd", type=Path, required=True)
    cl.add_argument("--final", type=Path, required=True)
    cl.add_argument("--audit", type=Path, default=ROOT / "docs/data/phase-6d-at-audit.json")
    cl.add_argument("--output", type=Path, required=True)
    ct = sub.add_parser("citations")
    ct.add_argument("--frozen", type=Path, required=True)
    ct.add_argument("--final", type=Path, required=True)
    ct.add_argument("--output", type=Path, required=True)
    rv = sub.add_parser("review")
    rv.add_argument("--frozen", type=Path, required=True)
    rv.add_argument("--final", type=Path, required=True)
    rv.add_argument("--output", type=Path, required=True)
    mm = sub.add_parser("meetings")
    mm.add_argument("--database", required=True)
    mm.add_argument("--output", type=Path, required=True)
    c = sub.add_parser("compare")
    c.add_argument("--frozen", type=Path, required=True)
    c.add_argument("--final", type=Path, required=True)
    c.add_argument("--at-cache", type=Path, required=True)
    c.add_argument("--rss", type=Path, required=True)
    c.add_argument("--references", type=Path, required=True, action="append")
    c.add_argument("--work", type=Path, required=True, help="Private directory for the 6C/6D level checkpoint")
    c.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.cmd == "references":
        data = build_references(args.output, args.checkpoint)
        print(json.dumps(Counter((r["case"], r["relevance"]) for r in data["references"]).most_common(), default=str))
    elif args.cmd == "pipeline":
        log = pipeline(args.database, args.checkpoint, args.at_cache, args.rss, args.output, args.runs,
                       args.at_budget, args.pdf_limit, seed_wk=args.seed_wk, min_runs=args.min_runs)
        print(json.dumps(log["runs"][-1] if log["runs"] else log, ensure_ascii=False, default=str)[:4000])
    elif args.cmd == "classify":
        data = classify(args.frozen, args.phase_6cd, args.final, args.audit, args.output)
        print(json.dumps(data["summary"]))
    elif args.cmd == "citations":
        data = build_citations(args.output, args.frozen, args.final)
        print(json.dumps(Counter(r["case"] for r in data["references"]).most_common()))
    elif args.cmd == "review":
        review_sample(args.frozen, args.final, args.output)
    elif args.cmd == "meetings":
        result = meeting_measure(args.database)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str) + "\n")
        print(json.dumps(result, default=str)[:3000])
    elif args.cmd == "compare":
        args.work.mkdir(parents=True, exist_ok=True)
        level2 = args.work / "phase6cd.sqlite"
        info = level_6cd(args.frozen, args.final, args.at_cache, args.rss, level2)
        out = compare(args.frozen, level2, args.final, args.references, args.output)
        out["phase_6cd_run"] = info
        (args.output / "comparison.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        for case, r in out["cases"].items():
            print(case, json.dumps({n: {k: l[k] for k in ("bases", "versions")} for n, l in r["levels"].items()}))


if __name__ == "__main__":
    sys.exit(main())
