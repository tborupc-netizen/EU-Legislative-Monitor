"""Phase 6D: measure the Austrian EU database and public WK lists against a trusted checkpoint.

Runs the parlament_at adapter historically for the three control cases and compares the found
versions with a read-only copy of the production checkpoint and the phase 6C RSS candidates. Optional
WK lists (public Council ST notes) are read into memory from data.consilium.europa.eu and parsed.

Nothing is written to the checkpoint or to any production database. The adapter's facts are kept in
memory and summarised. `--cache` keeps raw JSON responses in a private directory so that a repeated
measurement does not repeat requests; never point it into the repository.
"""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import monotonic

from .http import Client, Redirected
from .model import LEVELS, Batch, reference
from .report import case_versions
from .rss_audit import GAPS, MISSING_VERSIONS
from .sources import parlament_at as at
from .sources import wk_lists
from .targets import SQLiteTarget, Study

PDF = "https://data.consilium.europa.eu/doc/document/{}/en/pdf"


class CachingClient:
    """Wraps the shared client: identical requests are answered from a private cache directory."""

    def __init__(self, client, folder):
        self.client = client
        self.batch = client.batch
        self.folder = Path(folder) if folder else None
        self.live = self.cached = 0
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, method, url, body):
        path = url.removeprefix(at.ROOT)
        key = hashlib.sha256((method + path + json.dumps(body, sort_keys=True)).encode()).hexdigest()[:24]
        return self.folder / f"{key}.json" if self.folder else None

    def _load(self, file):
        if file and file.exists():
            self.cached += 1
            return json.loads(file.read_text())
        return None

    def get(self, source, url, accept, limit=5_000_000):
        file = self._path("GET", url, None)
        hit = self._load(file)
        if hit is not None:
            if "redirect" in hit:
                raise Redirected(hit["redirect"])
            if "robots" in hit:
                return hit["robots"].encode()
            return json.dumps(hit).encode()
        self.live += 1
        try:
            data = self.client.get(source, url, accept, limit)
        except Redirected as moved:
            if file:
                file.write_text(json.dumps({"redirect": moved.location}))
            raise
        if file:
            payload = {"robots": data.decode("utf-8", "replace")} if url.endswith("robots.txt") else json.loads(data)
            file.write_text(json.dumps(payload, ensure_ascii=False))
        return data

    def post_json(self, source, url, payload, limit=5_000_000):
        file = self._path("POST", url.split("?", 1)[0] + "?" + url.split("?", 1)[1], payload)
        hit = self._load(file)
        if hit is not None:
            return hit
        self.live += 1
        data = self.client.post_json(source, url, payload, limit)
        if file:
            file.write_text(json.dumps(data, ensure_ascii=False))
        return data


def load_checkpoint(path):
    from scripts.backend.importer import snapshot

    with snapshot(path) as (store, digest):
        return store.view(), digest


def series_of(key):
    return key.split()[0]


def summarise(keys):
    bases = {" ".join(k.split()[:2]) for k in keys}
    return {
        "bases": len(bases),
        "versions": len(keys),
        "by_series": {
            s: {"bases": len({b for b in bases if series_of(b) == s}), "versions": sum(series_of(k) == s for k in keys)}
            for s in sorted({series_of(k) for k in keys})
        },
    }


def facts_by_case(batch):
    """Per case: version -> best confidence, plus every version/language fact of the source."""
    links = defaultdict(dict)
    for kind, _key, ev, data in batch.facts:
        if kind == "relation" and data["relation"] == "case_document":
            case, version, level = data["left"], data["right"], data["confidence"]
            if LEVELS[level] > LEVELS.get(links[case].get(version), 0):
                links[case][version] = level
    versions, languages = defaultdict(list), defaultdict(set)
    for kind, key, ev, data in batch.facts:
        if kind == "version":
            versions[key].append({**data, "url": ev.url, "locator": ev.locator})
        elif kind == "language":
            languages[data["document"]].add(data["language"])
    return links, versions, languages


