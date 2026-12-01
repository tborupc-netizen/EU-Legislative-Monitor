"""Data quality comparison between the Council register and the supplementary sources.

Works on any collector checkpoint. Categories are reported separately. A coverage percentage is never
computed: neither the register (when it was not completely observed) nor the supplementary sources are
a verified total.
"""

import json
from collections import Counter, defaultdict

from .report import case_versions, relations

FAMILIES = {
    "register": "register",
    "tracker": "law_tracker",
    "tracker_xml": "law_tracker",
    "cellar": "cellar",
    "rss": "rss",
    "meeting": "meeting_pages",
    "calendar": "meeting_pages",
    "eurlex": "eurlex",
    "reference_pdf": "reference_pdf",
}
NAMES = {
    "register": "Rådets register",
    "law_tracker": "EU Law Tracker",
    "cellar": "CELLAR",
    "rss": "Rådets RSS",
    "meeting_pages": "Mødesider",
    "eurlex": "EUR-Lex",
    "reference_pdf": "Kontrolreference",
    "supplementary": "Supplerende kilder samlet",
}
SERIES = ("ST", "WK", "CM")


def family(source):
    return FAMILIES.get(source, source)


def kinds(version):
    tokens = version.split()
    found = {t for t in tokens if t in ("INIT", "REV", "ADD", "COR", "EXT", "AMD")}
    if not found:
        found = {"COMMISSION/" + (tokens[-1] if tokens else "?")}
    if len([t for t in tokens if t in ("REV", "ADD", "COR", "EXT", "AMD")]) > 1:
        found.add("COMBINED")
    return found


def register_status(db, case):
    try:
        row = db.execute(
            "SELECT complete,last_full,last_checked,total FROM register_queries WHERE case_id=? AND query=?",
            (case, "procedure:" + case),
        ).fetchone()
    except Exception:  # The table exists only after the register has run once.
        row = None
    if not row:
        return {"observed": False, "complete": False, "last_full": None, "last_checked": None, "total": None}
    return {
        "observed": True,
        "complete": bool(row[0]),
        "last_full": row[1],
        "last_checked": row[2],
        "total": row[3],
    }


def compare(store, view, case):
    versions = case_versions(view, case)
    by_family = defaultdict(set)
    for key, d in versions.items():
        for e in d["evidence"]:
            by_family[family(e["source"])].add(key)
    supplementary = set().union(*(v for f, v in by_family.items() if f != "register")) if by_family else set()
    registered = by_family.get("register", set())
    families = {**by_family, "supplementary": supplementary}

    def bases(keys):
        return {versions[k]["base"] for k in keys}

    def series(keys):
        c = Counter(versions[k].get("series", "?") for k in keys)
        return {s: c.get(s, 0) for s in SERIES} | {"other": sum(v for s, v in c.items() if s not in SERIES)}

    def components(keys):
        c = Counter()
        for k in keys:
            c.update(kinds(versions[k]["version"]))
        return dict(sorted(c.items()))

    def access(keys):
        c = Counter(versions[k]["access"] for k in keys)
        return {s: c.get(s, 0) for s in ("public", "partial", "not_public", "unknown")}

    languages = defaultdict(Counter)
    pdf_links = defaultdict(Counter)
    for key, lang in view["language"].items():
        if lang["document"] not in versions or lang["language"] not in ("da", "en"):
            continue
        for f in {family(e["source"]) for e in lang["evidence"]}:
            languages[f][lang["language"]] += 1
            if lang.get("url"):
                pdf_links[f][lang["language"]] += 1
        if any(family(e["source"]) != "register" for e in lang["evidence"]):
            languages["supplementary"][lang["language"]] += 1
            if lang.get("url"):
                pdf_links["supplementary"][lang["language"]] += 1
    editions = {k for k, v in view["language"].items() if v["document"] in versions}
    changes = [
        {"run": r[0], "type": r[1], "key": r[2], "old": json.loads(r[3]), "new": json.loads(r[4])}
        for r in store.db.execute(
            "SELECT run,type,key,old,new FROM changes WHERE type IN ('access_changed','language_access_changed')"
        )
        if r[2] in versions or r[2] in editions
    ]
    meetings = {r["right"]: r["confidence"] for r in relations(view, "case_meeting", case)}
    meeting_links = [
        r for r in relations(view, "meeting_document") if r["left"] in meetings and r["right"] in versions
    ]
    uncertain = sorted(
        (
            {
                "version": r["right"],
                "confidence": r["confidence"],
                "sources": sorted({e["source"] for e in r["evidence"]}),
                "basis": sorted({e["basis"] for e in r["evidence"]}),
            }
            for r in relations(view, "case_document", case)
            if r["confidence"] != "confirmed"
        ),
        key=lambda x: x["version"],
    )
    other_cases = {
        k: sorted(set(d.get("register_procedures", [])) - {case})
        for k, d in versions.items()
        if set(d.get("register_procedures", [])) - {case}
    }
    without_file = sorted(k for k in registered if not versions[k].get("register_procedures"))
    status = register_status(store.db, case)
    comparable = status["observed"] and status["complete"]
    return {
        "case": case,
        "register": status,
        "comparison_basis": (
            "Komplet registersøgning på sagsnummeret" if comparable
            else "Registeret er ikke observeret fuldstændigt for sagen. Kildeunikke lister er derfor ikke beregnet."
        ),
        "bases": {f: len(bases(v)) for f, v in families.items()},
        "versions": {f: len(v) for f, v in families.items()},
        "series_versions": {f: series(v) for f, v in families.items()},
        "series_bases": {
            f: {s: len({versions[k]["base"] for k in v if versions[k].get("series") == s}) for s in SERIES}
            for f, v in families.items()
        },
        "components": {f: components(v) for f, v in families.items()},
        "access": {"resolved": access(versions), **{f: access(v) for f, v in families.items()}},
        "not_public_versions": sorted(k for k, d in versions.items() if d["access"] == "not_public"),
        "access_changes": changes,
        "meetings": {
            "registrations": len(meetings),
            "confidence": dict(Counter(meetings.values())),
            "versions_with_confirmed_meeting": len({r["right"] for r in meeting_links if r["confidence"] == "confirmed"}),
            "versions_with_register_meeting_date": sum(1 for d in versions.values() if d.get("register_meeting_date")),
        },
        "languages": {f: dict(c) for f, c in languages.items()},
        "pdf_links": {f: dict(c) for f, c in pdf_links.items()},
        "only_register": (
            {"bases": sorted(bases(registered) - bases(supplementary)), "versions": sorted(registered - supplementary)}
            if comparable else None
        ),
        "only_supplementary": (
            {"bases": sorted(bases(supplementary) - bases(registered)), "versions": sorted(supplementary - registered)}
            if comparable else None
        ),
        "uncertain_case_links": uncertain,
        "register_rows_with_other_cases": other_cases,
        "register_rows_without_case_number": without_file,
    }


