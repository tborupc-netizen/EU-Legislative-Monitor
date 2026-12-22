# Ydelse i den daglige produktionskørsel

## Baseline på `0938948`

GitHub Actions API leverede trin og logs for de 20 seneste `production.yml`-kørsler på `main` 17.–21. december 2026. Jobtiden måles fra start på runneren til afslutning. De fem indsamlinger omfattede 10 sager hver. Kildeopslag, køarbejde og mængden af nye data kan have varieret. `Indsamling` nedenfor omfatter genlæsning af checkpoint, kilder, publicering og notifikationer i samme trin.

| Dato | Run-id | Resultat | Job, s | Installation, s | Indsamling, s |
|---|---:|---|---:|---:|---:|
| 17/12 | 50038090887 | Delvis | 399 | 12 | 375 |
| 18/12 | 50278006614 | Delvis | 1.748 | 15 | 1.721 |
| 19/12 | 50474681897 | Gennemført | 396 | 16 | 370 |
| 20/12 | 50612149065 | Delvis | 989 | 11 | 965 |
| 21/12 | 50795836467 | Gennemført | 1.973 | 15 | 1.943 |

Indsamlingerne havde median **16:29** og p90 (nærmeste rang) **32:53**. Indsamlingstrinnet optog 93–98 % af jobtiden. Regressionstesten tog 4–5 s, artefakttrinnene tilsammen 2–4 s. De 14 oversprungne jobs tog 21–56 s (median 25,5 s), i alt 460 runner-sekunder før eventuel faktureringsafrunding. Det sidste job fejlede i `apt-get update` med HTTP 403 (exit 100), inden indsamleren startede. De seneste 12 RSS-kørsler var separate jobs. RSS skriver til inbox-tabeller, mens produktionsjobbet læser de gemte poster og publicerer den fælles collector-lineage.

Kilder til baselinen kan læses med `gh run list -w production.yml -b main -L 20`, `gh api repos/tborupc-netizen/EU-Legislative-Monitor/actions/runs/<id>/jobs` og `gh api repos/tborupc-netizen/EU-Legislative-Monitor/actions/runs/<id>/logs`. Loggene for indsamlingerne viser 8–69 problemer, men summerer ikke tid pr. kilde eller pr. fase. Download af JSON-rapporten via GitHubs signerede artefaktlink returnerede HTTP 403 i dette miljø. [Længste kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/50795836467) · [Installationsfejl](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/50809114719)

## Ændringer

- Law Tracker og CELLAR kører samtidig med én seriel klient pr. kilde. Begge starter med sagsnummeret og samles i den hidtidige orden, før identitet, kendte dokumenter og relationer kontrolleres. Database, SQLite, PDF-arbejde og notifikationer har fortsat én skriver. Arbejdet afvikles i samme runnerjob.
- Østrigs parlament bruger ét HTTP-forsøg pr. opgave og samme socket-timeout på 16 s. En fejlet opgave prøves igen gennem den eksisterende kø. Tre netværksfejl eller gatewayfejl i træk standser kilden i den aktuelle kørsel. Rate limits, `Retry-After`, robots-kontrol og seriel forespørgselsafstand gælder fortsat. Dækningsfejl registreres som delvis eller blokeret selv ved en senere budgetgrænse. CELLAR, RSS, allerede fundne WK-lister og PDF-hoveder kan fortsætte.
- Den særskilte østrigske søgning efter WK-lister reserverer plads til ældre år, når det aktuelle år fylder flere sider. Sidetallet og allerede fundne rækker bevares i checkpointet. Genbesøgsintervaller og den almindelige, rullende østrigske kø er bevaret. Genbesøg og kildebelæg bruges også til at opdage adgangsændringer.
- `pip` genbruger downloads baseret på kravfilerne. Runneren installerer Poppler, hvis `pdftotext` mangler. RSS og produktion deler afhængighedssættet. Planlagte reservekørsler benytter stadig den eksisterende tidsgate. En ny kontrol under advisory lock lukker mellemrummet mellem den første gate og overtagelse af låsen.
- `production.json` og Actions viser tider i `phases_s`. Identifikation af sagsanmodninger, Law Tracker, CELLAR, valgfrie identitetskilder, Rådets RSS og arkiv, register, Østrig, WK-lister, mødeprojektion, PDF-hoveder, lokal SQLite, dækningsrapport, checkpoint og notifikationer kan følges særskilt. `http_attempts` viser forsøgsantal, fejlede forsøg og HTTP-tid pr. kilde. Tracker/CELLAR kan overlappe. `checkpoint_store` ligger inden i `database_publication`, som igen ligger inden i `collection_and_publication`.

