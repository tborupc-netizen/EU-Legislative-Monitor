"""Combine navigation, page-load, JavaScript and database measurements into one Markdown report."""

import argparse
import gzip
import json
from pathlib import Path


def js_size(folder):
    files = list(Path(folder, ".next/static/chunks").rglob("*.js"))
    raw = sum(f.stat().st_size for f in files)
    gz = sum(len(gzip.compress(f.read_bytes(), 9)) for f in files)
    return {"files": len(files), "bytes": raw, "gzip_bytes": gz}


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--scenarios", nargs="+", required=True, help="label:one_way_ms pairs, e.g. dub1:1 iad1:38")
    p.add_argument("--js-before", type=Path)
    p.add_argument("--js-after", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    lines = ["# Fase 6A – målinger", ""]
    summary = {}
    for scenario in a.scenarios:
        name, delay = scenario.split(":")
        before = json.loads((a.dir / f"nav-before-{name}.json").read_text())
        after = json.loads((a.dir / f"nav-after-{name}.json").read_text())
        summary[name] = {"before": before["overall"], "after": after["overall"]}
        lines += [f"## Navigation, scenarie {name} ({float(delay) * 2:g} ms ekstra pr. Supabase-kald)", ""]
        rows = []
        for route, b in before["navigation"].items():
            n = after["navigation"][route]
            rows.append([route, b["feedback_ms"], n["feedback_ms"], b["ready_ms"], n["ready_ms"], b["calls"], n["calls"]])
        lines.append(table(rows, ["Menuskift", "Feedback før (ms)", "Feedback efter (ms)", "Klar før (ms)",
                                  "Klar efter (ms)", "Supabase-kald før", "Supabase-kald efter"]))
        lines += ["", table([["Median klar", before["overall"]["median_ready_ms"], after["overall"]["median_ready_ms"]],
                             ["90-percentil klar", before["overall"]["p90_ready_ms"], after["overall"]["p90_ready_ms"]],
                             ["Median feedback", before["overall"]["median_feedback_ms"], after["overall"]["median_feedback_ms"]],
                             ["90-percentil feedback", before["overall"]["p90_feedback_ms"], after["overall"]["p90_feedback_ms"]]],
                            ["Samlet (ms)", "Før", "Efter"]), ""]
        lines += ["Fuld sideindlæsning:", ""]
        rows = [[path, b["ttfb"], after["page_loads"][path]["ttfb"], b["dcl"], after["page_loads"][path]["dcl"]]
                for path, b in before["page_loads"].items()]
        lines += [table(rows, ["Side", "TTFB før", "TTFB efter", "DOMContentLoaded før", "efter"]), ""]
    for label, path in (("før", a.js_before), ("efter", a.js_after)):
        if path:
            size = js_size(path)
            summary["js_" + label] = size
            lines.append(f"Klient-JavaScript {label}: {size['files']} filer, {size['bytes']:,} byte, "
                         f"{size['gzip_bytes']:,} byte gzip.")
    db_before, db_after = a.dir / "db-before.json", a.dir / "db-after.json"
    if db_before.exists() and db_after.exists():
        b, n = json.loads(db_before.read_text()), json.loads(db_after.read_text())
        rows = sorted(([k, b[k]["median_ms"], n[k]["median_ms"], n[k]["rows"]] for k in b), key=lambda r: -r[1])
        lines += ["", "## Databaseforespørgsler (median, som authenticated med RLS)", "",
                  table(rows, ["Forespørgsel", "Før indeks (ms)", "Efter indeks (ms)", "Rækker"])]
        summary["db"] = {"before": b, "after": n}
    a.output.write_text("\n".join(lines) + "\n")
    (a.output.with_suffix(".json")).write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
