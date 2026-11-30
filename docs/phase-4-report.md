# Fase 4 – automatisk drift og notifikationer

Fase 4 gør monitoren selvkørende. Brugeren tilføjer en sag i webapplikationen, og den daglige kørsel identificerer den i officielle kilder, henter den historisk, publicerer data og checkpoint til PostgreSQL i én transaktion og danner én dansk dagsmail pr. bruger. Produktionsmails er slået fra som standard. Der er ikke oprettet Supabase-projekt, Resend-konto, Vercel-projekt eller andre eksterne ressourcer, og der er ikke sendt mails. [Produktionsopsætning](production-setup.md) · [Datakilder](data-sources.md#fase-4-identifikation-af-nye-sager) · [Syntetisk dagsmail](../examples/dagsmail-syntetisk.txt)

## Fase 1B’s måleperiode

Måleperioden kører uændret. Fase 4 har ikke ændret [fase 1B-workflowen](../.github/workflows/phase-1b.yml), dens tidsplan eller dens artifacts. Produktionen bruger en særskilt historik i PostgreSQL.

Status 30. november 2026 kl. 23 dansk tid: **1 af 10 hverdage er observeret**, og den var fuldt afstemt. Det er mandag den 30. november. Kørslen den 29. november var en manuel søndagskørsel, som ikke tæller som hverdag. Den næste planlagte måling er tirsdag den 1. december.

| Kørsel | Hændelse | Planlagt / faktisk start (UTC) | Resultat |
|---|---|---|---|
| [46319257239](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46319257239) | Manuel, søndag 29. november | – / 22.42 | Gennemført, ikke hverdag |
| [46491493494](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46491493494) | Planlagt, mandag 30. november | 06.17 / 19.06 | Gennemført, fuld afstemning |

**Feedoverlap.** Mellem aflæsningerne 29. november 22.43 UTC og 30. november 19.07 UTC havde LD 484 fælles og 16 nye GUID’er ud af 500. LPD havde 489 fælles og 11 nye. Der var ingen markerede huller eller ugyldige vinduer. Et positivt overlap over ca. 20 timer udelukker ikke kortlivede poster.

**Kildefejl.** Law Tracker og CELLAR blev afstemt for alle tre sager. PDF-batchen på otte filer gav to CELLAR-filer med HTTP 406, hver registreret som forsøg og downloadfejl, og én fil med enkelte tekstløse sider. For udbudsforordningen havde fire filer status downloadfejl. HTTP 406 fra CELLAR er en kendt, uafklaret kildebegrænsning, ikke et adgangsafslag.

**Forsinkelse.** Den planlagte kørsel startede 12 timer og 49 minutter efter planen. Det er en observeret GitHub Actions-forsinkelse, ikke en kildefejl. Fase 4’s produktionsworkflow håndterer dette med to UTC-triggere og en dansk datoregel, men kan ikke forhindre forsinkelser hos GitHub.

**Ingen ændringer i dokumenttallet.** Grunddokumenter og versioner var de samme som 29. november: told 74 / 103, udbud 25 / 32, AI 21 / 33. Tre nye møderegistreringer kom fra RSS. Én hverdag er ikke nok til at vurdere normal omsætning eller dækning over perioden. Produktionsmails bør først aktiveres, når de ti hverdage er gennemgået.

## Arkitektur

```
GitHub Actions (06.23 dansk tid)            Supabase PostgreSQL
  ├─ tidsvindue og PostgreSQL-lås   ───────▶  monitor.production_run
  ├─ gendan nyeste checkpoint      ◀───────  monitor.collector_checkpoint (+ lineage)
  ├─ identificér sagsanmodninger   ◀──────▶  monitor.case_request_job / public.monitor_case_requests
  │     └─ Law Tracker + CELLAR (faste endpoints)
  ├─ indsaml alle aktive sager (RSS, Law Tracker, CELLAR, PDF-batch)
  ├─ publicér data + checkpoint + run i én transaktion ───▶ monitor.*
  ├─ dan dagsmails (baseline, filtre, idempotens) ───▶ monitor.notification(_item)
  ├─ send via Resend (kun ved eksplicit aktivering)
  └─ driftsadvarsler uden gentagelser ───▶ monitor.operational_alert
```

### 1. Sagsanmodninger

- **Input er data.** `monitor.normalize_identifier` er den eneste parser ved indgangen. Den accepterer sagsnummer (`2023/0156(COD)`, `COD/2023/0156`, `2023/0156/COD`, `2023_156`), COM og dansk KOM med eller uden `final`/`endelig`, `COM/2023/0258/FIN`, CELEX og links fra `eur-lex.europa.eu` og `law-tracker.europa.eu`. Alt andet afvises, også andre værter, `http`, brugernavne i URL’er og SQL-lignende tekst. Python har et spejl, og testene kører begge parsere på samme tabel.
- **Fælles kø.** En post pr. kanonisk identifikator i `monitor.case_request_job` deduplikerer flere brugere. Identifikationen ender altid i det kanoniske sagsnummer, og indsamlingskonfigurationen har sagsnummeret som nøgle. To brugere, der beder om `KOM(2020) 825 endelig` og et EUR-Lex-link med `CELEX%3A52020PC0825`, giver derfor én indsamlet sag og to overvågninger.
- **Verifikation.** Kun faste endpoints med URL-kodede tokens. CELEX og COM slås op som præcise CELLAR-aliaser. Proceduren bekræftes i Law Tracker eller CELLAR. Modstridende procedurer, flere procedurer eller ingen procedure giver “Kunne ikke identificeres”. Transportfejl giver “Teknisk fejl” og op til tre automatiske forsøg med 6 timers mellemrum.
- **Statusser.** Afventer behandling, identifikation i gang, dataindsamling i gang, klar, delvist indsamlet, kunne ikke identificeres, teknisk fejl og annulleret. En sag er klar, når publiceringen indeholder både Law Tracker- og CELLAR-identitet for den. Mangler en af dem, er den delvist indsamlet. En påbegyndt identifikation, der ikke afsluttes inden for to timer, bliver en teknisk fejl.
- **Kontrol.** En bruger kan annullere en afventende eller afsluttet anmodning. Den fælles post stoppes kun, når ingen anden bruger venter. Genforsøg er tilladt efter en afsluttet fejl, højst én gang i timen og ti gange i alt. Højst 20 åbne anmodninger pr. bruger og fem identifikationer pr. kørsel.
- **Initial historisk indsamling.** En ny sag indsamles i samme kørsel, som identificerer den, og får en ekstra PDF-batch på op til otte filer ud over den fælles rotation.

### 2. Produktionsworkflow

[production.yml](../.github/workflows/production.yml) kører dagligt inklusive weekender og kan startes manuelt. Den er slået fra, indtil repositoryvariablen `MONITOR_PRODUCTION_ENABLED` er `true`, og bruger GitHub-miljøet `production` til hemmeligheder. To UTC-triggere (04.23 og 05.23) giver 06.23 dansk tid både i vinter- og sommertid. Indsamleren springer en planlagt start over før kl. 06 dansk tid og efter en gennemført kørsel samme danske dato. Den anden trigger bliver derfor et genforsøg. Concurrency-gruppen og en PostgreSQL-sessionlås forhindrer parallelle skrivninger. Workflowen kører de offline regressionstests før skrivning.

Kørslen henter aktive sager fra `monitor.collection_config`, behandler anmodninger, læser de otte RSS-feeds, afstemmer Law Tracker og CELLAR, registrerer dokumenter, revisioner, rettelser, tillæg, adgangsændringer, møder, mødeændringer og relationer, indekserer en begrænset PDF-batch og publicerer. Rådets HTML hentes fortsat ikke automatisk. Fejl og mulige dækningshuller gemmes i `monitor.production_run`, `source_check` og `collection_run`.

### 3. Vedvarende historik

SQLite er fortsat indsamlerens arbejdsformat, men den kumulative fil gemmes nu i PostgreSQL.

- **Én historik pr. database.** `monitor.collector_lineage` har ét lineage-id. Et checkpoint skal bære samme id, have alle databasens publicerede kørsler med samme observationstid og indeholde den nyeste publicerede kørsel. Ellers afvises det.
- **Ingen utilsigtet nulstilling.** En tom database kræver `checkpoint bootstrap` eller den eksplicitte `--initialize`. En database med publicerede kørsler uden lineage afvises.
- **Intet tab ved fejl.** Data, det komprimerede checkpoint og kørselsrecorden skrives i samme transaktion. En fejl før eller under publicering ændrer intet. Næste kørsel fortsætter fra det forrige checkpoint.
- **Ingen ældre adgangsdata over nyere.** Ældre og fremmede checkpoints afvises. Adgangsbeskyttelsen fra fase 2 består.
- **Ikke kun artifacts.** De syv nyeste checkpoints ligger i PostgreSQL. `checkpoint export` giver en verificeret fil til privat lager. `checkpoint recover` genskaber korpusset i en ny tom database med samme lineage. Actions-artifactet er en ekstra kopi i 30 dage.
- **Sikker genkørsel.** Samme checkpoint kan publiceres igen uden virkning, fordi importkvitteringen har checkpointets SHA-256.

**Fase 1B som baseline.** `checkpoint bootstrap` læser fase 1B-filen skrivebeskyttet, registrerer dens SHA-256 og navn som oprindelse, stempler en kopi med en ny lineage og publicerer den. Fase 1B fortsætter i sine artifacts. Bagefter afviser produktionsdatabasen alle fase 1B-checkpoints, fordi de mangler produktionens lineage. Prøven med artifact `phase-1b-state-46491493494-1` gav baseline-SHA-256 `b1add8b7e077e64d1b56b04724246dd3f75bbf8cea638a0397fb32b0d9e7980d`, 168 versioner, 592 tekstsider og et checkpoint på 5.455.872 byte, komprimeret til 761.204 byte.

### 4. Ændringer og notifikationer

SQLite-indsamleren registrerer nu også nye dagsordenspunkter og dagsordensversioner på kendte møder samt nye eller nyligt bekræftede relationer mellem en kendt version og en sag. Notifikationslaget oversætter ændringer til kategorier:

| Kategori | Hændelser | Regel |
|---|---|---|
| Grunddokumenter | `new_document` | Nyeste version vises |
| Revisioner, tillæg og rettelser | `new_revision`, `new_addendum`, `new_corrigendum`, `new_version` | |
| Offentlige sprogudgaver | `new_language`, sprogadgang ændret til offentlig | Kun valgte sprog. Ikke-offentlig metadata giver ingen mail |
| Offentlighedsstatus | `access_changed`, `language_access_changed` | Tab af belæg (`unknown`) er ikke en ændring |
| Møder | Nyt, flyttet, aflyst, ændret status | Nye møder kun ved bekræftet sagsrelation. Ændringer også ved sandsynlig |
| Dagsordener | `new_agenda_item` | Kun bekræftede møder. Dagsordensoverskrifter skal nævne sagen |
| Dokumentrelationer | `case_document_link`, `meeting_document_link` | Kun bekræftede relationer |

**Baseline.** Ændringer fra den kørsel, der første gang indsamlede en sag, er historik for alle (`monitor.case_activation`). En overvågning ser kun ændringer efter oprettelse eller genaktivering (`notify_after`, sat af databasen). Første import af en ny sag giver derfor ingen mail.

**Idempotens.** `monitor.notification_item` har primærnøglen bruger, sag og ændring, så samme ændring kun indgår én gang. Hver bruger får højst én dagsmail pr. dansk dato med nøglen `digest-<bruger>-<dato>`. Ved genkørsel samme dag dannes ingen ny mail, og nye ændringer venter til næste dag. Ændringer, som brugerens filtre udelukker, markeres som behandlet uden mail. Mailen gemmes færdigrenderet før første forsøg.

**Driftsadvarsler.** Kildefejl i Law Tracker, CELLAR, RSS og identitet, dækningshuller, fejlede kørsler, tekniske fejl i anmodninger og uafklaret mailstatus får en signatur i `monitor.operational_alert`. Kun nye eller genopståede signaturer giver én samlet advarsel til `MONITOR_ALERT_EMAIL`. Fejl i enkelte PDF-filer giver ingen advarsel.

### 5. Resend og dagsmail

Mailen findes i HTML og ren tekst på dansk. Den grupperer pr. sag med titel og sagsnummer og viser nye dokumenter og versioner, offentlighedsstatus, offentliggjorte PDF-sprog adskilt fra sprog i metadata, ændret mødeinformation, links til applikationen, verificerede officielle links (kun `https` på `europa.eu`) og dækningsbegrænsninger. Kildetitler HTML-escapes og gengives uændret. Hver version nævnes én gang pr. afsnit. [HTML-eksempel](../examples/dagsmail-syntetisk.html) · [Skærmbillede](screenshots/phase-4/dagsmail-syntetisk.png)

Tilstande: `off`, `dry-run` (standard) og `send`. `send` kræver også `MONITOR_PRODUCTION_EMAILS=enabled`, `MAIL_FROM` og en Resend-nøgle, ellers stopper kørslen før indsamling. `notify preview` skriver dagens mails til filer uden at skrive i databasen. Testene bruger `MemoryTransport`, der efterligner Resends idempotens. Resend-adapteren sender `Idempotency-Key` og klassificerer svar efter Resends dokumentation: 200 sendt, 409 `concurrent_idempotent_requests`, 5xx, timeout og netværksfejl uafklaret og genforsøgt med samme nøgle inden for 23 timer, 429 `rate_limit_exceeded` genforsøgt, 409 `invalid_idempotent_request`, 4xx og 422 fejlet. En uafklaret mail sendes aldrig igen efter nøglens levetid.

### 6. Indstillinger

Indstillingssiden har nu en global daglig mail og pr. sag aktiv overvågning, mailnotifikationer, dansk og engelsk og syv hændelsestyper, herunder mødeopdateringer og ændret offentlighedsstatus. Eksisterende indstillinger bevares. En tom liste af hændelsestyper betyder fortsat alle. RLS sikrer, at brugeren kun læser og skriver egne rækker. Databasen sætter baseline og ignorerer et forsøg på at sætte den selv. Siden viser de seneste dagsmails med status.

### 7. Brugergrænseflade

Designet er uændret. Nye officielle shadcn/ui-komponenter er Switch og Checkbox fra registret (New York), med importen tilpasset projektets eksisterende `@/lib/utils`. CLI’en ville tilføje en ny npm-pakke for samme funktion. Den blev ikke installeret.

- **Titler:** Mange dagsordener har kun organets navn som titel, f.eks. “Working Party on Customs Union”. Når kildens dokumentlink angiver en betegnelse, f.eks. “Provisional agenda” i Law Tracker, gemmes den som `subject_label` og vises som “Emne ifølge kildens dokumentlink: Foreløbig dagsorden”. Den oprindelige titel bevares. Mangler titel, vises “Titel ikke oplyst i kilden”.
- **Mødedubletter:** `monitor_meeting_duplicates` markerer registreringer fra forskellige kildefamilier med samme dato og forenelige organer, f.eks. RSS’ “Competitiveness Council” og CELLAR’s procedurehændelse “Council” den 3. december 2026 for udbudssagen. Belægget er enten en fælles dokumentversion eller samme dato og organ. Registreringerne vises som “Mulig dublet” og slås aldrig sammen.
- **Dashboard:** kommende møder viser organ eller rådsformation og sag, og to nye paneler viser seneste indsamlingsstatus med strukturelle begrænsninger og åbne anmodninger.
- **Dokumenter:** filtre for dokumenttype, datointerval og sprog. Kolonnen PDF viser offentliggjorte DA/EN-filer, og “Sprog i metadata” viser kildernes sprogudgaver.
- **Søgning:** et sidetræf linker til `…/pdf#page=N`. Browserens PDF-fremviser bestemmer, om fragmentet respekteres.
- **Datakilder:** seneste produktionskørsler og kendte strukturelle begrænsninger.
- **Tilføj sag:** status, fremdriftstrin, annullering og genforsøg.

### 8. Sikkerhed

- `monitor_collector` har ingen login, er ikke superbruger og har ikke `BYPASSRLS`. Den får adgang via eksplicitte policies og grants. En loginrolle oprettes uden for migrationerne. Testen kører hele produktionsforløbet som en sådan rolle og bekræfter, at den ikke kan oprette tabeller i `public`.
- Webprojektet bruger kun `NEXT_PUBLIC_SUPABASE_URL`, publishable key og brugerens session. Databaseforbindelse, Resend-nøgle og modtageradresser findes kun hos indsamleren. Brugernes adresser læses gennem en `SECURITY DEFINER`-funktion, som `authenticated` ikke må kalde.
- Inputs fra workflow-dispatch sendes som miljøvariabler, ikke som skript.
- Afhængigheder: `pip-audit` 2.10.1 fandt ingen kendte sårbarheder i `requirements-postgres.txt` og `tests/phase3/requirements.txt` den 30. november 2026. `npm audit` fandt 0 sårbarheder i `web/package-lock.json`. Begge kontroller kører nu i CI.

## Testresultater

Syntetiske tests bruger konstruerede observationer uden netværk. Live-tests bruger de officielle kilder og er markeret som sådan.

| Kørsel | Miljø | Resultat |
|---|---|---|
| `python -m unittest discover -s tests -v` | Lokalt, Python 3.13, uden netværk | 59 tests bestået, heraf 16 nye i `tests/test_phase4.py` |
| `python -m unittest discover -s tests/postgres -v` | Lokalt, PostgreSQL 16.15 | 25 tests bestået, heraf 11 nye i `tests/postgres/test_production.py` |
| Samme suites | CI, Python 3.12 og PostgreSQL 16 ([kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46526159912)) | 59 og 25 tests bestået. `pip-audit` fandt ingen kendte sårbarheder |
| `npm run lint`, `typecheck`, `build`, `npm audit` | Lokalt Node 22, CI Node 24 | Bestået. 0 sårbarheder |
| Genererede typer | CI, Supabase CLI 2.75.0 | `web/lib/database.types.ts` er identisk med `supabase gen types` |
| Fase 3-browsertest uden fase 4-tjek | CI | Bestået med den nye brugergrænseflade |
| Fase 1B-regression med kun `requirements.txt` | Lokalt og CI | Bestået. Fase 4-tests springes over uden psycopg |

De nye integrationstests dækker identifikatorformater i SQL og Python, ny sagsoprettelse, dubletter via flere identifikatorer og brugere, første historiske import uden mail, daglig mail med revision, tillæg og adgangsændring, genkørsel samme dag uden ny mail, uafklaret afsendelse og genforsøg med samme nøgle, ingen mail uden ændringer, mødeflytning og aflysning, filtrering på hændelsestyper, inaktive og genaktiverede overvågninger, global pause, fejlet og delvis indsamling, driftsadvarsel uden gentagelse, checkpoint-gendannelse, manipuleret checkpoint, fremmed og ældre historik, katastrofegendannelse, annullering og genforsøg, brugeradskillelse og mindst mulige rettigheder. Offline-tests dækker Resend-adapterens svar, mailrendering, tidszoner, signaturer og de nye SQLite-hændelser.

### Live-prøve lokalt

Den 30. november 2026 kl. 22.42–22.46 dansk tid kørte hele forløbet lokalt mod PostgreSQL 16.15 med auth-fixture, faktisk fase 1B-baseline og officielle kilder. To testbrugere brugte RPC’en med RLS. `COD/2023/0156` blev fulgt med det samme. `KOM(2020) 825 endelig` og et EUR-Lex-link med `CELEX%3A52020PC0825` fra hver sin bruger gav samme sag. `COM(2099) 1` blev ikke identificeret.

| Kørsel | Resultat |
|---|---|
| 1, manuel, PDF 1 + 2 | Gennemført på 33 s. 2020/0361(COD) identificeret, indsamlet og klar for begge brugere. 124 historiske ændringer for sagen, alle baseline. Ingen mail |
| Planlagt kørsel samme dag | Sprunget over: `already_completed` |
| 2, tvunget, PDF 2 | Gennemført, fire sager, fuld afstemning, ingen kildeproblemer. Ingen nye ændringer i de overvågede sager, ingen mail |
| 3, som `monitor_collector`-rolle | Gennemført, fire sager |

Checkpointene voksede fra 5.455.872 til 7.524.352 og 8.503.296 byte, komprimeret 0,76–1,33 MB. Den lokale database fyldte 45 MB.

### Live-generalprøve på midlertidig Supabase i CI

[Workflowen](../.github/workflows/phase-4.yml) startede Supabase CLI 2.75.0 med Auth og PostgREST, hentede det seneste fase 1B-checkpoint fra `main` og kørte [generalprøven](../tests/phase4/rehearsal.py) mod de officielle kilder den 30. november 2026 kl. 23.21–23.28 dansk tid ([kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46526159912)). Indsamlingen kørte som en loginrolle i `monitor_collector`, der hverken er superbruger eller har `BYPASSRLS`. Mail var dry-run.

| Trin | Resultat |
|---|---|
| Bootstrap | 168 versioner, 592 tekstsider, checkpoint 5.455.872 byte, komprimeret 761.206. De tre målesager konfigureret |
| Anmodninger via PostgREST med brugerens JWT | `COD/2023/0156` fulgt med det samme. `KOM(2020) 825 endelig` og `COM(2099) 1` afventede |
| Kørsel 1, PDF 2 + 2 | Gennemført, fire sager, fuld afstemning, ingen kildeproblemer. 2020/0361(COD) klar. `COM 1/2099 FINAL` kunne ikke identificeres. 124 historiske ændringer som baseline, ingen dagsmail |
| Kørsel 2, PDF 1 | Gennemført. Ingen dubletter i notifikationsposter |
| Planlagt start samme dag | Sprunget over: `already_completed` |
| Forhåndsvisning | Ingen mails at danne |
| Eksport | SHA-256 og SQLite-integritet stemte. Tre checkpoints på 5.455.872, 8.007.680 og 8.671.232 byte |

Browsertesten kørte bagefter mod produktionsbygget med `--phase4` og bestod: anmodning med fremdrift, annullering og afvist genforsøg inden for en time, personlige mail- og hændelsesindstillinger gemt i PostgreSQL, filtre for type, sprog og dato sammenlignet med SQL, emnebetegnelse ved generiske titler, PDF-link med `#page=N`, mødedubletter i de faktiske data for udbudssagen og indsamlingsstatus.

## Skærmbilleder

Billederne er taget af Chromium i CI med de faktiske data fra fase 1B-checkpointet og generalprøvens kørsler ([kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46527531355), 30. november 2026 kl. 23.32 dansk tid). I den kørsel gav Law Tracker svaret `partial` for toldreformen, fordi tidslinjen indeholdt hændelser med en anden sags anker. Første kørsel blev derfor korrekt registreret som delvist gennemført med ét kildeproblem. Den anden kørsel var gennemført. Testbrugernes adresser er midlertidige. Dagsmailen er syntetisk.

| Visning | Billede |
|---|---|
| Dashboard med indsamlingsstatus og anmodninger | [Overblik](screenshots/phase-4/overblik-status.png) |
| Sagsanmodninger med fremdrift | [Tilføj sag](screenshots/phase-4/anmodninger.png) |
| Notifikationsindstillinger | [Indstillinger](screenshots/phase-4/indstillinger.png) |
| Dokumentfiltre, PDF-sprog og emnebetegnelser | [Dokumenter](screenshots/phase-4/dokumentfiltre.png) |
| Mulige mødedubletter | [Møder](screenshots/phase-4/moededubletter.png) |
| Automatisk indsamling og strukturelle begrænsninger | [Datakilder](screenshots/phase-4/datakilder.png) |
| Dagsmail, syntetisk | [HTML-gengivelse](screenshots/phase-4/dagsmail-syntetisk.png) |
| Øvrige visninger efter fase 4 | [Overblik](screenshots/phase-4/overblik.png) · [Dokumentoversigt](screenshots/phase-4/dokumentoversigt.png) · [Revisioner](screenshots/phase-4/revisioner.png) · [Detaljer](screenshots/phase-4/dokumentdetaljer.png) · [Møde](screenshots/phase-4/moedeoversigt.png) · [Søgning](screenshots/phase-4/soegeresultater.png) · [Mobil](screenshots/phase-4/mobil.png) |

## Beslutninger og begrænsninger

- Nye sager behandles ved den daglige kørsel, ikke straks. Hyppigere kørsler ville øge forbruget af Actions-minutter. En manuel kørsel kan starte behandlingen.
- Delvis indsamling vurderes på Law Tracker og CELLAR for sagen. Tekstindeksering foregår over flere dage i begrænsede batches.
- Mødedubletter bygger på dato og forenelige organer på tværs af kildefamilier eller på en fælles dokumentversion. Organnavnene normaliseres med faste mønstre. Et uventet navn giver ingen markering.
- Generiske titler genkendes med et fast mønster. Emnebetegnelsen kommer kun fra kildens dokumentlink.
- Supabase CLI kunne ikke køre i udviklingsmiljøet uden Docker. TypeScript-typerne er udvidet manuelt, og CI sammenligner dem med `supabase gen types`.
- `actionlint` er ikke kørt lokalt i denne fase. Nedhentning af værktøjet fra et eksternt repository blev ikke tilladt i udviklingsmiljøet. Workflowerne er YAML-valideret, og GitHub validerer dem ved kørsel.
- Datofelterne i dokumentfilteret bruger browserens indbyggede datovælger. I CI viste Chromium amerikansk datoformat.
- Tidsplanen kan ikke garantere 06.00. GitHub har forsinket en planlagt kørsel med næsten 13 timer.
- Hosted Supabase, Resend-domæne og produktionsmails er ikke afprøvet, fordi ressourcerne ikke er oprettet.
