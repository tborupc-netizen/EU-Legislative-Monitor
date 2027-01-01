"""Run Chromium against the production build, real Supabase Auth and an imported checkpoint."""

import argparse
import json
import os
import re
import secrets
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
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
        "/sager",
        "/konto",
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


def page_to(page, locator):
    """Page forward through the document feed until `locator` is on the page."""
    number = 1
    while not locator.count():
        nxt = page.get_by_role("button", name="Næste side")
        assert nxt.is_enabled(), "Not found on any feed page"
        number += 1
        nxt.click()
        expect(page.get_by_text(re.compile(rf"^Side {number} af \d+$"))).to_be_visible()
    return locator


def document_checks(page, conn, folder):
    case = CUSTOMS
    base, versions = conn.execute(
        """
        SELECT base_id,versions FROM public.monitor_documents WHERE case_id=%s AND version_count>1
        ORDER BY version_count DESC,base_id LIMIT 1""",
        (case,),
    ).fetchone()
    page.goto(case_url(case, "dokumenter"))
    # The case page has no search field or filter menus (December 2026); the right column filters.
    expect(page.get_by_test_id("document-count")).to_be_visible()
    expect(page.get_by_role("textbox", name="Søg i dokumenter")).to_have_count(0)
    snapshot(page, folder, "dokumentoversigt")
    # 50 feed entries per page; a document is an entry under each of its meetings, so a case with more
    # than 50 documents always has a second page.
    documents = int(page.get_by_test_id("document-count").inner_text().split()[0])
    next_page = page.get_by_role("button", name="Næste side")
    if documents > 50:
        expect(next_page).to_be_enabled()
        next_page.click()
        expect(page.get_by_role("button", name="Forrige side")).to_be_enabled()
        page.goto(case_url(case, "dokumenter"))
    print(f"INFO {documents} documents in the customs case; pagination {'checked' if documents > 50 else 'not needed'}")
    # The timeline shows a document under each meeting it is associated with: use the first entry.
    page_to(page, page.get_by_role("button", name="Vis versioner for " + base, exact=True)).first.click()
    for version in versions[:2]:
        expect(page.get_by_text(version, exact=True).first).to_be_visible()
    snapshot(page, folder, "revisioner")
    page.get_by_role("button", name=base, exact=True).first.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.get_by_role("dialog").get_by_role("heading", name="Versioner og sprogudgaver")).to_be_visible(timeout=20000)
    snapshot(page, folder, "dokumentdetaljer")
    page.keyboard.press("Escape")
    without = conn.execute(
        "SELECT base_id FROM public.monitor_unlinked_versions WHERE case_id=%s ORDER BY base_id LIMIT 1",
        (case,),
    ).fetchone()[0]
    # Without a meeting, a document sits under an "Uden mødetilknytning" heading placed by its date.
    page.goto(case_url(case, "dokumenter"))
    loose = page.locator(f'[data-testid="feed-group"][data-group^="uden-moede"] [data-testid="document-row"][data-base="{without}"]')
    expect(page_to(page, loose).first).to_be_visible()
    print("PASS grouping, exact revisions, pagination, details, documents without meeting")


def search_removed_checks(page):
    """The global full-text search is gone: no menu item, and its old address is not found."""
    page.goto("/sager")
    expect(page.get_by_role("link", name=re.compile(r"^Søg(ning)?$"))).to_have_count(0)
    response = page.goto("/soeg?q=customs")
    assert response is not None and response.status == 404, "The removed search page still answers"
    print("PASS full-text search removed: no menu item, /soeg answers 404")


