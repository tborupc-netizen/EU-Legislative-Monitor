"""Measure Austrian procedure exports against an optional read-only copy of a collection checkpoint."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .model import Batch, LEVELS, procedure, utcnow
from .sources import austria
from .studies import STUDIES


def baseline(path):
    if not path:
        return {}
    from scripts.backend.importer import snapshot
    from .report import case_versions

    with snapshot(path) as (store, _digest):
        view = store.view()
        return {case: set(case_versions(view, case)) for case in view["case"]}


def counts(keys):
    return dict(sorted(Counter(k.split()[0] for k in keys).items()))


def summary(batch, case, previous):
    matches, versions = {}, {}
    for kind, key, ev, data in batch.facts:
        if kind == "version":
            entry = versions.setdefault(key, {"base": data["base"], "availability": set(), "markings": set(),
                                               "evidence": set()})
            entry["availability"].add(data["austria_availability"])
            entry["markings"].add(data.get("austria_classification") or "unknown")
            entry["evidence"].add(ev.url)
        if kind == "relation" and data["relation"] == "case_document" and data["left"] == case:
            key = data["right"]
            confidence = data["confidence"]
            if LEVELS[confidence] > LEVELS.get(matches.get(key), 0):
                matches[key] = confidence
    bases = {versions[k]["base"] for k in matches}
    found = sorted(matches.keys() - previous) if previous is not None else []
    records = {
        key: {"confidence": matches[key], **{field: sorted(values) for field, values in versions[key].items()
                                             if field != "base"}} for key in sorted(matches)
    }
    prior_bases = {" ".join(key.split()[:2]) for key in previous or ()}
    return {
        "baseline_bases": counts(prior_bases) if previous is not None else None,
        "baseline_series": counts(previous) if previous is not None else None,
        "new_bases": counts(bases - prior_bases) if previous is not None else None,
        "bases": counts(bases), "versions": counts(matches.keys()),
        "confidence": dict(Counter(matches.values())),
        "new_confidence": dict(Counter(matches[k] for k in found)) if previous is not None else None,
        "baseline_versions": len(previous) if previous is not None else None,
        "new_version_counts": counts(found) if previous is not None else None,
        "new_versions": found if previous is not None else None,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=procedure, action="append")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cases = args.case or list(STUDIES)
    prior = baseline(args.checkpoint)
    batch = Batch()
    austria.collect(batch, cases, limit=500, seconds=1200)
    checks = [r for r in batch.checks if not r.get("catalogue_path") or r["status"] != "parsed"]
    result = {
        "source": "Parlament Österreich, EU-Datenbank", "started": batch.observed,
        "completed": utcnow(), "checkpoint_sha256": None,
        "cases": {c: summary(batch, c, prior.get(c)) for c in cases},
        "checks": checks,
    }
    if args.checkpoint:
        with args.checkpoint.open("rb") as handle:
            result["checkpoint_sha256"] = hashlib.file_digest(handle, "sha256").hexdigest()
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return int(any(c["status"] in ("failed", "partial", "blocked", "deferred") for c in checks))


if __name__ == "__main__":
    raise SystemExit(main())
