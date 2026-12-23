"""The shared cache of collected data (web/lib/corpus.ts), tested in the browser with an invented case.

Checks that the cache is used, that a new run, an operator's review and a repaired read all show
fresh data at once, and that users' own rows are never shared. Runs only against a local disposable
stack. The invented case, runs and users are removed again.
"""

import argparse
import os
import re
from urllib.parse import urlparse

import psycopg
from browser import LOOPBACK, case_url, identity, login
from playwright.sync_api import expect, sync_playwright
from psycopg.conninfo import conninfo_to_dict

CASE = "2097/0001(COD)"
BASES = ("ST 1/2097", "ST 2/2097")
SENDER = "Syntetisk Afsender"


def fixture(conn):
    conn.execute(
        "INSERT INTO monitor.legislative_case(case_id,title,short_title) VALUES (%s,'Syntetisk','Titel A')", (CASE,)
    )
    for number, base in enumerate(BASES, 1):
        version = base + " INIT"
        conn.execute("INSERT INTO monitor.document(base_id,institution,series,number,year) VALUES (%s,'Council','ST',%s,2097)",
                     (base, number))
        conn.execute("""INSERT INTO monitor.version(version_id,base_id,version_label,title,document_date,access)
                        VALUES (%s,%s,'INIT',%s,'2097-01-01','public')""", (version, base, f"Syntetisk dokument {number}"))
        conn.execute("""INSERT INTO monitor.relation(relation_id,kind,case_id,version_id,automatic_confidence)
                        VALUES (%s,'case_document',%s,%s,'confirmed')""", (f"cache-test:{number}", CASE, version))
    edition = BASES[0] + " INIT@en"
    conn.execute("INSERT INTO monitor.edition(edition_id,version_id,language,access) VALUES (%s,%s,'en','public')",
                 (edition, BASES[0] + " INIT"))
    conn.execute("""INSERT INTO monitor.release_file(file_id,edition_id,language,component,url,release_kind,active,index_status)
                    VALUES ('cache-test',%s,'en','main','https://data.consilium.europa.eu/doc/document/ST-1-2097-INIT/en/pdf',
                            'full',true,'indexed')""", (edition,))
    conn.execute("INSERT INTO monitor.text_page(file_id,language,page_no,body) VALUES ('cache-test','en',1,%s)",
                 (f"NOTE\nFrom: {SENDER}\nTo: Delegations\nSubject: Synthetic subject\n",))


def cleanup(conn, last_run):
    versions = [base + " INIT" for base in BASES]
    conn.execute("GRANT SELECT ON public.monitor_case_first_pages TO authenticated")
    conn.execute("DELETE FROM monitor.text_page WHERE file_id='cache-test'")
    conn.execute("DELETE FROM monitor.release_file WHERE file_id='cache-test'")
    conn.execute("DELETE FROM monitor.relation_review WHERE relation_id LIKE 'cache-test:%'")
    conn.execute("DELETE FROM monitor.relation WHERE relation_id LIKE 'cache-test:%'")
    conn.execute("DELETE FROM monitor.edition WHERE version_id=ANY(%s)", (versions,))
    conn.execute("DELETE FROM monitor.version WHERE version_id=ANY(%s)", (versions,))
    conn.execute("DELETE FROM monitor.document WHERE base_id=ANY(%s)", (list(BASES),))
    conn.execute("DELETE FROM public.monitor_watches WHERE case_id=%s", (CASE,))
    conn.execute("DELETE FROM monitor.legislative_case WHERE case_id=%s", (CASE,))
    conn.execute("DELETE FROM monitor.collection_run WHERE run_id>%s", (last_run,))


def new_run(conn):
    conn.execute("""INSERT INTO monitor.collection_run(run_id,observed)
                    SELECT coalesce(max(run_id),0)+1,clock_timestamp() FROM monitor.collection_run""")


