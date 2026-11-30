"""Run Chromium against the production build, real Supabase Auth and an imported checkpoint."""

import argparse
import json
import os
import re
import secrets
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from playwright.sync_api import expect, sync_playwright
from psycopg.conninfo import conninfo_to_dict

CASES = ("2026/0265(COD)", "2021/0106(COD)", "2023/0156(COD)")
CUSTOMS = CASES[2]
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@contextmanager
def identity(api, admin_key, conn):
    email = f"test-{uuid4().hex[:12]}@example.org"
    password = secrets.token_urlsafe(30)
    request = Request(
        api + "/auth/v1/admin/users",
        data=json.dumps({"email": email, "password": password, "email_confirm": True}).encode(),
        headers={
            "apikey": admin_key,
            "Authorization": "Bearer " + admin_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        user_id = json.load(response)["id"]
    try:
        yield email, password, user_id
    finally:
        conn.execute("DELETE FROM auth.users WHERE id=%s", (user_id,))


def login(page, identity):
    page.goto("/login")
    page.get_by_label("E-mail", exact=True).fill(identity[0])
    page.get_by_label("Adgangskode", exact=True).fill(identity[1])
    page.get_by_role("button", name="Log ind", exact=True).click()
    expect(page).to_have_url(re.compile(r"/$"))


def case_url(case, tab=None):
    return "/sag/" + quote(case, safe="") + ("?fane=" + tab if tab else "")


def snapshot(page, folder, name):
    page.evaluate("document.fonts.ready")
    page.screenshot(path=folder / f"{name}.png", animations="disabled")


def protected_urls(page):
    for path in [
        "/",
        "/sager",
        "/moeder",
        "/soeg?q=customs",
        "/indstillinger",
        "/tilfoej",
        case_url(CUSTOMS),
    ]:
        page.goto(path)
        expect(page).to_have_url(re.compile(r"/login(?:\?|$)"))
        expect(page.get_by_label("Adgangskode")).to_be_visible()


def follow_cases(conn, user_id):
    for case in CASES:
        conn.execute(
            "INSERT INTO public.monitor_watches(user_id,case_id) VALUES(%s,%s)", (user_id, case)
        )


def document_checks(page, conn, folder):
    case = CUSTOMS
    base, versions = conn.execute(
        """
        SELECT base_id,versions FROM public.monitor_documents WHERE case_id=%s AND version_count>1
        ORDER BY version_count DESC,base_id LIMIT 1""",
        (case,),
    ).fetchone()
    page.goto(case_url(case, "dokumenter"))
    search = page.get_by_role("textbox", name="Søg i dokumenter")
    expect(search).to_be_visible()
    snapshot(page, folder, "dokumentoversigt")
    next_page = page.get_by_role("button", name="Næste side")
    expect(next_page).to_be_enabled()
    next_page.click()
    expect(page.get_by_role("button", name="Forrige side")).to_be_enabled()
    search.fill(base)
    page.get_by_role("button", name="Vis versioner for " + base, exact=True).click()
    for version in versions[:2]:
        expect(page.get_by_text(version, exact=True).first).to_be_visible()
    snapshot(page, folder, "revisioner")
    page.get_by_role("button", name=base, exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_role("heading", name="Versioner og sprogudgaver")).to_be_visible(timeout=20000)
    snapshot(page, folder, "dokumentdetaljer")
    page.keyboard.press("Escape")
    without = conn.execute(
        "SELECT base_id FROM public.monitor_unlinked_versions WHERE case_id=%s ORDER BY base_id LIMIT 1",
        (case,),
    ).fetchone()[0]
    search.fill(without)
    page.get_by_label("Kun uden mødetilknytning").check()
    expect(page.get_by_role("button", name=without, exact=True)).to_be_visible()
    print("PASS grouping, exact revisions, pagination, details, documents without meeting")


def search_checks(page, conn, folder):
    for language in ["da", "en"]:
        candidates = [(CUSTOMS, "toldmyndighederne" if language == "da" else '"customs authorities"')]
        samples = conn.execute(
            """
            SELECT v.case_id,p.body FROM public.monitor_versions v JOIN monitor.edition e USING(version_id)
            JOIN monitor.release_file f USING(edition_id) JOIN monitor.text_page p USING(file_id)
            WHERE f.active AND p.language=%s AND length(p.body)>150 ORDER BY (v.version_label LIKE '%%REV%%') DESC,
            v.case_id,v.version_id,p.file_id,p.page_no LIMIT 6""",
            (language,),
        )
        for case, body in samples:
            words = re.findall(r"(?<![-\w])[^\W\d_]{6,}(?![-\w])", body)
            candidates.extend((case, '"' + word + '"') for word in words[:4])
        for case, query in candidates:
            # Check that a language-specific token actually matches a returned physical page.
            # PDF hyphenation and tokenizer rules can exclude a substring of a compound word.
            hits = conn.execute(
                """SELECT hits FROM public.monitor_search(%s,p_case=>%s,p_language=>%s,p_limit=>8,p_hits_per_document=>3)""",
                (query, case, language),
            ).fetchall()
            if any(h["page"] for row in hits for h in row[0]):
                break
        else:
            raise AssertionError(f"No searchable {language} page in checkpoint")
        page.goto("/soeg?" + urlencode({"q": query, "sag": case, "sprog": language}))
        expect(page.get_by_text(re.compile(r"\bSide \d+")).first).to_be_visible()
        if language == "da":
            snapshot(page, folder, "soegeresultater")
    revision = conn.execute(
        "SELECT version_id FROM public.monitor_versions WHERE case_id=%s AND version_label LIKE '%%REV%%' ORDER BY version_id LIMIT 1",
        (CUSTOMS,),
    ).fetchone()[0]
    page.goto("/soeg?" + urlencode({"q": '"' + revision + '"', "sag": CUSTOMS}))
    expect(page.get_by_text(revision, exact=True).first).to_be_visible()
    page.goto("/soeg?" + urlencode({"q": "ST", "sag": CUSTOMS}))
    page.get_by_role("link", name="Næste dokumenter", exact=True).click()
    expect(page).to_have_url(re.compile(r"side=2"))
    page.goto("/soeg?" + urlencode({"q": "ST", "sag": CUSTOMS}))
    more = page.get_by_role("link", name=re.compile("^Flere træf i "))
    more.first.click()
    expect(page).to_have_url(re.compile(r"traefside=2"))
    page.goto("/soeg?" + urlencode({"q": '"ufuldstændig'}))
    expect(page.get_by_role("alert").filter(has_text=re.compile(r".+")).first).to_be_visible()
    print("PASS Danish and English full text, historical revision, filters, invalid-query feedback")


def anonymous_actions(api):
    public_key = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    for rpc, payload in (
        ("monitor_search", {"p_query": "customs"}),
        ("monitor_follow_or_request", {"p_identifier": CUSTOMS}),
    ):
        req = Request(
            api + "/rest/v1/rpc/" + rpc,
            headers={"apikey": public_key, "Content-Type": "application/json"},
            data=json.dumps(payload).encode(),
        )
        try:
            with urlopen(req, timeout=15):
                raise AssertionError("Anonymous caller could invoke " + rpc)
        except HTTPError as err:
            assert err.code in (401, 403), f"{rpc} returned {err.code}"
    print("PASS anonymous RPC denial")


def personal_settings(page, conn, second, first_uid):
    page.goto("/tilfoej")
    for key, status in [("52023PC0258", "followed"), ("2199/9999(COD)", "pending")]:
        page.get_by_label("Identifikator").fill(key)
        page.get_by_role("button", name="Tilføj", exact=True).click()
        expect(page).to_have_url(re.compile("status=" + status))
    expect(page.get_by_text("2199/9999(COD)", exact=True)).to_be_visible()
    page.goto("/indstillinger")
    page.get_by_label("Engelsk", exact=True).uncheck()
    page.get_by_role("button", name="Gem", exact=True).click()
    expect(page).to_have_url(re.compile("status=gemt"))
    page.reload()
    expect(page.get_by_label("Engelsk", exact=True)).not_to_be_checked()
    for user_id, lang in ((first_uid, {"da", "en"}), (second[2], {"da"})):
        saved = conn.execute(
            "SELECT languages FROM public.monitor_watches WHERE user_id=%s AND case_id=%s",
            (user_id, CUSTOMS),
        ).fetchone()
        assert set(saved[0]) == lang, "Cross-user settings changed"
    print(
        "PASS follow existing case, queue unverified identifier, personal settings persistence and isolation"
    )


def run(args):
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    admin_key = os.environ["MONITOR_TEST_ADMIN_KEY"]
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if any(
        host not in LOOPBACK
        for host in (
            urlparse(api).hostname,
            urlparse(args.base_url).hostname,
            conninfo_to_dict(dsn).get("host"),
        )
    ):
        raise ValueError("Test identities and writes are allowed only on a local disposable stack")
    anonymous_actions(api)
    args.screenshots.mkdir(parents=True, exist_ok=True)
    with (
        psycopg.connect(dsn, autocommit=True) as conn,
        identity(api, admin_key, conn) as first,
        identity(api, admin_key, conn) as second,
        sync_playwright() as pw,
    ):
        follow_cases(conn, first[2])
        browser = pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
        ctx = browser.new_context(
            base_url=args.base_url,
            locale="da-DK",
            viewport={"width": 1440, "height": 1000},
            reduced_motion="reduce",
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        protected_urls(page)
        login(page, first)
        expect(page.get_by_text(CUSTOMS, exact=True).first).to_be_visible()
        snapshot(page, args.screenshots, "overblik")
        for case in CASES:
            page.goto(case_url(case))
            expect(page.get_by_text(case, exact=True).first).to_be_visible()
        page.goto(case_url(CUSTOMS, "datakilder"))
        expect(page.get_by_role("heading", name="Kildedækning")).to_be_visible()
        expect(page.get_by_role("heading", name="Kørselskvalitet")).to_be_visible()
        document_checks(page, conn, args.screenshots)
        page.goto(case_url(CUSTOMS, "moeder"))
        page.get_by_test_id("meeting-open").first.click()
        expect(page.get_by_role("heading", name="Dagsorden og dokumenter")).to_be_visible()
        snapshot(page, args.screenshots, "moedeoversigt")
        search_checks(page, conn, args.screenshots)
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("/")
        expect(page.get_by_text(CUSTOMS, exact=True).first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
            "Mobile page has horizontal overflow"
        )
        snapshot(page, args.screenshots, "mobil")
        page.goto("/indstillinger")
        page.get_by_role("button", name="Log ud").click()
        expect(page).to_have_url(re.compile(r"/login(?:\?|$)"))
        protected_urls(page)
        isolated = browser.new_context(base_url=args.base_url, locale="da-DK")
        other = isolated.new_page()
        login(other, second)
        other.goto("/sager")
        expect(other.get_by_text(CUSTOMS, exact=True)).to_have_count(0)
        personal_settings(other, conn, second, first[2])
        assert not errors, f"{len(errors)} unexpected client errors"
        browser.close()
        print(
            "PASS authentication, dashboard, three cases, source coverage, meetings, mobile, logout and isolation"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    run(parser.parse_args())
