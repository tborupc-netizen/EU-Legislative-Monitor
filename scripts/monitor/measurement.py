"""Collect one observation for all cases. The SQLite database is the cumulative checkpoint."""

import json
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from . import deadline, feeds, pdf, report
from .access import files
from .http import Client
from .model import Batch, Evidence, reference
from .sources import attempt, cellar, council_register, ft_oda, meetings, parlament_at, rss, tracker, wk_lists
from .store import dump
from .studies import CUSTOMS
from .targets import CollectionTarget, SQLiteTarget

COPENHAGEN = ZoneInfo("Europe/Copenhagen")
PRESIDENCIES = {
    2021: ("PT", "SI"),
    2022: ("FR", "CZ"),
    2023: ("SE", "ES"),
    2024: ("BE", "HU"),
    2025: ("PL", "DK"),
    2026: ("CY", "IE"),
    2027: ("LT", "EL"),
}
CUSTOMS_REFERENCE = "https://data.consilium.europa.eu/doc/document/ST-10461-2025-INIT/en/pdf"


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS measurements (
               run INTEGER PRIMARY KEY, observed TEXT NOT NULL, local_day TEXT, complete INTEGER, summary TEXT)""")


def semester(day):
    if not day or len(day) < 7:
        return "undated"
    year = int(day[:4])
    half = int(day[5:7]) > 6
    countries = PRESIDENCIES.get(year, ("?", "?"))
    return f"{year}-H{1 + half} {countries[half]}"


def case_summary(store, view, case, today):
    result = report.coverage(view, case, today)
    versions = report.case_versions(view, case)
    meeting_rows = []
    attached = set()
    bodies, periods, confidence, month_docs, month_meetings = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    for row in report.relations(view, "case_meeting", case):
        key = row["right"]
        m = view["meeting"][key]
        body = m.get("body") or meetings.body_name(m.get("title", "")) or m.get("title", "Unknown")
        day = m["date"]
        timing = (
            "cancelled"
            if m.get("status") == "cancelled"
            else "past"
            if day < today.isoformat()
            else "upcoming_or_today"
        )
        docs = {
            r["right"]: r["confidence"]
            for r in report.relations(view, "meeting_document", key)
            if r["right"] in versions
        }
        attached.update(docs)
        bodies[f"{day[:4]} / {body}"] += 1
        periods[semester(day)] += 1
        month_meetings[day[:7]] += 1
        confidence[timing + " / " + row["confidence"]] += 1
        meeting_rows.append(
            {
                "id": key,
                "date": day,
                "body": body,
                "confidence": row["confidence"],
                "timing": timing,
                "documents": docs,
                "evidence": row["evidence"],
            }
        )
    version_periods, years, docs_by_source = Counter(), Counter(), defaultdict(set)
    for key, d in versions.items():
        day = d.get("date", "")
        version_periods[semester(day)] += 1
        years[str(d["year"])] += 1
        if day:
            month_docs[day[:7]] += 1
        for evidence in d["evidence"]:
            docs_by_source[evidence["source"]].add(key)
    exclusive = {
        s: sorted(d for d in docs if sum(d in items for items in docs_by_source.values()) == 1)
        for s, docs in docs_by_source.items()
    }
    entries = {
        r["key"]: r
        for r in store.db.execute("""SELECT i.*,count(p.page) AS pages,count(nullif(p.text,'')) AS text_pages,
               coalesce(sum(length(cast(p.text AS blob))),0) AS text_bytes
               FROM indexed i LEFT JOIN pages p ON p.key=i.key GROUP BY i.key""")
    }
    index_states, pages, text_bytes, indexed_docs = Counter(), Counter(), 0, set()
    eligible, text_pages = Counter(), Counter()
    for key, lang in files(view).items():
        if lang["document"] not in versions or lang["language"] not in ("da", "en"):
            continue
        r = entries.get(key)
        status = r["status"] if r else "pending" if lang.get("url") else "no_verified_release"
        index_states[status] += 1
        if lang.get("url") and not lang.get("part"):
            eligible[lang["language"]] += 1
        if r:
            pages[lang["language"]] += r["pages"]
            text_pages[lang["language"]] += r["text_pages"]
            text_bytes += r["text_bytes"]
            if r["text_bytes"]:
                indexed_docs.add(lang["document"])
    families = defaultdict(set)
    for name, versions_found in docs_by_source.items():
        families["law_tracker" if name in ("tracker", "tracker_xml") else name].update(versions_found)
    family_bases = {s: {versions[k]["base"] for k in keys} for s, keys in families.items()}

    def only(groups):
        return {
            s: sorted(k for k in values if sum(k in others for others in groups.values()) == 1)
            for s, values in groups.items()
        }

    result.update(
        family_versions={s: len(v) for s, v in families.items()},
        family_bases={s: len(v) for s, v in family_bases.items()},
        exclusive_family_versions=only(families),
        exclusive_family_bases=only(family_bases),
    )
    result.update(
        meetings_by_body_year=dict(bodies),
        meetings_by_presidency=dict(periods),
        meetings_by_time_confidence=dict(confidence),
        meeting_records=meeting_rows,
        versions_by_year=dict(years),
        versions_by_presidency=dict(version_periods),
        months={
            m: {"meetings": month_meetings[m], "versions": month_docs[m]}
            for m in sorted(set(month_docs) | set(month_meetings))
        },
        source_versions={s: len(v) for s, v in docs_by_source.items()},
        exclusive_versions=exclusive,
        versions_without_meeting=sorted(versions.keys() - attached),
        pdf_states=dict(index_states),
        eligible_languages=dict(eligible),
        indexed_versions=len(indexed_docs),
        pages_by_language=dict(pages),
        text_pages_by_language=dict(text_pages),
        page_text_bytes=text_bytes,
    )
    return result


def drop_dangling(batch, prior):
    """Relations must point to known versions and meetings; PostgreSQL enforces this, SQLite does not.
    A relation to an unknown endpoint would make the whole publication fail, so it is dropped and
    recorded as a source problem instead. Returns the dropped relation keys."""
    versions = set(prior["version"]) | {key for kind, key, _, _ in batch.facts if kind == "version"}
    meetings = set(prior["meeting"]) | {key for kind, key, _, _ in batch.facts if kind == "meeting"}
    events = set(prior["event"]) | {key for kind, key, _, _ in batch.facts if kind == "event"}
    facts, times, dropped = [], {}, []
    for index, fact in enumerate(batch.facts):
        kind, key, ev, data = fact
        if kind == "relation":
            rel, left, right = data["relation"], data["left"], data["right"]
            missing = (
                (rel in ("case_document", "meeting_document", "event_document") and right not in versions)
                or (rel == "case_meeting" and right not in meetings)
                or (rel == "meeting_document" and left not in meetings)
                or (rel == "event_document" and left not in events)
            )
            if missing:
                dropped.append(key)
                batch.check(ev.source, ev.url, "failed", error="Relation to an unknown endpoint dropped",
                            relation=rel, left=left, right=right)
                continue
        if index in batch.fact_times:
            times[len(facts)] = batch.fact_times[index]
        facts.append(fact)
    batch.facts[:] = facts
    batch.fact_times.clear()
    batch.fact_times.update(times)
    return dropped


def collect(
    store,
    output_dir,
    limit,
    historical=False,
    *,
    target: CollectionTarget | None = None,
    priority_cases=(),
    priority_limit=0,
    register=None,
    parliament_at=None,
    wk=None,
):
    """`register` is a RegisterSettings, `parliament_at` an AtSettings and `wk` a WkSettings. None
    (phase 1B) leaves the source out entirely; a disabled setting records only that it is switched off."""
    target = target or SQLiteTarget()
    studies = target.studies()
    if not studies:
        return {"status": "no_active_cases", "cases": {}}
    start = monotonic()
    setup(store.db)
    batch = Batch()
    local = datetime.fromisoformat(batch.observed).astimezone(COPENHAGEN).date()
    client = Client(batch)
    prior = store.view()
    known = {}
    aliases = {m[f]: key for key, m in prior["meeting"].items() for f in ("url", "guid") if m.get(f)}
    phases = {}

    def read_source(read):
        started = monotonic()
        results = {}
        lane = Client(Batch(observed=batch.observed))
        for case in studies:
            part = lane.batch = Batch(observed=batch.observed)
            read(part, lane, case)
            results[case] = part
        return results, round(monotonic() - started, 3)

    def read_tracker(part, lane, case):
        attempt(part, "tracker", "https://law-tracker.europa.eu/notice/timeline",
                tracker.timeline, part, lane, case)

    # The two adapters take the procedure number as input, contact different services and produce
    # independent observations. One serial client per service retains its request spacing and retry
    # policy. Merge by case and source in the original order before identity checks or matching.
    with ThreadPoolExecutor(max_workers=2) as pool:
        reading_tracker = pool.submit(read_source, read_tracker)
        reading_cellar = pool.submit(read_source, cellar.collect)
        tracked, phases["law_tracker"] = reading_tracker.result()
        deposited, phases["cellar"] = reading_cellar.result()
    # The following serial client can reach these hosts again (historical Tracker XML and WK
    # discovery). Keep the original minimum spacing across the change of client.
    client.last = monotonic()
    phases["optional_identity_sources"] = 0.0
    for case, study in studies.items():
        start_checks = len(batch.checks)
        for part in (tracked[case], deposited[case]):
            batch.facts.extend(part.facts)
            batch.captured.update(part.captured)
            batch.checks.extend(part.checks)
        started = monotonic()
        if historical and case == CUSTOMS:
            attempt(
                batch,
                "tracker_xml",
                "https://law-tracker.europa.eu/notice/export",
                tracker.xml_identifiers,
                batch,
                client,
                case,
            )
        identities = {
            v["celex"] for k, key, _, v in batch.facts if k == "case" and key == case and v.get("celex")
        }
        if study.celex and identities != {study.celex}:
            batch.check(
                "identity", cellar.ENDPOINT, "failed", expected=study.celex, actual=sorted(identities)
            )
        if study.com:
            coms = {
                v["commission_reference"]
                for kind, key, _, v in batch.facts
                if kind == "case" and key == case and v.get("commission_reference")
            }
            if not any(reference(code).base == reference(study.com).base for code in coms):
                batch.check(
                    "identity", cellar.ENDPOINT, "failed", expected=study.com, actual=sorted(coms)
                )
        if ft_oda.enabled():
            # The eu.dk status sheet of the case's Commission proposal (one ODA request per case).
            com = next((v["commission_reference"] for k, key, _, v in batch.facts
                        if k == "case" and key == case and v.get("commission_reference")),
                       prior["case"].get(case, {}).get("commission_reference") or study.com)
            attempt(batch, ft_oda.SOURCE, ft_oda.ROOT, ft_oda.collect, batch, client, case, com)
        phases["optional_identity_sources"] += monotonic() - started
        for check in batch.checks[start_checks:]:
            check["case"] = case
        known[case] = {
            r["right"]
            for r in report.relations(prior, "case_document", case)
            if r["confidence"] == "confirmed"
        }
        known[case].update(
            v["right"]
            for k, _, _, v in batch.facts
            if k == "relation"
            and v["relation"] == "case_document"
            and v["left"] == case
            and v["confidence"] == "confirmed"
        )
    doc = reference("ST 10461 2025 INIT")
    if doc.key in known.get(CUSTOMS, set()):
        # Published link supplied with the historical control and checked on 29 November.
        ev = Evidence(
            "reference_pdf",
            CUSTOMS_REFERENCE,
            "p.2",
            "Published Council PDF, dated retrieval of the reference",
        )
        batch.captured[CUSTOMS_REFERENCE] = "2026-11-29T22:06:07+00:00"
        batch.document(doc, ev, access="public")
        batch.language(doc, "en", ev, "public", url=CUSTOMS_REFERENCE)
    started = monotonic()
    for name, path in rss.FEEDS.items():
        url = rss.ROOT + path
        try:
            xml = rss.observe(batch, client, name)
            for case, study in studies.items():
                attempt(
                    batch,
                    "rss",
                    url,
                    rss.project,
                    batch,
                    xml,
                    name,
                    case,
                    study.terms,
                    study.bodies,
                    known[case],
                    aliases,
                    local,
                )
        except (ValueError, OSError, SyntaxError) as exc:
            batch.check("rss", url, "failed", feed=name, error=str(exc))
    rss_progress = None
    if inbox := getattr(target, "project_rss_inbox", None):
        rss_progress = inbox(batch, studies, known, prior, store.db)
    phases["council_rss"] = monotonic() - started
    started = monotonic()
    register_outcome = None
    if register is not None:
        register_outcome = council_register.collect(
            batch, store, studies, known, register, view=prior, priority_cases=priority_cases
        )
    phases["register"] = monotonic() - started
    titles = {c: prior["case"].get(c, {}).get("title", "") for c in studies}
    titles.update({key: v["title"] for kind, key, _, v in batch.facts
                   if kind == "case" and key in studies and v.get("title")})
    started = monotonic()
    at_outcome = None
    if parliament_at is not None:
        # The date of each case's Commission proposal (its earliest confirmed COM/JOIN document).
        dates = {k: v.get("date") for k, v in prior["version"].items()}
        dates.update({key: v.get("date") for kind, key, _, v in batch.facts if kind == "version" and v.get("date")})
        starts = {case: min((dates[k] for k in known[case] if k.split()[0] in ("COM", "JOIN") and dates.get(k)),
                            default=None) for case in studies}
        try:
            at_outcome = parlament_at.collect(
                batch, store, studies, known, parliament_at, titles=titles, priority_cases=priority_cases,
                starts=starts,
            )
            if at_outcome.status in ("blocked", "partial"):
                batch.check("parlament_at_run", parlament_at.ROOT, at_outcome.status, error=at_outcome.reason)
        except Exception as error:  # noqa: BLE001 - a supplementary source never stops the daily run
            batch.check("parlament_at_run", parlament_at.ROOT, "failed", error=f"{type(error).__name__}: {error}"[:500])
    phases["austrian_parliament"] = monotonic() - started
    started = monotonic()
    wk_outcome, wk_years = None, {}
    if wk is not None:
        council = {}
        for case in studies:
            details = [prior["case"].get(case, {})] + [v for kind, key, _, v in batch.facts
                                                      if kind == "case" and key == case]
            council[case] = [p.get("value") for d in details for i in d.get("institutions") or []
                             if i.get("header") == "Council of the European Union"
                             for p in i.get("properties") or [] if p.get("value")]
            # The bodies of the case's confirmed meetings name the working party's configuration
            # ("... (Public Procurement)"); only the order in which lists are read depends on it.
            council[case] += [prior["meeting"].get(r["right"], {}).get("body") or ""
                              for r in report.relations(prior, "case_meeting", case) if r["confidence"] == "confirmed"]
        try:
            feed_rows = target.wk_list_feed() if wk.mode != "off" and hasattr(target, "wk_list_feed") else ()
            # A stopped Austrian source does not prevent CELLAR, the saved feeds or PDFs from working.
            blocked = parliament_at is not None and (at_outcome is None or at_outcome.status == "blocked")
            at_rows, wk_years = ([], {}) if wk.mode == "off" or blocked else wk_lists.at_discovery(
                batch, store, parliament_at, studies, datetime.fromisoformat(batch.observed))
            wk_outcome = wk_lists.collect(batch, store, studies, titles, client, wk, view=prior,
                                          feed_rows=feed_rows, at_rows=at_rows, bodies=council)
        except Exception as error:  # noqa: BLE001 - a supplementary source never stops the daily run
            wk_years = {}
            batch.check("wk_list_run", wk_lists.CELLAR, "failed", error=f"{type(error).__name__}: {error}"[:500])
    phases["historic_wk_lists"] = monotonic() - started
    started = monotonic()
    for case in studies:
        meetings.from_events(batch, case)
    drop_dangling(batch, prior)

    def source_state(db):
        # The RSS archive position and the Austrian queue are written in the same transaction as the
        # facts they produced, and published with them or not at all.
        if rss_progress:
            rss_progress.save(db)
        if at_outcome and at_outcome.queue is not None:
            parlament_at.save_queue(db, at_outcome.queue)
        if wk_outcome and wk_outcome.status != "disabled":
            wk_lists.save(db, wk_outcome)
            wk_lists.save_at(db, wk_years)

    phases["meeting_projection"] = monotonic() - started
    started = monotonic()
    run, changes = store.apply(batch, hook=source_state)
    if register_outcome and register_outcome.state:
        council_register.save_state(store.db, register_outcome.state)
    phases["local_checkpoint_update"] = monotonic() - started
    started = monotonic()
    first = {c: studies[c] for c in priority_cases if c in studies}
    if first and priority_limit:
        # A newly requested case gets its own bounded initial batch before the shared rotation.
        pdf.auto_index(store, client, first, priority_limit)
    pdf.auto_index(store, client, studies, limit)
    phases["pdf_headers"] = monotonic() - started
    started = monotonic()
    if deadline.expired():
        # One visible problem per run; the sources record what they left queued.
        batch.check("time_budget", "", "partial", error=deadline.REASON)
    with store.db:
        windows = [feeds.window(store.db, feed, observed) for feed, observed, _ in batch.feed_windows]
        feed_disclosure = feeds.across_feeds(store.db, run)
        store.db.execute("UPDATE runs SET checks=? WHERE id=?", (dump(batch.checks), run))
    view = store.view()
    cases = {case: case_summary(store, view, case, local) for case in studies}
    problems = [
        c
        for c in batch.checks
        if c["status"]
        in ("failed", "blocked", "partial", "download_error", "extract_error", "partial_text", "no_text")
    ]
    gaps = [f"{w['feed']}: {i}" for w in windows for i in w["issues"]]
    if len(windows) != 2:
        gaps.append("missing_document_feed")
    # Source discrepancies are visible even on a day when all feeds and reconciliation ran.
    complete = (
        len(windows) == 2
        and not gaps
        and all(
            any(
                c.get("case") == case
                and c["source"] == source
                and c["status"] == "parsed"
                and (source != "cellar" or c.get("query") == "identity")
                for c in batch.checks
            )
            for case in studies
            for source in ("tracker", "cellar")
        )
        and not any(
            c["source"] in ("identity", "cellar", "tracker", "rss")
            and c["status"] in ("failed", "partial", "blocked")
            for c in problems
        )
    )
    http_attempts = defaultdict(lambda: {"attempts": 0, "elapsed_s": 0.0, "failed": 0})
    for check in batch.checks:
        if "elapsed_s" in check and check["status"] in ("received", "redirected", "retry", "failed"):
            entry = http_attempts[check["source"]]
            entry["attempts"] += 1
            entry["elapsed_s"] += check["elapsed_s"]
            entry["failed"] += check["status"] in ("retry", "failed")
    for entry in http_attempts.values():
        entry["elapsed_s"] = round(entry["elapsed_s"], 3)
    pdf_checks = [c for c in batch.checks if c["source"] == "pdf" and "pages" in c]
    summary = {
        "observed": batch.observed,
        "local_day": local.isoformat(),
        "run": run,
        "complete": complete,
        "cases": cases,
        "automation_run": os.environ.get("GITHUB_RUN_ID"),
        "automation_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "changes": dict(Counter(c[0] for c in changes)),
        "gaps": gaps,
        "sources": [c for c in batch.checks if c["status"] not in ("received", "retry")],
        "http": [c for c in batch.checks if "http" in c],
        "problems": problems,
        "resources": {
            "elapsed_s": round(monotonic() - start, 2),
            "http_attempts": dict(http_attempts),
            "pdf_files": len(pdf_checks),
            "pdf_bytes": sum(c["bytes"] for c in pdf_checks),
            "pdf_elapsed_s": round(sum(c["elapsed_s"] for c in pdf_checks), 2),
            "pdf_cpu_s": round(sum(c["poppler_cpu_s"] for c in pdf_checks), 2),
            "pdf_pages": sum(c["pages"] for c in pdf_checks),
            # Danish copies not downloaded because the English copy gives the header (scripts.monitor.pdf).
            "pdf_not_needed": sum(
                c.get("copies", 0) for c in batch.checks if c["source"] == "pdf" and c["status"] == "not_needed"
            ),
        },
    }
    if register_outcome:
        summary["register"] = register_outcome.summary()
    if at_outcome:
        summary["parliament_at"] = at_outcome.summary()
    if wk_outcome:
        summary["wk_lists"] = wk_outcome.summary()
    compact = {k: v for k, v in summary.items() if k not in ("sources", "cases", "problems", "http")}
    compact["cases"] = {
        case: {
            k: r[k]
            for k in (
                "bases",
                "versions",
                "version_access",
                "meetings",
                "case_meeting_confidence",
                "indexed_versions",
                "text_pages_by_language",
            )
        }
        for case, r in cases.items()
    }
    compact["feed_counts"] = {w["feed"]: w["entries"] for w in windows}
    with store.db:
        store.db.execute(
            "INSERT INTO measurements VALUES (?,?,?,?,?)",
            (run, batch.observed, local.isoformat(), complete, dump(compact)),
        )
    summary["resources"]["database_bytes"] = (
        store.db.execute("PRAGMA page_count").fetchone()[0]
        * store.db.execute("PRAGMA page_size").fetchone()[0]
    )
    summary["feeds"] = windows
    summary["feed_disclosure"] = feed_disclosure
    summary["history"] = [
        json.loads(r[0]) for r in store.db.execute("SELECT summary FROM measurements ORDER BY observed")
    ]
    days = {
        r["local_day"]
        for r in summary["history"]
        if datetime.fromisoformat(r["local_day"]).weekday() < 5
    }
    summary["observed_weekdays"] = sorted(days)
    summary["complete_weekdays"] = sorted(
        {r["local_day"] for r in summary["history"] if r["complete"] and r["local_day"] in days}
    )
    phases["coverage_report"] = monotonic() - started
    started = monotonic()
    if publication := target.publish(store):
        summary["publication"] = publication
    phases["database_publication"] = monotonic() - started
    summary["phases_s"] = {name: round(value, 3) for name, value in phases.items()}
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "measurement.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    (folder / "report.md").write_text(markdown(summary))
    (folder / "comparison.json").write_text(
        json.dumps(comparison(summary), ensure_ascii=False, indent=2) + "\n"
    )
    return summary


def comparison(data):
    """Portable case comparison without full texts, raw feed members or repeated source URLs."""
    keys = (
        "bases",
        "versions",
        "version_access",
        "languages",
        "eligible_languages",
        "family_bases",
        "family_versions",
        "exclusive_family_bases",
        "exclusive_family_versions",
        "source_versions",
        "meetings_by_body_year",
        "meetings_by_time_confidence",
        "meetings_by_presidency",
        "versions_by_year",
        "versions_by_presidency",
        "months",
        "versions_without_meeting",
        "no_meeting_bases",
        "pdf_states",
        "indexed_versions",
        "text_pages_by_language",
        "pages_by_language",
        "page_text_bytes",
    )
    cases = {}
    for case, records in data["cases"].items():
        cases[case] = {key: records[key] for key in keys}
        cases[case]["confirmed_meetings"] = [
            {k: r[k] for k in ("id", "date", "body", "documents")}
            for r in records["meeting_records"]
            if r["confidence"] == "confirmed"
        ]
    return {
        "observed": data["observed"],
        "local_day": data["local_day"],
        "complete_weekdays": data["complete_weekdays"],
        "cases": cases,
        "resources": data["resources"],
        "feeds": [
            {
                k: r[k]
                for k in ("feed", "observed", "previous", "entries", "unique_guids", "overlap", "issues")
            }
            for r in data["feeds"]
        ],
    }


def markdown(data):
    lines = [
        "# Daglig måling",
        "",
        f"Observeret {data['observed']}. Dansk måledato {data['local_day']}.",
        f"Hverdage med observationer: {len(data['observed_weekdays'])}. Hverdage med fuld afstemning: {len(data['complete_weekdays'])}.",
        "",
        "| Sag | Grunddokumenter | Versioner | Møderegistreringer | Versioner uden møde | Versioner med dokumenthoved | Dokumenthoveder DA / EN |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for case, r in data["cases"].items():
        pages = r["pages_by_language"]
        lines.append(
            f"| {case} | {r['bases']} | {r['versions']} | {len(r['meeting_records'])} | {len(r['versions_without_meeting'])} | {r['indexed_versions']} | {pages.get('da', 0)} / {pages.get('en', 0)} |"
        )
    lines.extend(
        [
            "",
            "| Sag | Offentlig | Delvis | Ikke-offentlig | Uafklaret | Afventer dokumenthoved | PDF-fejl |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for case, r in data["cases"].items():
        a, idx = r["version_access"], r["pdf_states"]
        cells = [a.get(k, 0) for k in ("public", "partial", "not_public", "unknown")]
        cells.extend((idx.get("pending", 0), idx.get("download_error", 0) + idx.get("extract_error", 0)))
        lines.append("| " + " | ".join([case, *map(str, cells)]) + " |")
    lines.extend(["", "| Feed | Poster | Overlap | Nye GUID’er i vinduet |", "|---|---:|---:|---:|"])
    for w in data["feeds"]:
        lines.append(
            f"| {w['feed']} | {w['entries']} | {w['overlap'] if w['previous'] else 'Første observation'} | {len(w['new_to_window'])} |"
        )
    lines.extend(["", "## Dækning og kildefejl", ""])
    issues = [
        *data["gaps"],
        *(
            f"{c['source']} {c.get('case', '')} {c.get('query', '')} — {c.get('error', c['status'])}"
            for c in data["problems"]
        ),
    ]
    lines.extend("- " + msg for msg in issues or ["Ingen registrerede fejl ved denne måling."])
    # Warnings are not errors: a late RSS poll was still read and compared (scripts/backend/rss_inbox.py).
    delayed = {c.get("feed") or c["url"] for c in data.get("sources", []) if c["status"] == "delayed"}
    if delayed:
        lines.append(f"- Advarsel: forsinket RSS-aflæsning (delayed_poll) på {len(delayed)} kanaler. "
                     "Vinduerne er læst og sammenlignet; huller i arkivet ville stå som fejl ovenfor.")
    res = data["resources"]
    lines.extend(
        [
            "",
            (
                f"SQLite {res['database_bytes']:,} byte. Målingen tog {res['elapsed_s']} s. "
                f"PDF-batchen hentede {res['pdf_files']} filer ({res['pdf_bytes']:,} byte) og gemte "
                f"{res['pdf_pages']} dokumenthoveder (første side). "
                f"{res.get('pdf_not_needed', 0)} danske kopier blev ikke hentet, fordi den engelske kopi "
                "giver dokumenthovedet."
            ),
            "",
            "De enkelte GUID’er, kildeoplyste datoer, kildebeviser og mødernes dokumentversioner findes i measurement.json.",
        ]
    )
    return "\n".join(lines) + "\n"