def checks(conn, browser, base_url, owner, other):
    conn.execute("INSERT INTO public.monitor_watches(user_id,case_id) VALUES (%s,%s)", (owner[2], CASE))
    conn.execute("INSERT INTO monitor.web_reviewers(user_id) VALUES (%s)", (owner[2],))
    pages = []
    for who in (owner, other):
        page = browser.new_context(base_url=base_url, locale="da-DK").new_page()
        login(page, who)
        pages.append(page)
    first, second = pages

    def title(page, text):
        page.goto(case_url(CASE))
        expect(page.locator("main h1")).to_have_text(text)

    # Without a new run the stored copy is used, also for another user.
    new_run(conn)
    title(first, "Titel A")
    conn.execute("UPDATE monitor.legislative_case SET short_title='Titel B' WHERE case_id=%s", (CASE,))
    title(first, "Titel A")
    title(second, "Titel A")
    new_run(conn)
    title(second, "Titel B")
    title(first, "Titel B")
    print("PASS collected data is shared between users and replaced by a new run")

    # The followed cases are personal although their data comes from the shared cache.
    first.goto("/sager")
    expect(first.get_by_test_id("case-card")).to_have_count(1)
    second.goto("/sager")
    expect(second.get_by_text("Du følger ingen sager endnu.")).to_be_visible()
    expect(second.get_by_text(CASE)).to_have_count(0)
    conn.execute("DELETE FROM public.monitor_watches WHERE user_id=%s", (owner[2],))
    first.goto("/sager")
    expect(first.get_by_text("Du følger ingen sager endnu.")).to_be_visible()
    anonymous = browser.new_context(base_url=base_url).new_page()
    anonymous.goto(case_url(CASE))
    expect(anonymous).to_have_url(re.compile(r"/login(?:\?|$)"))
    print("PASS followed cases are read per user, and a cached page still requires a session")

    # A part that could not be read is missing once, not until the next run.
    conn.execute("REVOKE SELECT ON public.monitor_case_first_pages FROM authenticated")
    new_run(conn)
    first.goto(case_url(CASE))
    expect(first.get_by_test_id("document-count")).to_have_text("2 dokumenter")
    expect(first.get_by_text(SENDER)).to_have_count(0)
    conn.execute("GRANT SELECT ON public.monitor_case_first_pages TO authenticated")
    first.goto(case_url(CASE))
    expect(first.get_by_text(SENDER).first).to_be_visible()
    print("PASS an incomplete read is not stored")

    # A review through the app is visible to other users at once.
    first.goto(case_url(CASE) + "?dokument=" + BASES[1].replace(" ", "%20").replace("/", "%2F"))
    dialog = first.get_by_role("dialog")
    dialog.get_by_text("Relationer og tilknytningsgrundlag").first.click()
    dialog.get_by_label("Begrundelse").first.fill("Syntetisk test")
    # The rejected document leaves the panel, so the action's response marks that it is saved.
    with first.expect_response(lambda r: r.request.method == "POST" and "/sag/" in r.url) as saved:
        dialog.get_by_role("button", name="Afvis relation").first.click()
    assert saved.value.ok
    assert conn.execute("SELECT count(*) FROM monitor.relation_review WHERE relation_id='cache-test:2'").fetchone()[0] == 1
    second.goto(case_url(CASE))
    expect(second.get_by_test_id("document-count")).to_have_text(re.compile(r"^1 dokument"))
    print("PASS an operator's review replaces the stored data")


def run(args):
    api, dsn = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/"), os.environ["MONITOR_DATABASE_URL"]
    hosts = (urlparse(api).hostname, urlparse(args.base_url).hostname, conninfo_to_dict(dsn).get("host"))
    if any(host not in LOOPBACK for host in hosts):
        raise ValueError("Test identities and writes are allowed only on a local disposable stack")
    admin_key = os.environ["MONITOR_TEST_ADMIN_KEY"]
    with (
        psycopg.connect(dsn, autocommit=True) as conn,
        identity(api, admin_key, conn) as owner,
        identity(api, admin_key, conn) as other,
        sync_playwright() as pw,
    ):
        last_run = conn.execute("SELECT coalesce(max(run_id),0) FROM monitor.collection_run").fetchone()[0]
        browser = pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
        try:
            fixture(conn)
            checks(conn, browser, args.base_url, owner, other)
        finally:
            browser.close()
            cleanup(conn, last_run)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://127.0.0.1:3000")
    run(p.parse_args())
