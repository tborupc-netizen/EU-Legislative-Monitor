"""Read the documented RSS resources once; compare with a local copy of a trusted checkpoint."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

from .http import Client
from .model import Batch, utcnow
from .report import case_versions, relations
from .sources.document_feeds import CHANNELS, MIME, Matcher, access_block, parse
from .targets import SQLiteTarget

GAPS = {"CM 4828", "CM 4853", "ST 15211", "ST 15694", "WK 15018", "WK 15445", "WK 16163", "WK 18045"}
MISSING_VERSIONS = {"WK 16561/2026 REV 1", "CM 4835/2026 REV 1", "WK 18045/2026 INIT", "WK 18045/2026 ADD 1"}


def fetch(client, channel):
    rows = parse(client.get("rss", CHANNELS[channel], MIME))
    return utcnow(), rows


def audit(checkpoint, database=None):
    batch = Batch()
    client = Client(batch, interval=1)
    view = {}
    if checkpoint:
        from scripts.backend.importer import snapshot

        with snapshot(checkpoint) as (store, _digest):
            view = store.view()
    studies = SQLiteTarget().studies()
    matchers, known, matches = {}, {}, defaultdict(dict)
    for case, study in studies.items():
        known[case] = case_versions(view, case) if view else {}
        exact = {r["right"] for r in relations(view, "case_document", case)
                 if r["confidence"] == "confirmed"} if view else set()
        matchers[case] = Matcher.build(case, study, exact, view.get("case", {}).get(case, {}).get("title", ""))
    channels, windows, versions = {}, {}, set()
    started = monotonic()
    for channel, url in CHANNELS.items():
        try:
            when, rows = fetch(client, channel)
        except (ValueError, SyntaxError, OSError) as exc:
            channels[channel] = {"url": url, "error": str(exc), "observed": utcnow()}
            if access_block(batch.checks):
                break
            continue
        if database is not None:
            from scripts.backend.rss_inbox import save_window
            save_window(database, channel, when, rows)
        gids = {r["guid"] for r in rows}
        keys = {r["version"] for r in rows if r["version"]}
        versions.update(keys)
        dates = sorted(r["source_time"] for r in rows if r["source_time"])
        channels[channel] = {
            "url": url, "observed": when, "http": batch.checks[-1]["http"], "bytes": batch.checks[-1]["bytes"],
            "entries": len(rows), "guids": len(gids), "versions": len(keys),
            "first": min(dates, default=None), "last": max(dates, default=None),
            "unparsed_examples": [r["fields"].get("title", []) for r in rows if not r["version"]][:5],
            "fields": sorted({f for r in rows for f in r["fields"]}),
            "series": dict(Counter(r["base"].split(" ")[0] or "unknown" for r in rows)),
            "access": dict(Counter(r["access"] for r in rows)),
        }
        windows[channel] = gids, keys
        for row in rows:
            for case, matcher in matchers.items():
                hit = matcher.match(row)
                if hit:
                    item = matches[case].setdefault(row["version"], {"evidence": [], "access": set()})
                    item["access"].add(row["access"])
                    if hit not in item["evidence"]:
                        item["evidence"].append(hit)
    for ch, (ids, keys) in windows.items():
        channels[ch]["overlap"] = {
            other: [len(ids & windows[other][0]), len(keys & windows[other][1])]
            for other in dict.fromkeys(["en/LD", "en/LPD", "en/" + ch.split("/")[1]]) if other in windows}
    cases = {}
    for case in studies:
        hits = matches[case]
        fresh = sorted(hits.keys() - known[case].keys()) if checkpoint else None
        cases[case] = {"baseline": len(known[case]) if checkpoint else None, "matched": len(hits),
                       "new_versions": fresh, "new_series": dict(Counter(k.split()[0] for k in fresh or [])),
                       "not_public": sorted(k for k in hits if "not_public" in hits[k]["access"]),
                       "baseline_access_for_differences": {k: known[case][k]["access"] for k, v in hits.items()
                           if k in known[case] and known[case][k]["access"] not in v["access"]},
                       "different_known_access": {k: sorted(v["access"]) for k,v in hits.items()
                           if k in known[case] and known[case][k]["access"] not in v["access"]},
                       "evidence": {k:v["evidence"] for k,v in hits.items()}}
    storage = None
    if database is not None:
        storage = dict(database.execute("""SELECT relname,pg_total_relation_size(oid) FROM pg_class
                          WHERE relnamespace='monitor'::regnamespace AND relname LIKE 'rss_%' AND relkind='r'"""))
    return {"storage_bytes": storage, "observed": batch.observed, "elapsed_s": round(monotonic()-started, 2), "channels": channels,
            "unattempted": sorted(CHANNELS.keys()-channels.keys()), "cases": cases,
            "found_missing": sorted(k for k in versions if k in MISSING_VERSIONS or
                                    ("/2026 " in k and k.split("/")[0] in GAPS))}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--measure-storage", action="store_true", help="Use disposable PostgreSQL on localhost:5432")
    args = p.parse_args()
    if args.checkpoint and not args.checkpoint.is_file():
        p.error("Checkpoint file does not exist")
    if args.measure_storage:
        import psycopg
        # The measurement database is always the disposable local service, never a production DSN.
        with psycopg.connect("postgresql://postgres@127.0.0.1:5432/postgres", autocommit=True) as db:
            result = audit(args.checkpoint, db)
    else:
        result = audit(args.checkpoint)
    print("storage_bytes", result["storage_bytes"])
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    for ch, r in result["channels"].items():
        print(ch, json.dumps(r, ensure_ascii=False))
    print("cases", json.dumps(result["cases"], ensure_ascii=False))
    print("found_missing", result["found_missing"])
    if result["unattempted"] or any("error" in c for c in result["channels"].values()):
        raise SystemExit(2)