def compare(case, found, versions, languages, baseline, rss_candidates):
    known = set(baseline)
    keys = set(found)
    by_level = {lvl: sorted(k for k, v in found.items() if v == lvl) for lvl in ("confirmed", "probable", "possible")}
    new = sorted(keys - known)
    new_bases = sorted({" ".join(k.split()[:2]) for k in new} - {" ".join(k.split()[:2]) for k in known})
    markings = Counter()
    files = Counter()
    with_meeting, with_party = set(), set()
    for k in keys:
        rows = versions[k]
        marks = {r.get("at_marking") or "none" for r in rows}
        markings["LIMITE" if "LIMITE" in marks else "RESTREINT" if "RESTREINT" in marks else
                 "PUBLIC" if "PUBLIC" in marks else "unmarked"] += 1
        files["file_shown" if any(r.get("at_file_shown") for r in rows) else "no_file"] += 1
        if any(r.get("at_meeting_dates") for r in rows):
            with_meeting.add(k)
        if any(r.get("at_working_party") for r in rows):
            with_party.add(k)
    examples = []
    for k in new:
        row = sorted(versions[k], key=lambda r: r["url"])[0]
        examples.append({
            "version": k, "confidence": found[k], "date": row.get("date") or row.get("at_received"),
            "marking": row.get("at_marking"), "file_shown_by_parliament": any(r.get("at_file_shown") for r in versions[k]),
            "languages": sorted(languages.get(k, ())), "item": row.get("at_item"),
            "title": (row.get("title") or "")[:160],
        })
    return {
        "found": summarise(keys),
        "by_confidence": {lvl: len(v) for lvl, v in by_level.items()},
        "baseline": summarise(known),
        "baseline_found_by_source": len(keys & known),
        "baseline_not_found": sorted(known - keys),
        "new": summarise(new),
        "new_by_confidence": dict(Counter(found[k] for k in new)),
        "new_bases": new_bases,
        "markings": dict(markings),
        "parliament_file": dict(files),
        "with_meeting_dates": len(with_meeting),
        "with_working_party": len(with_party),
        "languages": dict(Counter(lang for k in keys for lang in languages.get(k, ()))),
        "rss_6c_candidates": len(rss_candidates),
        "rss_6c_candidates_found": sorted(set(rss_candidates) & keys),
        "rss_6c_candidates_not_found": sorted(set(rss_candidates) - keys),
        "new_not_in_rss_6c": len(set(new) - set(rss_candidates)),
        "examples_new": examples,
    }


def read_wk_list(client, key):
    """Text of a public WK list into memory; the PDF bytes are dropped immediately after extraction."""
    from .pdf import extract

    ref = reference(key)
    url = PDF.format(f"{ref.series}-{ref.number}-{ref.year}-{ref.version.replace(' ', '-')}")
    data = client.get("pdf", url, "application/pdf,application/octet-stream", 16 * 1024**2)
    result = extract(data)
    del data
    if result.status not in ("indexed", "partial_text"):
        raise ValueError(f"{key}: {result.status} {result.detail}")
    return url, result


