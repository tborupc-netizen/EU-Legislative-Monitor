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
        for key, overall, title in (("navigation_first_visit", "overall_first_visit", "første besøg, tom router-cache"),
                                    ("navigation", "overall", "gentaget besøg inden for 30 s")):
            lines += [f"## Navigation, scenarie {name} ({float(delay) * 2:g} ms ekstra pr. Supabase-kald), {title}", ""]
            rows = []
            for route, b in before[key].items():
                n = after[key][route]
                rows.append([route, b["feedback_ms"], n["feedback_ms"], b["ready_ms"], n["ready_ms"], b["p90_ready_ms"], n["p90_ready_ms"], b["calls"], n["calls"],
                             b["supabase_bytes"], n["supabase_bytes"], b["rsc_bytes"], n["rsc_bytes"]])
            lines.append(table(rows, ["Menuskift", "Feedback før (ms)", "Feedback efter (ms)", "Klar før (ms)",
                                      "Klar efter (ms)", "Klar p90 før", "Klar p90 efter", "Supabase-kald før", "Supabase-kald efter",
                                      "Supabase-byte før", "Supabase-byte efter", "RSC-byte før", "RSC-byte efter"]))
            o_b, o_a = before[overall], after[overall]
            lines += ["", table([["Median klar", o_b["median_ready_ms"], o_a["median_ready_ms"]],
                                 ["90-percentil klar", o_b["p90_ready_ms"], o_a["p90_ready_ms"]],
                                 ["Median feedback", o_b["median_feedback_ms"], o_a["median_feedback_ms"]],
                                 ["90-percentil feedback", o_b["p90_feedback_ms"], o_a["p90_feedback_ms"]]],
                                ["Samlet (ms)", "Før", "Efter"]), ""]
        summary[name] = {"first_visit": {"before": before["overall_first_visit"], "after": after["overall_first_visit"]},
                         "revisit": {"before": before["overall"], "after": after["overall"]}}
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
    b = json.loads((a.dir / "db-before.json").read_text())
    n = json.loads((a.dir / "db-after.json").read_text())
    rows = sorted(([k, b[k]["median_ms"], n[k]["median_ms"], b[k]["rows"], n[k]["rows"]] for k in b),
                  key=lambda r: -r[1])
    lines += ["", "## Databaseforespørgsler (median af 7, som authenticated med RLS)", "",
              table(rows, ["Forespørgsel", "Før (ms)", "Efter (ms)", "Rækker før", "Rækker efter"])]
    summary["db"] = {"before": b, "after": n}
    a.output.write_text("\n".join(lines) + "\n")
    (a.output.with_suffix(".json")).write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
