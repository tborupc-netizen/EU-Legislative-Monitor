"""Phase 6E/7A: the web app against an independent database read, page by page (section 13).

For every case given, the script compares what a signed-in user sees with what PostgreSQL returns:

  documents  every base document over all feed pages, once under each meeting block it is associated
             with and once under "Uden mødetilknytning" if a version has no meeting (no other entries),
             its version count and the versions shown when a row is expanded. Documents without a
             meeting are placed by date between the meetings, in groups "uden-moede|<first base>"
  meetings   one block per case and date (no repeated date), every block of the case, every base
             document of every block, no "possible duplicate" label, and the next meeting in the header

The database side reads the tables and views directly (not through the web app's queries). Results
are written as JSON. Runs against a disposable local Supabase stack; never against production.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from time import monotonic
from urllib.parse import urlparse

import psycopg
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import case_url, identity, login  # noqa: E402

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def database(conn, case):
    bases = {r[0]: r[1] for r in conn.execute(
        "SELECT base_id,version_count FROM public.monitor_documents WHERE case_id=%s", (case,))}
    versions = {}
    for base, version in conn.execute(
            "SELECT base_id,version_id FROM public.monitor_versions WHERE case_id=%s", (case,)):
        versions.setdefault(base, set()).add(version)
    unlinked = {r[0] for r in conn.execute(
        "SELECT DISTINCT base_id FROM public.monitor_unlinked_versions WHERE case_id=%s", (case,))}
    blocks = {r[0]: {"date": r[1], "confidence": r[2], "timing": r[3]} for r in conn.execute(
        "SELECT block_id,meeting_date,confidence,timing FROM public.monitor_meeting_blocks WHERE case_id=%s", (case,))}
    block_docs = {}
    for block, base in conn.execute(
            "SELECT DISTINCT block_id,base_id FROM public.monitor_meeting_block_documents WHERE case_id=%s", (case,)):
        block_docs.setdefault(block, set()).add(base)
    # Independent of the block view: accepted registrations and their dates from the base tables.
    registrations = conn.execute(
        """SELECT count(*), count(DISTINCT meeting_date), count(*) FILTER (WHERE meeting_date IS NULL)
           FROM monitor.relation r JOIN monitor.meeting m USING(meeting_id)
           WHERE r.kind='case_meeting' AND r.case_id=%s AND NOT EXISTS(
             SELECT FROM monitor.relation_review x WHERE x.relation_id=r.relation_id AND x.decision='rejected'
               AND NOT EXISTS(SELECT FROM monitor.relation_review y WHERE y.relation_id=x.relation_id AND y.observed>x.observed))""",
        (case,)).fetchone()
    next_block = conn.execute(
        """SELECT meeting_date FROM public.monitor_meeting_blocks WHERE case_id=%s AND confidence='confirmed'
           AND timing='upcoming_or_today' ORDER BY meeting_date LIMIT 1""", (case,)).fetchone()
    return {"bases": bases, "versions": versions, "unlinked": unlinked, "blocks": blocks, "block_docs": block_docs,
            "registrations": registrations, "next": next_block[0] if next_block else None}


LOOSE = "uden-moede"


def feed_entries(page, on_page=None):
    """Every (meeting group, base) entry on every page of the document feed, in order. The groups of
    documents without a meeting ("uden-moede|<first base>", one per run between meetings) count as LOOSE.
    `on_page` is called on each page, e.g. to expand rows there."""
    seen = []
    number = 1
    while True:
        rows = page.get_by_test_id("document-row")
        expect(rows.first.or_(page.get_by_text(re.compile(r"^Ingen dokumenter (matcher|endnu)\.$")))).to_be_visible()
        seen += [(LOOSE if g.startswith(LOOSE) else g, base) for g, base in page.get_by_test_id("feed-group").evaluate_all(
            """els => els.flatMap(g => [...g.querySelectorAll('[data-testid="document-row"]')]
                 .map(r => [g.dataset.group, r.dataset.base]))""")]
        if on_page:
            on_page()
        nxt = page.get_by_role("button", name="Næste side")
        if not nxt.is_enabled():
            return seen
        number += 1
        nxt.click()
        expect(page.get_by_text(re.compile(rf"^Side {number} af \d+$"))).to_be_visible()


def check_case(page, conn, case, sample=10):
    db = database(conn, case)
    result = {"case": case, "problems": []}
    started = monotonic()
    page.goto(case_url(case, "dokumenter"))
    expect(page.get_by_test_id("document-count")).to_be_visible(timeout=60000)
    loaded = round(monotonic() - started, 1)
    count = int(re.match(r"(\d+)", page.get_by_test_id("document-count").inner_text())[1])
    # Version counts of every row and the expanded versions of a sample, on whichever page they are.
    multi = sorted((b for b, n in db["bases"].items() if n > 1), key=lambda b: (-db["bases"][b], b))
    pending = set(multi[:sample])
    expanded = []

    def expand_here():
        for base in sorted(pending):
            row = page.locator(f'[data-testid="document-row"][data-base="{base}"]').first
            if not row.count():
                continue
            # A document is listed under each of its meetings: every entry carries all its versions.
            expect(row).to_have_attribute("data-versions", str(db["bases"][base]))
            page.get_by_role("button", name="Vis versioner for " + base, exact=True).first.click()
            got = {v.get_attribute("data-version") for v in page.get_by_test_id("version-row").all()}
            if got != db["versions"][base]:
                result["problems"].append({"versions": base, "database": sorted(db["versions"][base]),
                                           "ui": sorted(got)})
            page.get_by_role("button", name="Skjul versioner for " + base, exact=True).first.click()
            pending.discard(base)
            expanded.append(base)

    entries = feed_entries(page, expand_here)
    shown = {base for _, base in entries}
    result["documents"] = {"database_bases": len(db["bases"]), "ui_bases": len(shown), "ui_entries": len(entries),
                           "ui_count_label": count, "page_load_seconds": loaded}
    duplicates = [e for e, n in Counter(entries).items() if n > 1]
    missing = sorted(set(db["bases"]) - shown)
    extra = sorted(shown - set(db["bases"]))
    if duplicates or missing or extra or count != len(db["bases"]):
        result["problems"].append({"documents": {"duplicates": duplicates[:20], "missing": missing[:20],
                                                 "extra": extra[:20]}})
    # Each document sits under exactly the meeting blocks it is associated with, and without a meeting
    # only when a version has none.
    # A document under a confirmed block is not repeated under a probable or possible one (web/lib/feed.ts).
    firm = {base for block, bases in db["block_docs"].items()
            if db["blocks"].get(block, {}).get("confidence") == "confirmed" for base in bases}
    want = {(block, base) for block, bases in db["block_docs"].items() for base in bases
            if db["blocks"].get(block, {}).get("confidence") == "confirmed" or base not in firm}
    want |= {(LOOSE, base) for base in db["unlinked"]}
    got = set(entries)
    if got != want:
        result["problems"].append({"meeting_groups": {"missing": sorted(want - got)[:20],
                                                      "extra": sorted(got - want)[:20]}})
    result["documents"]["expanded_checked"] = len(expanded)
    if pending:
        result["problems"].append({"versions_not_found": sorted(pending)})
    loose = [base for group, base in entries if group == LOOSE]
    result["documents"]["without_meeting"] = {"database": len(db["unlinked"]), "ui": len(loose)}
    if set(loose) != db["unlinked"]:
        result["problems"].append({"without_meeting": {"missing": sorted(db["unlinked"] - set(loose))[:20],
                                                       "extra": sorted(set(loose) - db["unlinked"])[:20]}})
    # Meetings: every block, once per date, with all its base documents.
    started = monotonic()
    page.goto(case_url(case, "moeder") + "&alle=1&afholdte=alle")
    expect(page.get_by_role("heading", name="Afholdte møder")).to_be_visible(timeout=60000)
    loaded = round(monotonic() - started, 1)
    rows = page.get_by_test_id("meeting").all()
    ui_blocks = page.get_by_test_id("meeting").evaluate_all("els => els.map(e => e.dataset.block)")
    dated = [b.rsplit("@", 1)[1] for b in ui_blocks if "@undated:" not in b]
    result["meetings"] = {"registrations": db["registrations"][0], "registration_dates": db["registrations"][1],
                          "undated_registrations": db["registrations"][2], "database_blocks": len(db["blocks"]),
                          "ui_blocks": len(ui_blocks), "repeated_dates_in_ui": len(dated) - len(set(dated)),
                          "page_load_seconds": loaded}
    if set(ui_blocks) != set(db["blocks"]) or len(dated) != len(set(dated)):
        result["problems"].append({"meetings": {"missing": sorted(set(db["blocks"]) - set(ui_blocks))[:20],
                                                "extra": sorted(set(ui_blocks) - set(db["blocks"]))[:20]}})
    lost = 0
    for row, block in zip(rows, ui_blocks):
        docs = set(row.get_by_test_id("meeting-document").evaluate_all("els => els.map(e => e.dataset.base)"))
        want = db["block_docs"].get(block, set())
        if docs != want:
            lost += len(want - docs)
            result["problems"].append({"block": block, "missing_documents": sorted(want - docs)[:10],
                                       "extra_documents": sorted(docs - want)[:10]})
    result["meetings"]["lost_document_relations"] = lost
    result["meetings"]["possible_duplicate_labels"] = page.get_by_text("Mulig dublet").count()
    if result["meetings"]["possible_duplicate_labels"]:
        result["problems"].append({"meetings": "possible-duplicate label shown"})
    # The next meeting in the header comes from the same blocks.
    page.goto(case_url(case))
    tile = page.get_by_text("Næste møde", exact=True).locator("..")
    text = tile.inner_text()
    result["next_meeting"] = {"database": db["next"].isoformat() if db["next"] else None, "ui": " ".join(text.split())}
    if db["next"] is None and "Intet planlagt" not in text:
        result["problems"].append({"next_meeting": text})
    if db["next"] is not None and str(db["next"].day) not in text:
        result["problems"].append({"next_meeting": text})
    return result


def run(args):
    if urlparse(args.base_url).hostname not in LOOPBACK or urlparse(args.api).hostname not in LOOPBACK:
        raise SystemExit("Only for a local test stack")
    report = {"cases": []}
    with psycopg.connect(args.database, autocommit=True) as conn, sync_playwright() as p:
        # CI installs Playwright's own Chromium; elsewhere a preinstalled binary can be named.
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM")
        browser = p.chromium.launch(**({"executable_path": executable} if executable else {}))
        context = browser.new_context(base_url=args.base_url, locale="da-DK", viewport={"width": 1400, "height": 1000})
        page = context.new_page()
        page.set_default_timeout(30000)
        with identity(args.api, args.admin_key, conn) as user:
            for case in args.case:
                conn.execute("INSERT INTO public.monitor_watches(user_id,case_id) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                             (user[2], case))
            login(page, user)
            for case in args.case:
                result = check_case(page, conn, case)
                report["cases"].append(result)
                print(case, "OK" if not result["problems"] else f"{len(result['problems'])} PROBLEMS",
                      json.dumps({k: result[k] for k in ("documents", "meetings")}, default=str))
        browser.close()
    report["passed"] = all(not c["problems"] for c in report["cases"])
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str) + "\n")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--api", default=os.environ.get("SUPABASE_API", "http://127.0.0.1:54321"))
    parser.add_argument("--admin-key", default=os.environ.get("MONITOR_TEST_ADMIN_KEY"))
    parser.add_argument("--database", default=os.environ.get("MONITOR_DATABASE_URL"))
    parser.add_argument("--case", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())