def anonymous_actions(api):
    public_key = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    for rpc, payload in (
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
    for key, label, status in [("52023PC0258", "Toldkodeks", "followed"), ("2199/9999(COD)", "Testsag", "pending")]:
        page.get_by_label("Identifikator").fill(key)
        page.get_by_label("Populærtitel").fill(label)
        page.get_by_role("button", name="Tilføj", exact=True).click()
        expect(page).to_have_url(re.compile("status=" + status))
    expect(page.get_by_text("2199/9999(COD)", exact=True)).to_be_visible()
    # The populærtitel is the user's own and shown for the followed case.
    saved = conn.execute(
        "SELECT label FROM public.monitor_watches WHERE user_id=%s AND case_id=%s", (second[2], CUSTOMS)
    ).fetchone()
    assert saved and saved[0] == "Toldkodeks", "Populærtitel not saved"
    expect(page.locator('[data-sidebar="menu-button"]', has_text="Toldkodeks").first).to_be_attached()
    # The first user follows the case too, so "Luk sag" only removes it from this user's overview.
    page.goto(case_url(CUSTOMS))
    page.get_by_role("button", name="Luk sag", exact=True).click()
    dialog = page.get_by_role("alertdialog")
    expect(dialog.get_by_role("heading", name=re.compile(r"^Fjern .+ fra dit overblik\?$"))).to_be_visible()
    expect(dialog.get_by_text(re.compile("Du fjerner den alene fra dit eget overblik"))).to_be_visible()
    expect(dialog.get_by_role("button", name="Fjern fra mit overblik")).to_be_disabled()
    dialog.get_by_role("button", name="Annullér").click()
    expect(dialog).to_have_count(0)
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


def phase4_checks(page, conn, folder, user_id):
    """Phase 4 UI: requests, settings, filters, PDF page links, meetings and collection status."""
    # Request progress, cancellation and the controlled retry rule.
    page.goto("/tilfoej")
    for key in ("KOM(2199) 1 endelig", "COD/2199/0002"):
        page.get_by_label("Identifikator").fill(key)
        page.get_by_label("Populærtitel").fill("Anmodning " + key[-1])
        page.get_by_role("button", name="Tilføj", exact=True).click()
        expect(page).to_have_url(re.compile("status=pending"))
    expect(page.get_by_text("COM 1/2199 FINAL", exact=True)).to_be_visible()
    expect(page.get_by_text("2199/0002(COD)", exact=True)).to_be_visible()
    expect(page.get_by_label("Fremdrift").first).to_be_visible()
    snapshot(page, folder, "anmodninger")
    row = page.get_by_test_id("request").filter(has_text="COM 1/2199 FINAL")
    row.get_by_role("button", name="Annullér").click()
    expect(page).to_have_url(re.compile("status=annulleret"))
    row.get_by_role("button", name="Prøv igen").click()
    expect(page).to_have_url(re.compile("status=vent"))
    page.goto("/")
    expect(page.get_by_text(re.compile(r"afventer første indsamling"))).to_be_visible()
    status = conn.execute("SELECT count(*) FROM public.monitor_collection_status").fetchone()[0]
    upcoming = conn.execute(
        """SELECT count(*) FROM public.monitor_meetings m JOIN public.monitor_watches w USING(case_id)
           WHERE w.user_id=%s AND m.confidence='confirmed' AND m.timing='upcoming_or_today'""",
        (user_id,),
    ).fetchone()[0]
    if upcoming:
        expect(page.get_by_test_id("upcoming-meeting").first).to_be_visible()
    snapshot(page, folder, "overblik-status")
    # Notification settings are personal and persist.
    page.goto("/indstillinger")
    form = page.get_by_role("form", name=re.compile("Indstillinger for .*"))
    first_form = form.first
    case = first_form.locator("input[name=case_id]").input_value()
    first_form.get_by_label("Mailnotifikationer").click()
    first_form.get_by_label("Nye dokumentrelationer").uncheck()
    first_form.get_by_label("Nye bekræftede dagsordenspunkter").uncheck()
    first_form.get_by_role("button", name="Gem", exact=True).click()
    expect(page).to_have_url(re.compile("status=gemt"))
    email, events = conn.execute(
        "SELECT email,event_types FROM public.monitor_watches WHERE user_id=%s AND case_id=%s",
        (user_id, case),
    ).fetchone()
    assert email is False and set(events) == {"documents", "versions", "languages", "access", "meetings"}, events
    # Reload without the status parameter, so the next URL assertion waits for this submission.
    page.goto("/indstillinger")
    page.get_by_label("Modtag én samlet mail pr. dag med ændringer i mine aktive sager").click()
    page.get_by_role("button", name="Gem mailindstilling").click()
    expect(page).to_have_url(re.compile("status=gemt"))
    assert conn.execute(
        "SELECT email_enabled FROM public.monitor_notification_settings WHERE user_id=%s", (user_id,)
    ).fetchone()[0] is False
    snapshot(page, folder, "indstillinger")
    # Document filters: type, published text and derived topics.
    page.goto(case_url(CUSTOMS, "dokumenter"))
    total = page.get_by_text(re.compile(r"^\d+ dokumenter$"))
    expect(total).to_be_visible()
    before = int(total.inner_text().split()[0])
    series = page.locator("section[aria-labelledby=serier] button")
    text = page.locator("section[aria-labelledby=tekst] button")
    series.filter(has_text="Mødedokument").click()
    expect(total).not_to_have_text(f"{before} dokumenter")
    cm = int(total.inner_text().split()[0])
    expected = conn.execute(
        "SELECT count(DISTINCT base_id) FROM public.monitor_versions WHERE case_id=%s AND series='CM'", (CUSTOMS,)
    ).fetchone()[0]
    assert cm == expected, (cm, expected)
    labelled = conn.execute(
        """SELECT count(*) FROM public.monitor_versions WHERE case_id=%s AND series='CM' AND subject_label IS NOT NULL""",
        (CUSTOMS,),
    ).fetchone()[0]
    if labelled:
        expect(page.get_by_test_id("document-row").filter(has_text="Dagsorden").first).to_be_visible()
    series.filter(has_text="Mødedokument").click()
    text.filter(has_text=re.compile(r"^Offentliggjort")).click()
    # Published: an official Danish or English file, or a public version without any official file
    # whose Austrian EU database item page shows it (linked from the list since December 2026).
    expected = conn.execute(
        """SELECT count(DISTINCT v.base_id) FROM public.monitor_versions v WHERE v.case_id=%s AND (
             EXISTS(SELECT FROM public.monitor_editions e WHERE e.version_id=v.version_id
                    AND e.language IN ('da','en') AND e.has_published_file)
             OR (v.access='public'
                 AND NOT EXISTS(SELECT FROM public.monitor_editions e WHERE e.version_id=v.version_id AND e.has_published_file)
                 AND EXISTS(SELECT FROM public.monitor_evidence x WHERE x.entity_key=v.version_id AND x.source='parlament_at')))""",
        (CUSTOMS,),
    ).fetchone()[0]
    expect(total).to_have_text(f"{expected} dokumenter")
    pdf = page.get_by_role("link", name=re.compile(r"^(Åbn PDF på (engelsk|dansk)|Offentlig – åbn )"))
    if expected:
        expect(pdf.first).to_be_visible()
        assert re.match(r"https://(([a-z.]+\.)?europa\.eu|www\.parlament\.gv\.at)/", pdf.first.get_attribute("href") or "")
    text.filter(has_text=re.compile(r"^Offentliggjort")).click()
    expect(total).to_have_text(f"{before} dokumenter")
    expect(page.locator("section[aria-labelledby=emner] button").first).to_be_visible()
    snapshot(page, folder, "dokumentfiltre")
    # Meetings (phase 6E): registrations of one case and date are one block; no duplicate label.
    dup = conn.execute(
        """SELECT case_id,block_id,confidence FROM public.monitor_meeting_blocks WHERE registration_count>1
           ORDER BY case_id,block_id LIMIT 1"""
    ).fetchone()
    if dup:
        page.goto(case_url(dup[0], "moeder") + ("" if dup[2] == "confirmed" else "&alle=1") + "&afholdte=alle")
        expect(page.locator(f'[data-testid="meeting"][data-block="{dup[1]}"]')).to_have_count(1)
        expect(page.get_by_text("Mulig dublet")).to_have_count(0)
        snapshot(page, folder, "moedeblok")
    page.goto(case_url(CUSTOMS, "datakilder"))
    expect(page.get_by_role("heading", name="Automatisk indsamling")).to_be_visible()
    expect(page.get_by_role("heading", name="Kendte strukturelle dækningsbegrænsninger")).to_be_visible()
    if status:
        expect(page.get_by_test_id("production-run").first).to_be_visible()
        snapshot(page, folder, "datakilder")
    print(
        "PASS request progress, cancel/retry, personal notification settings, document filters, "
        f"PDF page links, meeting blocks ({'checked' if dup else 'none merged in data'}), collection status "
        f"({status} runs)"
    )


def start_case(page):
    """A chosen start case opens directly; "Mine sager" still shows every case; the choice can be undone."""
    page.goto(case_url(CUSTOMS))
    page.get_by_role("button", name="Gør til startside", exact=True).click()
    # Wait for the server action: the pin's label changes.
    expect(page.get_by_role("button", name="Fjern som startside", exact=True)).to_be_visible()
    page.goto("/")
    # The router may or may not percent-encode the parentheses of the procedure number.
    expect(page).to_have_url(re.compile(r"/sag/2023%2F0156(\(|%28)COD(\)|%29)"))
    page.goto("/sager")
    expect(page.get_by_test_id("case-card")).to_have_count(len(CASES))
    page.goto(case_url(CUSTOMS))
    page.get_by_role("button", name="Fjern som startside", exact=True).click()
    expect(page.get_by_role("button", name="Gør til startside", exact=True)).to_be_visible()
    page.goto("/")
    expect(page).to_have_url(re.compile(r"/$"))
    print("PASS start case opens directly and can be removed")


def router_cache_isolation(page, first, second):
    """Client navigations only: a second user in the same tab must not see the first user's pages."""
    menu = lambda text: page.locator('[data-sidebar="menu-button"]', has_text=text).first  # noqa: E731

    def sign_in(identity):
        page.get_by_label("E-mail", exact=True).fill(identity[0])
        page.get_by_label("Adgangskode", exact=True).fill(identity[1])
        page.get_by_role("button", name="Log ind", exact=True).click()
        expect(page).to_have_url(re.compile(r"/$"))

    page.set_viewport_size({"width": 1440, "height": 1000})  # The sidebar is a sheet on mobile.
    page.goto("/")
    menu("Mine sager").click()
    expect(page.get_by_text(CUSTOMS, exact=True).first).to_be_visible()
    menu("Indstillinger").click()
    page.get_by_role("button", name="Log ud").click()
    expect(page).to_have_url(re.compile(r"/login(?:\?|$)"))
    sign_in(second)
    menu("Mine sager").click()
    expect(page.get_by_role("heading", name="Mine lovgivningssager")).to_be_visible()
    expect(page.get_by_text("Du følger ingen sager endnu.")).to_be_visible()
    expect(page.get_by_text(CUSTOMS, exact=True)).to_have_count(0)
    menu("Indstillinger").click()
    page.get_by_role("button", name="Log ud").click()
    expect(page).to_have_url(re.compile(r"/login(?:\?|$)"))
    sign_in(first)
    print("PASS no cached private page after logout and login of another user in the same tab")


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
        crumbs = page.get_by_role("navigation", name="Brødkrummesti")
        expect(crumbs.locator('[aria-current="page"]')).to_have_text("TrackEU")
        add_case = page.locator('a[data-sidebar="menu-button"][href="/tilfoej"]')
        switcher = page.get_by_role("button", name="TrackEU – skift applikation")
        for item in (add_case, switcher):
            item.hover()
            expect(item).to_have_css("background-color", "rgb(244, 244, 245)")
        switcher.focus()
        page.keyboard.press("Enter")
        apps = page.get_by_role("menu").get_by_role("menuitem")
        expect(apps).to_have_text([
            "HvemSigerEUFolketinget og EU-Parlamentet",
            "NextEUKommende EU-lovgivning",
            "TrackEULovgivningsarbejdet i Rådet",
            "EUtemplateKommenterede dagsordener",
        ])
        for app, url in zip(apps.all(), (
            "https://hvemsigereu.vercel.app/",
            "https://nexteu.vercel.app/",
            "https://trackeu.vercel.app/",
            "https://eu-template.vercel.app/",
        )):
            expect(app).to_have_attribute("href", url)
            assert app.get_attribute("target") is None
        expect(apps.nth(2)).to_have_attribute("aria-current", "page")
        expect(apps.nth(2).locator('[aria-label="Aktiv"]')).to_be_visible()
        page.keyboard.press("Home")
        expect(apps.first).to_be_focused()
        page.keyboard.press("ArrowDown")
        expect(apps.nth(1)).to_be_focused()
        page.keyboard.press("Escape")
        expect(switcher).to_be_focused()
        page.get_by_role("button", name="Fold sidebjælken sammen").click()
        switcher.click()
        expect(page.get_by_role("menu")).to_have_attribute("data-side", "right")
        page.keyboard.press("Escape")
        page.get_by_role("banner").get_by_role("button", name="Fold sidebjælken ud").click()
        page.goto("/tilfoej")
        expect(crumbs.locator('[aria-current="page"]')).to_have_text("Tilføj sag")
        crumbs.get_by_role("link", name="TrackEU").click()
        expect(page).to_have_url(re.compile(r"/sager$"))
        theme = page.get_by_role("button", name="Skift tema")
        theme.click()
        expect(page.locator("html")).to_have_class("dark")
        page.reload()
        expect(page.locator("html")).to_have_class("dark")
        snapshot(page, args.screenshots, "overblik-moerkt")
        theme.click()
        expect(page.locator("html")).not_to_have_class("dark")
        for case in CASES:
            page.goto(case_url(case))
            expect(page.get_by_text(case, exact=True).first).to_be_visible()
        page.goto(case_url(CUSTOMS, "datakilder"))
        expect(page.get_by_role("heading", name="Kildedækning")).to_be_visible()
        expect(page.get_by_role("heading", name="Kørselskvalitet")).to_be_visible()
        # The register status is always shown, and complete coverage is never claimed.
        expect(page.get_by_test_id("register-status")).to_be_visible()
        expect(page.get_by_text("Fuldstændig dækning er ikke dokumenteret", exact=False)).to_be_visible()
        document_checks(page, conn, args.screenshots)
        page.goto(case_url(CUSTOMS, "moeder"))
        expect(page.get_by_role("heading", name="Afholdte møder")).to_be_visible()
        expect(page.get_by_test_id("meeting").first).to_be_visible()
        snapshot(page, args.screenshots, "moedeoversigt")
        start_case(page)
        search_removed_checks(page)
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("/")
        expect(page.get_by_text(CUSTOMS, exact=True).first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
            "Mobile page has horizontal overflow"
        )
        snapshot(page, args.screenshots, "mobil")
        page.get_by_role("button", name="Åbn navigation").click()
        mobile_nav = page.get_by_role("dialog")
        mobile_nav.get_by_role("button", name="TrackEU – skift applikation").click()
        expect(page.get_by_role("menu").get_by_role("menuitem")).to_have_count(4)
        page.keyboard.press("Escape")
        expect(page.get_by_role("menu")).to_have_count(0)
        expect(mobile_nav).to_be_visible()
        mobile_nav.get_by_role("link", name="Mine sager").click()
        expect(mobile_nav).to_have_count(0)
        router_cache_isolation(page, first, second)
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
        if args.phase4:
            phase4_checks(other, conn, args.screenshots, second[2])
        assert not errors, f"{len(errors)} unexpected client errors"
        browser.close()
        print(
            "PASS authentication, dashboard, three cases, source coverage, meetings, mobile, logout and isolation"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--phase4", action="store_true", help="Also check the phase 4 UI")
    run(parser.parse_args())
