# Fase 6A.2 – hurtigere klik og fælles cache

Basen er `76cbd6b` på `main`, efter at migrationen `20261222000100` blev installeret i produktion 22. december 2026. Ejeren oplevede fortsat appen som langsom. [Fase 6A.1](phase-6a-1-report.md)

## Årsager

- Siden skifter først, når serveren er færdig, og hentningen begyndte først ved klikket.
- »Mine sager« brugte 15 databasekald og en sag 12 ved hvert besøg, selv om de indsamlede data kun ændres ved indsamling. Et enkelt trivielt kald tog 17 ms alene og 47–78 ms, når 12 kørte samtidig.
- Standard-prefetch sendte 32–64 kald pr. sidevisning uden sidernes data. Et klik lige efter åbning ventede ofte på dem.

## Ændringer

- **Hentning ved hensigt.** `components/nav-link.tsx` henter hele målsiden, når markøren hviler på linket i 50 ms, eller når det får tastaturfokus eller berøres. Synlige links henter ikke længere noget af sig selv.
- **Fælles cache af indsamlede data.** `lib/corpus.ts` gemmer kun data, som RLS viser ens til alle indloggede. Nøglen indeholder seneste kørsel, dansk dato, en periode på 6 timer og buildet. En forældet post bruges derfor ikke, mens en ny hentes. Mangelfulde læsninger gemmes ikke. Operatørens vurdering tømmer cachen. Sessionen kontrolleres før hvert opslag, og brugerens egne rækker læses hver gang.
- **Browserens sidecache** holder i 5 minutter i stedet for 30 sekunder. Handlinger, login og logout tømmer den som før.

Det ændrer beslutningen i fase 6A og 6A.1 om ikke at bruge en delt cache. Ejeren godkendte det 23. december 2026. Der er ingen databasemigration.

## Målinger

Lokalt, 23. december 2026: dagens produktions-checkpoint (10 fulgte sager), Supabases PostgreSQL 17, GoTrue, PostgREST 13.0.7, produktionsbuild og Chromium. 2 ms ekstra pr. rundtur mellem webserver og database. Klik er målt med 40 ms netværk mellem browser og webserver. Tallene viser forskellen mellem versionerne, ikke svartider i produktion.

| Måling, median | Før | Efter |
|---|---:|---:|
| Klik på sag efter 150 ms over linket (2 × 9 klik) | 338 / 357 ms | 155 / 122 ms |
| Klik på »Mine sager«, samme måde (2 × 9 klik) | 367 / 350 ms | 136 / 127 ms |
| Klik på sag uden at hvile på linket (5 klik) | 338 ms | 199 ms |
| Klik på sag straks efter åbning (5 klik) | 819 ms | 200 ms |
| Prefetch-kald ved åbning af »Mine sager« | 32 | 0 |
| Databasekald, »Mine sager« / sag | 15 / 12 | 3 / 4 |
| Serversvar »Mine sager«, database begrænset til 0,15 CPU | 1.009 ms | 136 ms |
| Serversvar for en sag, samme begrænsning | 494 ms | 116 ms |

Klik straks efter åbning svingede før ændringen: medianen var 325–826 ms i fire målinger. Det første besøg efter en ny indsamling fylder cachen og koster det samme som før.

## Kontrol

- `tests/phase3/shared_cache.py` (ny, kører i Fase 3-workflowen): deling mellem brugere, ny kørsel, personlige sager, krav om login, mangelfuld læsning og operatørens vurdering.
- `tests/phase3/browser.py`, `accounts.py` og `consistency.py` bestod lokalt, den sidste med 1.000 syntetiske grunddokumenter og tre rigtige sager.
- 47 af 47 webhjælpertests, ESLint og typecheck bestod. Teksten på 19 sider var ens før og efter.

## Begrænsninger og rollback

- Kolde starter på Vercel og svartider i produktion er ikke målt. Vercel afviste forespørgsler fra testmiljøet med HTTP 403.
- Next.js gemmer ikke poster over 2 MB. En så stor sag læses fra databasen hver gang som før.
- »Kildestatus« og »Indstillinger« læses fortsat direkte.
- Ændringen kan rulles tilbage alene ved at rulle webudgivelsen tilbage.