def markdown(results, observed):
    lines = ["# Datakvalitet: Rådets register og de supplerende kilder", "", f"Checkpoint observeret {observed}.", ""]
    for r in results:
        reg = r["register"]
        lines += [
            f"## {r['case']}",
            "",
            f"Registerstatus: {'komplet sagssøgning' if reg['complete'] else 'delvis sagssøgning' if reg['observed'] else 'ikke observeret'}"
            + (f", senest fuldt gennemløbet {reg['last_full']}" if reg.get("last_full") else "")
            + f". {r['comparison_basis']}",
            "",
            "| Kilde | Grunddokumenter | Versioner | ST / WK / CM / øvrige (versioner) | Offentlig / delvis / ikke-offentlig / uafklaret | DA / EN udgaver | DA / EN PDF-link |",
            "|---|---:|---:|---|---|---|---|",
        ]
        for f in sorted(r["versions"], key=lambda f: (f == "supplementary", f)):
            s, a = r["series_versions"][f], r["access"][f]
            lang, pdf = r["languages"].get(f, {}), r["pdf_links"].get(f, {})
            lines.append(
                f"| {NAMES.get(f, f)} | {r['bases'][f]} | {r['versions'][f]} | "
                f"{s['ST']} / {s['WK']} / {s['CM']} / {s['other']} | "
                f"{a['public']} / {a['partial']} / {a['not_public']} / {a['unknown']} | "
                f"{lang.get('da', 0)} / {lang.get('en', 0)} | {pdf.get('da', 0)} / {pdf.get('en', 0)} |"
            )
        m = r["meetings"]
        lines += [
            "",
            f"Versioner pr. komponent (alle kilder): {json.dumps(r['components'].get('supplementary', {}), ensure_ascii=False)}.",
            f"Ikke-offentlige versioner efter samlet vurdering: {len(r['not_public_versions'])}. "
            f"Registrerede ændringer i offentlighed: {len(r['access_changes'])}.",
            f"Møderegistreringer: {m['registrations']} ({json.dumps(m['confidence'], ensure_ascii=False)}). "
            f"Versioner med bekræftet møderelation: {m['versions_with_confirmed_meeting']}. "
            f"Versioner med mødedato i registeret: {m['versions_with_register_meeting_date']}.",
            f"Usikre sagstilknytninger: {len(r['uncertain_case_links'])}. "
            f"Registerposter med flere sager: {len(r['register_rows_with_other_cases'])}. "
            f"Registerposter uden sagsnummer: {len(r['register_rows_without_case_number'])}.",
        ]
        if r["only_register"] is None:
            lines.append("Dokumenter kun i registeret / kun i de supplerende kilder: ikke beregnet uden komplet registersøgning.")
        else:
            lines.append(
                f"Kun i registeret: {len(r['only_register']['bases'])} grunddokumenter, {len(r['only_register']['versions'])} versioner. "
                f"Kun i de supplerende kilder: {len(r['only_supplementary']['bases'])} grunddokumenter, "
                f"{len(r['only_supplementary']['versions'])} versioner."
            )
        lines.append("")
    lines.append("Ingen dækningsprocent er beregnet. Ingen af kilderne er et verificeret fuldstændigt sammenligningsgrundlag.")
    return "\n".join(lines) + "\n"
