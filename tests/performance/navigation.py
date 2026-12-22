"""Measure navigation in the production build with Chromium, real Supabase Auth and an imported checkpoint.

For each soft navigation (a click in the sidebar or on a case tab) the script records, in the page:
  feedback_ms  time from click to the first DOM change (skeleton, pending indicator or new content)
  ready_ms     time from click until the URL, heading and route content are in place, with no skeleton
  calls        Supabase HTTP requests made by the Next.js server meanwhile (from latency_proxy.py)
Two modes:
  first visit  before each click the start page is loaded in full, which empties the client router
               cache. Only prefetching (e.g. of a loading skeleton) can help. This is the typical case.
  revisit      the routes are clicked in a loop, so each is revisited within seconds and may come
               from the client router cache (Next.js staleTimes).
It also records full page loads (TTFB, DOMContentLoaded) and JavaScript transferred on first load.
Runs only against a local disposable stack.
"""

import argparse
import json
import math
import os
import secrets
import statistics
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from playwright.sync_api import sync_playwright

CASE = "2023/0156(COD)"
CASES = ("2026/0265(COD)", "2021/0106(COD)", CASE)
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# (label, link texts to click, expected path+query prefix, readiness check in the page).
# The same script measures the default branch and this branch, so a link can have alternative texts
# ("|"), and a readiness check can list alternatives. The order makes every click change the page.
SIDEBAR = [
    ("Mine sager", "Mine sager|Mine lovgivningssager", "/sager", "h1:Mine lovgivningssager"),
    ("Tilføj sag", "Tilføj sag|Tilføj lovgivningssag", "/tilfoej", "h1:Tilføj lovgivningssag"),
    ("Indstillinger", "Indstillinger", "/indstillinger", "h1:Indstillinger"),
    ("Åbn sag", "{case_label}", "/sag/{case}", "sel:[data-testid='document-count']"),
    ("Fane Møder", "Møder", "fane=moeder", "text:registrerede møderelationer|Kommende møder"),
    ("Fane Dokumenter", "Dokumenter", "fane=dokumenter",
     "sel:input[aria-label='Søg i dokumenter']|[data-testid='document-count']"),
    ("Fane Datakilder", "Datakilder|Kildestatus", "fane=datakilder", "text:Kildedækning"),
]

SETUP = """(el) => {
  window.__m = {t0: 0, first: null, ready: null};
  performance.clearResourceTimings();
  if (window.__obs) window.__obs.disconnect();
  window.__obs = new MutationObserver(() => {
    if (window.__m.first === null) window.__m.first = performance.now();
  });
  window.__obs.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
  window.__m.t0 = performance.now();
  el.click();
}"""

READY = """([target, check]) => {
  const here = decodeURIComponent(location.pathname) + location.search;
  const atTarget = target === '/' ? location.pathname === '/' : here.includes(target);
  if (!atTarget || document.querySelector('[data-loading]')) return false;
  const [kind, text] = [check.slice(0, check.indexOf(':')), check.slice(check.indexOf(':') + 1)];
  const main = document.querySelector('main');
  const ok = text.split('|').some(t => kind === 'h1'
    ? [...document.querySelectorAll('h1')].some(h => h.textContent.trim() === t)
    : kind === 'sel' ? Boolean(main && main.querySelector(t))
    : Boolean(main && main.textContent.includes(t)));
  if (ok && window.__m.ready === null) window.__m.ready = performance.now();
  return ok;
}"""


def proxy_count(url):
    if not url:
        return None
    with urlopen(url, timeout=5) as r:
        return json.load(r)


def create_user(api, admin_key):
    email, password = f"perf-{uuid4().hex[:10]}@example.org", secrets.token_urlsafe(24)
    req = Request(api + "/auth/v1/admin/users", method="POST",
                  data=json.dumps({"email": email, "password": password, "email_confirm": True}).encode(),
                  headers={"apikey": admin_key, "Authorization": "Bearer " + admin_key,
                           "Content-Type": "application/json"})
    with urlopen(req, timeout=15) as r:
        return email, password, json.load(r)["id"]


def click_target(page, label, text):
    # "Kildestatus" is a link at the bottom of the case page since December 2026, no longer a tab.
    scope = "nav.tabs a, main footer a" if label.startswith("Fane") else '[data-sidebar="menu-button"]'
    for option in text.split("|"):
        link = page.locator(scope, has_text=option).first
        if link.count():
            return link
    raise RuntimeError(f"No link for '{label}' ({text})")


def navigate(page, label, text, target, check, control):
    link = click_target(page, label, text)
    link.wait_for(state="visible")
    before = proxy_count(control)
    page.evaluate(SETUP, link.element_handle())
    try:
        page.wait_for_function(READY, arg=[target, check], polling="raf", timeout=60000)
    except Exception as error:
        raise RuntimeError(f"Navigation '{label}' did not complete; at {page.url}") from error
    m = page.evaluate("window.__m")
    after = proxy_count(control)
    first = m["first"] if m["first"] is not None else m["ready"]
    rsc = page.evaluate("""() => performance.getEntriesByType('resource').filter(r =>
      new URL(r.name).searchParams.has('_rsc')).reduce((n, r) => n + r.encodedBodySize, 0)""")
    return {"feedback_ms": round(first - m["t0"], 1), "ready_ms": round(m["ready"] - m["t0"], 1),
            "calls": None if before is None else after["requests"] - before["requests"],
            "supabase_bytes": None if before is None else after["response_bytes"] - before["response_bytes"],
            "rsc_bytes": rsc}


def p90(values):
    return sorted(values)[math.ceil(len(values) * 0.9) - 1]