Publiceringen bruger allerede `COPY` til staging og `IS DISTINCT FROM` ved opdatering, så uændrede rækker bevarer deres row versions. Den autoritative checkpointkopi ligger i samme transaktion som publiceringen. Der er intet belæg endnu for at ændre kompression, totalopbevaring, databasetransaktion eller notifikationskø. Der er ingen database- eller konfigurationsmigration til denne ændring.

## Sammenlignelig måling i et isoleret miljø

`PYTHONPATH=<checkout> python tests/performance/collection_replay.py` blev kørt mod `0938948` og PR-branchens kode med samme testprogram. Der er ti syntetiske sager, 20 kilderesultater og samme rækkefølge og dækning i begge versioner. Målingen låner ingen produktionsadgang.

| Scenarie | Før | Efter | Forskel |
|---|---:|---:|---:|
| Indsamling af de skriptede svar, median af syv | 0,631 s | 0,435 s | −31 % |
| Østrig uden svar, simuleret ur, samme tre køopgaver | 104,5 s / 6 HTTP-forsøg | 52,0 s / 3 HTTP-forsøg | −50 % tid |

De to scenarier måler ændringerne under kontrollerede forhold. De giver hverken et estimat for Actions-forbrug eller dokumentation for 30–50 % kortere produktionsjob. Fase 6E målte, at 120 tilladte østrigske opslag alene kan tage omtrent 20 min ved 4 s afstand og gennemsnitligt 4,7 s svartid. Dækningen kræver fortsat disse opslag, når der er relevant arbejde. Østrigs andel af de fem historiske jobtider kan ikke beregnes ud fra de tilgængelige logs. [Fase 6E](phase-6e-report.md) · [Østrigs vilkår og målinger](phase-6d-report.md)

## Driftsplan og rollback

Efter godkendelse kan koden indgå i den almindelige produktionsplan uden særskilt kørsel eller ændring af secrets, tidsbudgetter og kildebudgetter. Gennemgå efterfølgende 10 faktiske indsamlinger med `phases_s`, HTTP-forsøg, antal aktive sager, historiske åbne opgaver og PDF-arbejde. Skeln reservekørsler fra indsamlingsjobs. Sammenlign kun ensartet arbejdsbyrde, og kontrollér om median, p90 og Actions-minutter når målene. Den almindelige CPU-, kilde- og skriveprofil afgør, om checkpointkompression eller yderligere inkrementel projektionslogik fortjener et særskilt forsøg.

Ved rollback kan ændringscommitten rulles tilbage i næste ordinære release. Det eksisterende checkpointformat, aktiverede kilder, notifierings-outbox og mail-idempotens fortsætter på det senest publicerede checkpoint. En rollback kræver ingen gendannelse af gamle data, genkørsel af historik eller mails.

Lokale kontroller omfatter `python -m unittest discover -s tests` og `python -m unittest discover -s tests/postgres` med en separat PostgreSQL 17-database. Scenarierne dækker lås, afbrudt publicering, checkpoint, mail-outbox, kildefejl, robots-regler og genoptagelse af historiske søgninger. CI-status fremgår af PR'en.
