"""Exercise common-account flows against disposable local Auth without sending mail."""

import argparse
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from playwright.sync_api import expect, sync_playwright
from psycopg.conninfo import conninfo_to_dict

LOOPBACK = {"localhost", "127.0.0.1", "::1", "trackeu.localhost", "nexteu.localhost", "hvemsigereu.localhost"}
OLD_PASSWORD = "Local-example-First-42!"
NEW_PASSWORD = "Local-example-Second-83!"


def run(base_url, sisters):
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    key = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    admin_key = os.environ["MONITOR_TEST_ADMIN_KEY"]
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if (
        any(urlparse(url).hostname not in LOOPBACK for url in (api, base_url, *sisters))
        or conninfo_to_dict(dsn).get("host") not in LOOPBACK
    ):
        raise ValueError("This test writes to a disposable local Supabase stack only")

    def request(path, *, token=None, body=None, admin=False, expected=200, method=None,
                prefer=None):
        headers = {"apikey": admin_key if admin else key, "Content-Type": "application/json"}
        if admin or token:
            headers["Authorization"] = "Bearer " + (admin_key if admin else token)
        if prefer:
            headers["Prefer"] = prefer
        data = json.dumps(body).encode() if body is not None else None
        try:
            with urlopen(Request(api + path, headers=headers, data=data, method=method), timeout=15) as result:
                status, payload = result.status, result.read()
        except HTTPError as error:
            status, payload = error.code, error.read()
        accepted = expected if isinstance(expected, tuple) else (expected,)
        if status not in accepted:
            raise AssertionError(f"{path.split('?')[0]} returned {status}, expected {expected}")
        return json.loads(payload) if payload else None

    def sign_in(email, password, expected=200):
        return request("/auth/v1/token?grant_type=password",
                       body={"email": email, "password": password}, expected=expected)

    def open_form(page, verification_type, email):
        # GoTrue generate_link returns an OTP without any SMTP call.
        link = request("/auth/v1/admin/generate_link", admin=True,
                       body={"type": verification_type, "email": email})
        fragment = urlencode({"type": verification_type, "token_hash": link["hashed_token"]})
        path = base_url + "/konto/adgangskode#" + fragment
        response = page.goto(path, wait_until="networkidle")
        assert "no-store" in response.headers["cache-control"]
        expect(page).to_have_url(base_url + "/konto/adgangskode")
        return link["id"], path

    def save_password(page, password, confirmation=None):
        page.get_by_label("Ny adgangskode", exact=True).fill(password)
        page.get_by_label("Gentag adgangskode", exact=True).fill(confirmation or password)
        page.get_by_role("button", name="Gem adgangskode").click()

    def login(page, base, email, password, sister=False):
        page.goto(base + ("/konto/login" if sister else "/login"), wait_until="networkidle")
        page.get_by_label("E-mail", exact=True).fill(email)
        page.get_by_label("Adgangskode", exact=True).fill(password)
        page.get_by_role("button", name="Log ind", exact=True).click()
        expect(page).to_have_url(base + "/konto" if sister else re.compile(re.escape(base) + r"/(?:sager)?$"))

    owner_email = f"owner-{uuid4().hex}@example.invalid"
    guest_email = f"invited-{uuid4().hex}@example.invalid"
    case = f"2099/{int(uuid4().hex[:6], 16) % 10000:04d}(COD)"
    users = []
    rest = "/rest/v1/monitor_"
    with psycopg.connect(dsn, autocommit=True) as db, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
        owner_browser = browser.new_context()
        owner_browser.route(re.compile(r"^https://"), lambda route: route.abort())
        guest_browser = browser.new_context()
        guest_browser.route(re.compile(r"^https://"), lambda route: route.abort())
        owner, guest = owner_browser.new_page(), guest_browser.new_page()
        db.execute("INSERT INTO monitor.legislative_case (case_id, title) VALUES (%s, 'Syntetisk sag')", (case,))
        try:
            record = request("/auth/v1/admin/users", admin=True,
                             body={"email": owner_email, "password": OLD_PASSWORD, "email_confirm": True})
            owner_id = record["id"]
            users.append(owner_id)
            original = sign_in(owner_email, OLD_PASSWORD)
            session = original["access_token"]
            request(rest + "watches", token=session, body={"case_id": case, "label": "Privat titel"}, expected=201)
            request(rest + "notification_settings", token=session, body={"email_enabled": False}, expected=201)
            db.execute("INSERT INTO monitor.web_reviewers (user_id) VALUES (%s)", (owner_id,))

            response = guest.goto(base_url + "/", wait_until="networkidle")
            assert "no-store" in response.headers["cache-control"]
            welcome = guest.get_by_role("heading", name="Velkommen til TrackEU")
            expect(welcome).to_be_visible()
            expect(guest.get_by_role("main").get_by_role("link", name="Log ind")).to_have_attribute("href", "/login")
            expect(guest.get_by_role("link", name="Log ind", exact=True)).to_have_count(2)
            for label in ("Mine sager", "Tilføj sag", "Indstillinger", "Min konto"):
                expect(guest.get_by_role("link", name=label, exact=True)).to_have_count(0)
            markup = guest.content()
            for private_value in (case, "Privat titel", owner_email, owner_id):
                assert private_value not in markup

            theme = guest.get_by_role("button", name="Skift tema")
            theme.click()
            guest.reload()
            expect(guest.locator("html")).to_have_class("dark")
            theme.click()
            guest.set_viewport_size({"width": 390, "height": 844})
            guest.get_by_role("button", name="Åbn navigation").click()
            mobile_nav = guest.get_by_role("dialog")
            expect(mobile_nav.get_by_role("link", name="Log ind")).to_have_attribute("href", "/login")
            mobile_nav.get_by_role("button", name="TrackEU – skift applikation").click()
            apps = guest.get_by_role("menu")
            for name, address in (("HvemSigerEU", "https://hvemsigereu.vercel.app/"),
                                  ("NextEU", "https://nexteu.vercel.app/")):
                app = apps.get_by_role("menuitem", name=re.compile(name))
                expect(app).to_have_attribute("href", address)
                assert app.get_attribute("target") is None
            guest.keyboard.press("Escape")
            mobile_nav.get_by_role("link", name="Log ind").click()
            expect(guest).to_have_url(base_url + "/login")
            guest.set_viewport_size({"width": 1280, "height": 720})

            for path in ("/sager", "/tilfoej", "/indstillinger", "/konto", "/sag/" + quote(case, safe="")):
                guest.goto(base_url + path)
                expect(guest).to_have_url(base_url + "/login")
            post = guest.request.post(base_url + "/", max_redirects=0)
            assert post.status == 307 and urlparse(post.headers["location"]).path == "/login"
            for table in ("cases", "my_cases", "watches", "notification_settings"):
                request(rest + table + "?select=*", expected=(401, 403))

            # An anonymous visitor cannot sign up.
            request("/auth/v1/signup", body={"email": guest_email, "password": OLD_PASSWORD}, expected=422)
            # An unknown address exercises the public response without sending mail.
            guest.goto(base_url + "/konto/glemt", wait_until="networkidle")
            guest.get_by_label("E-mail", exact=True).fill(f"missing-{uuid4().hex}@example.invalid")
            guest.get_by_role("button", name="Send nulstillingslink").click()
            expect(guest.get_by_role("status")).to_contain_text("Hvis der findes en konto")
            login(owner, base_url, owner_email, OLD_PASSWORD)
            expect(owner.get_by_role("heading", name="Mine lovgivningssager")).to_be_visible()
            expect(owner.get_by_role("main").get_by_text("Privat titel", exact=True).first).to_be_visible()
            owner.goto(base_url + "/konto")
            expect(owner.get_by_text(owner_id)).to_be_visible()

            guest_id, invite_url = open_form(owner, "invite", guest_email)
            users.append(guest_id)
            save_password(owner, OLD_PASSWORD, NEW_PASSWORD)
            expect(owner.get_by_role("main").get_by_role("alert")).to_contain_text("skal være ens")
            save_password(owner, OLD_PASSWORD)
            expect(owner).to_have_url(base_url + "/login?status=adgangskode")
            # Completing another user's invitation never replaces the existing app session.
            owner.goto(base_url + "/konto")
            expect(owner.get_by_text(owner_id)).to_be_visible()

            guest.goto(invite_url, wait_until="networkidle")
            save_password(guest, NEW_PASSWORD)
            expect(guest.get_by_role("main").get_by_role("alert")).to_contain_text("udløbet eller allerede brugt")
            login(guest, base_url, guest_email, OLD_PASSWORD)
            guest.goto(base_url + "/konto")
            expect(guest.get_by_text(guest_id)).to_be_visible()
            guest_auth = sign_in(guest_email, OLD_PASSWORD)["access_token"]

            for table, field, value in (("watches", "label", "Privat titel"),
                                        ("notification_settings", "email_enabled", False)):
                owner_rows = rest + table + "?" + urlencode({"user_id": "eq." + owner_id, "select": field})
                assert request(owner_rows, token=session) == [{field: value}]
                assert request(owner_rows, token=guest_auth) == []
                assert request(owner_rows, token=guest_auth, method="PATCH",
                               body={field: "Ændret" if table == "watches" else True},
                               prefer="return=representation") == []
                if table == "watches":
                    assert request(owner_rows, token=guest_auth, method="DELETE",
                                   prefer="return=representation") == []
            request(rest + "watches", token=guest_auth, body={"case_id": case, "user_id": owner_id}, expected=403)
            request(rest + "notification_settings", token=guest_auth,
                    body={"user_id": owner_id, "email_enabled": True}, expected=403)
            assert request("/rest/v1/rpc/monitor_can_review", token=guest_auth, body={}) is False

            switcher = guest.get_by_role("button", name="TrackEU – skift applikation")
            switcher.click()
            menu = guest.get_by_role("menu")
            for name, address in (("NextEU", "https://nexteu.vercel.app/"),
                                  ("HvemSigerEU", "https://hvemsigereu.vercel.app/")):
                app = menu.get_by_role("menuitem", name=re.compile(name))
                expect(app).to_have_attribute("href", address)
                assert app.get_attribute("target") is None
            guest.keyboard.press("Escape")

            for sister in sisters:
                guest.goto(sister + "/konto")
                expect(guest).to_have_url(sister + "/konto/login", timeout=20000)
                login(guest, sister, guest_email, OLD_PASSWORD, sister=True)
                expect(guest.get_by_text(guest_id)).to_be_visible()
                cookies = guest_browser.cookies([sister + "/konto"])
                account_cookies = [cookie for cookie in cookies if cookie["name"].startswith("shared-account")]
                assert account_cookies and all(
                    cookie["httpOnly"] and cookie["secure"] and cookie["path"] == "/konto"
                    and cookie["domain"] == urlparse(sister).hostname
                    for cookie in account_cookies
                )
                guest.goto(sister + "/admin", wait_until="networkidle")
                # Next.js 14 can canonicalize a loopback host when redirecting.
                expect(guest).to_have_url(re.compile(r"/login\?next=%2Fadmin$"))
                assert urlparse(guest.url).port == urlparse(sister).port
                guest.goto(sister + "/konto")
                expect(guest.get_by_text(guest_id)).to_be_visible()
                guest.get_by_role("button", name="Log ud", exact=True).click()
                expect(guest).to_have_url(sister + "/konto/login", timeout=20000)
                guest.goto(base_url + "/konto")
                expect(guest.get_by_text(guest_id)).to_be_visible()

            # An existing user keeps the same UUID, role and settings after recovery.
            recovered_id, recovery_url = open_form(guest, "recovery", owner_email)
            assert recovered_id == owner_id
            save_password(guest, NEW_PASSWORD)
            expect(guest).to_have_url(base_url + "/login?status=adgangskode")
            guest.goto(base_url + "/konto")
            expect(guest.get_by_text(guest_id)).to_be_visible()
            guest.goto(recovery_url, wait_until="networkidle")
            save_password(guest, OLD_PASSWORD)
            expect(guest.get_by_role("main").get_by_role("alert")).to_contain_text("udløbet eller allerede brugt")
            request("/auth/v1/token?grant_type=refresh_token",
                    body={"refresh_token": original["refresh_token"]}, expected=400)
            sign_in(owner_email, OLD_PASSWORD, expected=400)
            authenticated = sign_in(owner_email, NEW_PASSWORD)
            assert authenticated["user"]["id"] == owner_id
            renewed = authenticated["access_token"]
            assert request(rest + "my_cases?select=case_id,label", token=renewed) == [{"case_id": case, "label": "Privat titel"}]
            assert request(rest + "notification_settings?select=email_enabled", token=renewed) == [{"email_enabled": False}]
            assert request("/rest/v1/rpc/monitor_can_review", token=renewed, body={}) is True
            login(owner, base_url, owner_email, NEW_PASSWORD)
            owner.goto(base_url + "/konto")
            owner.get_by_role("button", name="Log ud", exact=True).click()
            expect(owner).to_have_url(base_url + "/login")
            owner.goto(base_url + "/konto")
            expect(owner).to_have_url(base_url + "/login")
            owner.goto(base_url + "/")
            expect(owner.get_by_role("heading", name="Velkommen til TrackEU")).to_be_visible()
            expect(owner.get_by_text("Privat titel", exact=True)).to_have_count(0)
            expect(owner.get_by_text(owner_email, exact=True)).to_have_count(0)
            print("PASS public welcome, mobile navigation, protected routes and personal cases")
            print("PASS invitation, confirmation, reset/replay, account isolation, UUID, RLS, reviewer and logout",
                  f"with {len(sisters)} sister apps")
        finally:
            browser.close()
            db.execute("DELETE FROM auth.users WHERE id = ANY(%s::uuid[])", (users,))
            db.execute("DELETE FROM monitor.legislative_case WHERE case_id = %s", (case,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--sister", action="append", default=[])
    args = parser.parse_args()
    run(args.base_url.rstrip("/"), [url.rstrip("/") for url in args.sister])
