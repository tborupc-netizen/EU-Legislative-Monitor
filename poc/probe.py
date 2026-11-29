"""Inspect search form and network traffic from a real browser. No guessed API."""
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch(headless=False)
    page=browser.new_page()
    def report(r):
        if 'consilium.europa.eu' in r.url and r.resource_type in ('document','xhr','fetch'):
            print(r.method,r.url,flush=True)
    page.on('request',report)
    page.goto('https://www.consilium.europa.eu/en/documents/public-register/public-register-search/',wait_until='domcontentloaded')
    print(page.locator('form').evaluate_all('(forms) => forms.map(f => ({action:f.action,method:f.method,fields:[...f.elements].map(e=>({name:e.name,type:e.type}))}))'))
    print('Search manually for 2026/0265(COD), then separately Public Procurement Act; leave Public documents only unchecked. Inspect printed requests and pagination.')
    page.pause()
    browser.close()