def summary(samples):
    return {k: round(statistics.median(s[k] for s in samples), 1) if samples[0][k] is not None else None
            for k in ("feedback_ms", "ready_ms", "calls", "supabase_bytes", "rsc_bytes")} | {
                "p90_ready_ms": p90([s["ready_ms"] for s in samples]),
                "p90_feedback_ms": p90([s["feedback_ms"] for s in samples]),
                "max_ready_ms": max(s["ready_ms"] for s in samples),
            }


def run(args):
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    admin_key = os.environ["MONITOR_TEST_ADMIN_KEY"]
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if psycopg.conninfo.conninfo_to_dict(dsn).get("host") not in LOOPBACK:
        raise ValueError("Measurements require a local disposable database")
    for url in (api, args.base_url):
        if urlparse(url).hostname not in LOOPBACK:
            raise ValueError("Measurements run only against a local disposable stack")
    email, password, uid = create_user(api, admin_key)
    routes = [(label, text.format(case_label=args.case_label), target.format(case=args.case), check)
              for label, text, target, check in SIDEBAR]
    result = {"label": args.label, "one_way_ms": args.one_way_ms, "rounds": args.rounds}
    with psycopg.connect(dsn, autocommit=True) as conn:
        try:
            cases = [*CASES, args.case, *[f"2098/{n:04d}(COD)" for n in range(1, 10)]]
            conn.execute("""INSERT INTO public.monitor_watches(user_id,case_id)
                SELECT %s,case_id FROM monitor.legislative_case WHERE case_id=ANY(%s)""", (uid, cases))
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=args.chromium_executable)
                ctx = browser.new_context(base_url=args.base_url, locale="da-DK", viewport={"width": 1440, "height": 1000})
                page = ctx.new_page()
                page.goto("/login")
                page.get_by_label("E-mail", exact=True).fill(email)
                page.get_by_label("Adgangskode", exact=True).fill(password)
                page.get_by_role("button", name="Log ind", exact=True).click()
                page.wait_for_url(args.base_url.rstrip("/") + "/")
                page.wait_for_load_state("networkidle")
                # Full page loads: server response and first JavaScript.
                loads = {}
                for path in ("/", "/sag/" + quote(args.case, safe="") + "?fane=dokumenter", "/sager"):
                    page.goto(path, wait_until="load")
                    nav = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
                      const js = performance.getEntriesByType('resource').filter(r => r.initiatorType === 'script'
                        || r.name.endsWith('.js'));
                      return {ttfb: n.responseStart - n.requestStart, dcl: n.domContentLoadedEventEnd,
                              load: n.loadEventEnd, js_bytes: js.reduce((a, r) => a + (r.encodedBodySize || 0), 0)}; }""")
                    loads[path] = {k: round(v, 1) for k, v in nav.items()}
                result["page_loads"] = loads
                page.goto("/", wait_until="networkidle")
                samples = {label: [] for label, *_ in routes}
                for round_no in range(args.rounds + 1):  # The first round warms caches and is discarded.
                    for label, text, target, check in routes:
                        sample = navigate(page, label, text, target, check, args.proxy_control)
                        if round_no:
                            samples[label].append(sample)
                        page.wait_for_timeout(args.pause_ms)
                result["navigation"] = {label: summary(s) for label, s in samples.items()}
                # First visits: an empty client cache before every click.
                case_page = "/sag/" + quote(args.case, safe="") + "?fane="
                starts = {"Mine sager": "/indstillinger", "Fane Dokumenter": case_page + "moeder",
                          "Fane Møder": case_page + "datakilder", "Fane Datakilder": case_page + "dokumenter"}
                cold = {label: [] for label, *_ in routes}
                for _ in range(args.cold_rounds):
                    for label, text, target, check in routes:
                        page.goto(starts.get(label, "/"), wait_until="networkidle")
                        page.wait_for_timeout(300)
                        cold[label].append(navigate(page, label, text, target, check, args.proxy_control))
                result["navigation_first_visit"] = {label: summary(s) for label, s in cold.items()}
                result["samples"] = {"first": cold, "revisit": samples}
                cold_ready = [s["ready_ms"] for s in sum(cold.values(), [])]
                cold_feedback = [s["feedback_ms"] for s in sum(cold.values(), [])]
                result["overall_first_visit"] = {
                    "median_ready_ms": round(statistics.median(cold_ready), 1),
                    "p90_ready_ms": round(p90(cold_ready), 1),
                    "median_feedback_ms": round(statistics.median(cold_feedback), 1),
                    "p90_feedback_ms": round(p90(cold_feedback), 1)}
                all_ready = [s["ready_ms"] for s in sum(samples.values(), [])]
                all_feedback = [s["feedback_ms"] for s in sum(samples.values(), [])]
                result["overall"] = {"median_ready_ms": round(statistics.median(all_ready), 1),
                                     "p90_ready_ms": round(p90(all_ready), 1),
                                     "median_feedback_ms": round(statistics.median(all_feedback), 1),
                                     "p90_feedback_ms": round(p90(all_feedback), 1)}
                browser.close()
        finally:
            conn.execute("DELETE FROM auth.users WHERE id=%s", (uid,))
    with open(args.output, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps({"revisit": result["overall"], "first_visit": result["overall_first_visit"]}), args.label)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://127.0.0.1:3000")
    p.add_argument("--label", required=True)
    p.add_argument("--case", default=CASE)
    p.add_argument("--case-label", default="EU’s toldreform")
    p.add_argument("--chromium-executable")
    p.add_argument("--one-way-ms", type=float, default=0)
    p.add_argument("--proxy-control")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--cold-rounds", type=int, default=3)
    p.add_argument("--pause-ms", type=int, default=400)
    p.add_argument("--output", required=True)
    run(p.parse_args())