def audit(checkpoint, cache=None, rss=None, wk=(), interval=at.MIN_INTERVAL, max_requests=1500):
    view, digest = load_checkpoint(checkpoint)
    studies = SQLiteTarget().studies()
    studies = {c: Study(s.celex, s.terms, s.bodies, view["case"].get(c, {}).get("commission_reference")) for c, s in studies.items()}
    titles = {c: view["case"].get(c, {}).get("title", "") for c in studies}
    baseline = {c: case_versions(view, c) for c in studies}
    known = {c: set(baseline[c]) for c in studies}
    rss_cases = json.loads(Path(rss).read_text())["cases"] if rss else {}
    batch = Batch()
    client = CachingClient(Client(batch, interval=interval), cache)
    settings = at.AtSettings(mode="live", interval=interval, max_requests=max_requests, max_items=max_requests)
    started = monotonic()
    with closing(sqlite3.connect(":memory:")) as db:
        state_store = type("S", (), {"db": db})()
        outcome = at.collect(batch, state_store, studies, known, settings, titles=titles,
                             priority_cases=tuple(studies), client=client)
    elapsed = round(monotonic() - started, 1)
    links, versions, languages = facts_by_case(batch)
    cases = {}
    for case in studies:
        cases[case] = {
            "search_terms": at.terms_for(case, studies[case], titles[case]),
            **compare(case, links.get(case, {}), versions, languages, baseline[case],
                      (rss_cases.get(case) or {}).get("new_versions") or []),
        }
    # Register-only documents and versions from phase 1 that no automatic source had found (6B/6C).
    gaps = sorted({k for c in links.values() for k in c
                   if k in MISSING_VERSIONS or ("/2026 " in k and k.split("/")[0] in GAPS)})
    checks = Counter((c["source"], c["status"]) for c in batch.checks)
    lists = []
    for key in wk:
        try:
            url, result = read_wk_list(Client(batch, interval=2), key)
        except (ValueError, OSError) as error:
            lists.append({"document": key, "error": str(error)})
            continue
        parsed = wk_lists.parse(result.pages)
        entry = {"document": key, "url": url, "pages": len(result.pages), "sha256_pdf": result.sha256,
                 "title": parsed.title, "working_party": parsed.working_party, "rows": len(parsed.rows),
                 "unparsed": parsed.unparsed, "versions": summarise([r.ref.key for r in parsed.rows]), "cases": {}}
        for case, study in studies.items():
            phrase = at.title_phrase(titles[case])
            hits = wk_lists.candidates(parsed, case, ([phrase] if phrase else []) + list(study.terms))
            listed = {r.ref.key for r in parsed.rows}
            entry["cases"][case] = {
                "candidates": [{"version": r.ref.key, "created": r.created, "confidence": lvl, "basis": basis,
                                "line": r.line[:160], "context": r.subject[:200], "in_checkpoint": r.ref.key in known[case],
                                "in_parliament_at": r.ref.key in links.get(case, {})} for r, lvl, basis in hits],
                "listed_versions_in_checkpoint": len(listed & known[case]),
                "listed_versions_found_in_parliament_at": len(listed & set(links.get(case, {}))),
            }
        lists.append(entry)
    return {
        "observed": batch.observed,
        "checkpoint_sha256": digest,
        "adapter": outcome.summary(),
        "requests": {"live": client.live, "cached": client.cached, "elapsed_s": elapsed},
        "checks": {f"{s}:{st}": n for (s, st), n in sorted(checks.items())},
        "problems": [c for c in batch.checks if c["status"] in ("failed", "blocked", "partial", "budget")][:50],
        "register_gaps_found": gaps,
        "cases": cases,
        "wk_lists": lists,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--cache", type=Path, help="Private directory for raw JSON responses (outside the repository)")
    p.add_argument("--rss-audit", type=Path, help="Phase 6C audit JSON with RSS candidates")
    p.add_argument("--wk-list", action="append", default=[], help="Public WK list, e.g. 'ST 11462/2023 INIT'")
    p.add_argument("--interval", type=float, default=at.MIN_INTERVAL)
    args = p.parse_args()
    if not args.checkpoint.is_file():
        p.error("Checkpoint file does not exist")
    result = audit(args.checkpoint, args.cache, args.rss_audit, args.wk_list, max(args.interval, at.MIN_INTERVAL))
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: result[k] for k in ("adapter", "requests", "checks")}, ensure_ascii=False))
    for case, r in result["cases"].items():
        print(case, json.dumps({k: r[k] for k in ("found", "by_confidence", "new", "new_by_confidence")}, ensure_ascii=False))
    if result["adapter"]["status"] not in ("parsed",):
        raise SystemExit(2)
