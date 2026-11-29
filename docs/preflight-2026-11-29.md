# Teknisk validering før fase 1

Den 29. november 2026 kl. 13.51 dansk tid (12.51 UTC) blev 12 EU-adresser afprøvet fra cloudinstansen med projektets commit `07f0162caa2d295e668d33124b51028ff9399f14`. Cloudproxyen afviste alle 12 forbindelser under HTTPS CONNECT. Hver prøve modtog 0 byte fra kilden. Python, offlineprototypen, GitHub-læsning og browserstyring med systemets Chromium virkede på samme instans.

## Resultat for hver kilde

Alle rækker er GET-forsøg. »Proxy« er status for forbindelsen til værten. »Kilde« er HTTP-status fra selve tjenesten. En tankestreg betyder, at kilden aldrig nåede at svare. curl viste `000` i dette tilfælde og afsluttede med kode 56. Kolonnen »Modtaget« angiver det faktiske dataformat.

| Kilde og prøve | Proxy | Kilde | Modtaget | Brugbare data | Anvendt endpoint |
|---|---:|---:|---|---|---|
| Rådets dokumentregister, nummer 12969/26 med ikke-offentlige poster inkluderet i søgningen | 403 | — | Intet | Nej | <https://www.consilium.europa.eu/en/documents/public-register/public-register-search/?AllLanguagesSearch=false&DocumentLanguage=EN&DocumentNumber=12969%2F26&OnlyPublicDocuments=false> |
| Rådets dokument-RSS | 403 | — | Intet | Nej | <https://www.consilium.europa.eu/en/register/rss/LD.xml> |
| Rådets møde-RSS, Coreper | 403 | — | Intet | Nej | <https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=coreper> |
| Rådets møde-RSS, konkurrenceevnearbejdsgrupper | 403 | — | Intet | Nej | <https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=wp-compet> |
| Rådets mødekalender | 403 | — | Intet | Nej | <https://www.consilium.europa.eu/en/meetings/calendar/> |
| EU Law Tracker, webklient | 403 | — | Intet | Nej | <https://law-tracker.europa.eu/homepage?lang=en> |
| EU Law Tracker, API-opslag på tidslinjen for projektets foreslåede testsag | 403 | — | Intet | Nej | <https://law-tracker.europa.eu/notice/timeline?reference=2026_265&version=null&lang=en> |
| EUR-Lex, forside | 403 | — | Intet | Nej | <https://eur-lex.europa.eu/> |
| EUR-Lex, opslag på projektets foreslåede CELEX-nummer | 403 | — | Intet | Nej | <https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52026PC0590> |
| CELLAR, afgrænset SPARQL-forespørgsel med to CELEX-numre | 403 | — | Intet | Nej | [publications.europa.eu/webapi/rdf/sparql med den anvendte query](https://publications.europa.eu/webapi/rdf/sparql?query=SELECT+%3Fcelex+%3Fwork+WHERE+%7B+VALUES+%3Fcelex+%7B+%2232014L0024%22+%2252026PC0590%22+%7D+%3Fwork+%3Chttp%3A%2F%2Fpublications.europa.eu%2Fontology%2Fcdm%23resource_legal_id_celex%3E+%3Fcelex+%7D+LIMIT+4) |
| Rådets PDF, CM 4835/2026 REV 1, dansk URL | 403 | — | Intet | Nej | <https://data.consilium.europa.eu/doc/document/CM-4835-2026-REV-1/da/pdf> |
| Rådets PDF, samme dokument og revision, engelsk URL | 403 | — | Intet | Nej | <https://data.consilium.europa.eu/doc/document/CM-4835-2026-REV-1/en/pdf> |

**Årsagen i denne instans.** Miljøstatus rapporterede en aktuel, håndhævet, begrænset netværkspolitik med nul egne domæner. Ingen af de fem EU-værter eller de to Playwright-downloadværter indgik i den effektive liste. Alle syv fandtes i det gemte konfigurationsudkast. En kontrol af dokument-RSS uden for kommandosandkassen gennem samme cloudproxy gav også CONNECT 403 og 0 byte. Som positiv kontrol hentede Python-klienten Requests pakkemetadata fra en tilladt vært med HTTP 200 og `application/json`. De 6.811 byte indeholdt det forventede pakkenavn og version. [PyPI-kontrol](https://pypi.org/pypi/requests/2.34.2/json)

Afvisningen skete før et HTTP-svar fra EU-værten. Kildernes egen driftsstatus, aktuelle brugsvilkår, registerposter, sideinddeling, feedindhold og møderelationer er derfor uafklarede. Det samme gælder testsagens identifikatorer. For begge PDF-adresser stoppede downloadforsøget ved proxyen. Offentlighed, tilgængelige sprog, sidetal og tekstmængde kan først vurderes, når kilden svarer. [Kildeoversigt i kravspecifikationen](../SPECIFICATION.md)

## Grundlag for API- og PDF-prøverne

Law Tracker-opslaget følger den OpenCLI-adapter, som projektet henviser til. Ved commit `2747a10fc833dce6b8a754fe5f646308b7655ca0` kalder adapteren `GET /notice/timeline` med `reference`, `version=null` og `lang=en`. Dens konverteringsfunktion oversætter `2026/0265(COD)` til `2026_265`. Det dokumenterer valget af URL. Bekræftelse af den aktuelle officielle webklients kald og API'ets JSON-svar kræver liveadgang. [Tidslinjekald](https://github.com/aborruso/opencli/blob/2747a10fc833dce6b8a754fe5f646308b7655ca0/plugins/law-tracker/timeline.js#L23) · [Vært, sprog og konvertering](https://github.com/aborruso/opencli/blob/2747a10fc833dce6b8a754fe5f646308b7655ca0/plugins/law-tracker/shared.js)

CELLAR-prøvens GET-URL indeholdt denne forespørgsel i parameteren `query`. Klienten bad om `application/sparql-results+json`. Forespørgslen omfatter en kontrolidentifikator og projektets foreslåede CELEX-nummer.

```sparql
SELECT ?celex ?work WHERE {
  VALUES ?celex { "32014L0024" "52026PC0590" }
  ?work <http://publications.europa.eu/ontology/cdm#resource_legal_id_celex> ?celex
} LIMIT 4
```

De to PDF-adresser kommer fra prototypens liveprøve. Downloadforsøget bad om `application/pdf`, havde en grænse på 8 MiB og 25 sekunder og beholdt svar i hukommelsen. Ved et vellykket svar kontrollerer prøven `%PDF-` og bruger PyMuPDF til at læse tekst pr. side. Kun det særskilte lokale forsøg med en syntetisk tosiders PDF nåede tekstudtrækket. Det genfandt både den danske og den engelske testtekst. [Dokumentreference og sproglinks i prototypen](../poc/poc.py)

## Værktøjer og kørte kontroller

| Kontrol | Observeret resultat |
|---|---|
| Python og afhængigheder | Projektets `.venv` brugte Python 3.12.14 med Requests 2.34.2, PyMuPDF 2.2 og Playwright 1.65.2. Alle tre kunne importeres. `pip check` fandt ingen brudte afhængigheder. |
| Alle eksisterende offline-tests | Repoets ene dokumenterede offlinekørsel bestod med assertions slået til. Tre fixtureposter gav to dokumentgrupper. Testen kontrollerede tillæg, ny version, uændret import, ændret adgang og ét dansk og ét engelsk fuldtekstmatch i SQLite FTS5. |
| Playwrights medfølgende Chromium | Installationen af build 1255 (Chrome for Testing 159.0.8154.6) afsluttede med kode 1. Downloaden fik `403 Domain forbidden` både i og uden for kommandosandkassen via cloudproxyen. Standardkaldet `p.chromium.launch(headless=True)` meldte, at den tilhørende headless-eksekverbare fil manglede. [Download-URL fra installationsprogrammet](https://cdn.playwright.dev/builds/cft/159.0.8154.6/linux64/chrome-linux64.zip) |
| Playwright med systemets Chromium | Med `executable_path="/usr/bin/chromium"` startede Chromium 156.0.8078.79 i headless-tilstand. Playwright klikkede på knappen »Afprøv« på en lokal testside og læste »Klar« fra DOM'en efter JavaScript-hændelsen. |
| Git og GitHub | Git 2.56.1 læste både fjernrepoets HEAD og `refs/heads/main`. Begge matchede den fulde lokale commit øverst i rapporten. `git fsck --full --no-dangling` og `git diff --check` afsluttede med kode 0. |

Projektkommandoerne blev kørt fra checkoutets rod.

```bash
cd /workspace/EU-Legislative-Monitor
.venv/bin/python -m pip --disable-pip-version-check --no-cache-dir check
.venv/bin/python poc/poc.py
PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/ms-playwright" .venv/bin/python -m playwright install chromium
git ls-remote --exit-code origin HEAD refs/heads/main
git rev-parse --verify 'HEAD^{commit}'
git fsck --full --no-dangling
git diff --check
```

Den selvstændige RSS-kontrol nedenfor viser begge statusfelter. For kildeprøverne i tabellen blev samme måling kombineret med en GET pr. URL i serien, et formatspecifikt `Accept`-hoved, en 8 MiB-grænse, en forbindelsesfrist på 7 sekunder og en samlet frist på 25 sekunder. TLS-verifikation og miljøets proxy var aktive.

```bash
curl --silent --show-error --max-time 15 --output /dev/null \
  --write-out 'CONNECT=%{http_connect} source=%{http_code} type=%{content_type} bytes=%{size_download}\n' \
  'https://www.consilium.europa.eu/en/register/rss/LD.xml'
```

## Status for fase 1

Miljøet er klar til offlineudvikling. Livevalidering af fase 1 kræver en instans, hvor de fem EU-værter fra tabellen er effektivt tilladt. For den fastlagte Chromium-installation gælder det også `cdn.playwright.dev` og `playwright.download.prss.microsoft.com`. Når disse regler er aktive på opgavens instans, kan kildeprøverne og browserinstallationen gentages.
