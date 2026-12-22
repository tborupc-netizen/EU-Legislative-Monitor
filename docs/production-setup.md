# Produktionsopsætning

Vejledningen beskriver, hvordan ejeren sætter den daglige indsamling og de daglige mails i drift. Intet i fase 4 har oprettet eksterne ressourcer. Supabase-projekt, Resend-konto, domæne og GitHub-miljø oprettes først, når ejeren har godkendt det. Produktionsmails er slået fra, indtil fase 1B-målingen er gennemgået og aktiveringen er godkendt. [Arkitektur og testresultater](phase-4-report.md) · [Lokal Supabase](supabase-setup.md) · [Webapplikationen](web-setup.md)

## Overblik

| Del | Hvor | Indhold |
|---|---|---|
| Permanent læsemål og kumulativ historik | Supabase PostgreSQL | Data, brugere, indstillinger, sagskø, notifikationer og de seneste syv komprimerede SQLite-checkpoints |
| Indsamler | GitHub Actions, workflow [production.yml](../.github/workflows/production.yml) | Python, kører dagligt og kan startes manuelt |
| Mail | Resend | Kun via indsamleren. Dry-run er standard |
| Webapplikation | Lokal eller senere Vercel | Bruger alene Supabase-sessionen og den offentlige nøgle |

Hemmeligheder findes kun i GitHub-miljøet `production` og i Supabase. Webprojektet får aldrig databaseforbindelse, service role eller Resend-nøgle.

| Navn | Type | Bruges af | Indhold |
|---|---|---|---|
| `MONITOR_DATABASE_URL` | Secret i miljøet `production` | Indsamleren | Forbindelse som den begrænsede indsamlerrolle med TLS |
| `RESEND_API_KEY` | Secret i miljøet `production` | Indsamleren | Resend-nøgle med kun afsendelsesret |
| `MAIL_FROM` | Variabel | Indsamleren | F.eks. `EU-monitor <monitor@ditdomaene.dk>` på et verificeret domæne |
| `APP_BASE_URL` | Variabel | Mails | HTTPS-adressen på webapplikationen, uden afsluttende skråstreg |
| `MONITOR_ALERT_EMAIL` | Variabel | Driftsadvarsler | Én adresse til driftsansvarlig |
| `MONITOR_MAIL_MODE` | Variabel | Indsamleren | `dry-run` (standard), `off` eller `send` |
| `MONITOR_PRODUCTION_EMAILS` | Variabel | Eksplicit aktivering | Skal være præcis `enabled`, før `send` virker. Lad den være tom indtil godkendelse |
| `MONITOR_PRODUCTION_ENABLED` | Repositoryvariabel | Workflowen | `true` aktiverer den planlagte indsamling |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Offentlig buildkonfiguration | Webapplikationen | Projektets URL og publishable key |

## 1. Opret og migrér Supabase-projektet

1. Opret et projekt i en EU-region efter ejerens godkendelse. Kontrollér den aktuelle plan, kvoter og backupvilkår. Den nuværende database med fire sager fylder under 100 MB. Daglige backups og point-in-time recovery afhænger af planen.
2. Installér migrationerne med den manuelle workflow **Fase 5A – installér migrationer i hosted Supabase**. Den kører dry-run som standard, kræver bekræftelse med projektreferencen og en midlertidig secret i miljøet `supabase-setup`, og den verificerer historik, objekter, rettigheder og RLS bagefter. Slet secret og skift databasens password efter installationen. [Trinvis vejledning](supabase-hosted-install.md)
3. Under **Authentication → Sign In / Providers** slås **Allow new users to sign up** fra. E-mail/adgangskode forbliver slået til. Opret de tilladte brugere under **Authentication → Users**.
4. Under **Data API** eksponeres kun skemaet `public`.

## 2. Opret indsamlerens databaserolle

Migrationen opretter rollen `monitor_collector` uden login. Den kan læse og skrive skemaet `monitor`, sagskøen, overvågninger og notifikationsindstillinger. Den er ikke superbruger og har ikke `BYPASSRLS`. Opret en loginrolle, der arver rettighederne. Kør SQL’en i SQL Editor, og generér adgangskoden lokalt, f.eks. med `openssl rand -base64 32`. Adgangskoden må ikke gemmes i repoet eller i en terminalhistorik, der deles.

```sql
create role eulm_collector login password '<genereret adgangskode>' in role monitor_collector;
```

GitHub-runnere bruger IPv4. Brug derfor projektets **Session pooler** fra **Connect**-dialogen, medmindre projektet har en IPv4-adresse til direkte forbindelse. Poolerens brugernavn har formen `eulm_collector.<project-ref>`. Tilføj `sslmode=require`. Kontrollér forbindelsen lokalt i en privat shell uden tracing:

```sh
set +x
read -rs MONITOR_DATABASE_URL && export MONITOR_DATABASE_URL
python -m scripts.backend checkpoint status
```

Svaret `"lineage": null` betyder, at databasen er klar til baseline.

## 3. Etablér produktionsbaseline fra fase 1B

Produktionen fortsætter fra den seneste pålidelige måling, men som en **ny, særskilt historik**. Fase 1B-workflowen fortsætter uændret med sine egne artifacts. Bootstrap kopierer checkpointet, stempler kopien med et nyt lineage-id og registrerer artifactets SHA-256 som oprindelse. Derefter afviser databasen alle fase 1B-checkpoints, også senere, så to divergerende SQLite-historikker ikke kan blandes.

**For det permanente projekt bruges den manuelle workflow _Fase 5C – etablér produktionsbaseline_.** Den henter checkpointet, registrerer proveniensen, kører dry-run som standard og importerer kun ved eksplicit apply med projektreferencen. Den bruger kun indsamlerens `MONITOR_DATABASE_URL` og verificerer resultatet. [Trinvis vejledning](production-baseline.md). Kommandoerne nedenfor beskriver det samme forløb for en lokal eller manuel opsætning.

1. Hent det seneste betroede checkpoint. Kommandoen kræver læseadgang til repoets Actions-artifacts.

```sh
state_dir="$(mktemp -d)"
GITHUB_REPOSITORY=tborupc-netizen/EU-Legislative-Monitor DEFAULT_BRANCH=main \
  python scripts/checkpoint.py "$state_dir"
sha256sum "$state_dir/monitor.sqlite"
```

2. Notér artifactets navn, workflow-run og SHA-256. Kør bootstrap én gang med en databaseforbindelse, der må oprette lineage. Indsamlerrollen kan godt.

```sh
python -m scripts.backend checkpoint bootstrap "$state_dir/monitor.sqlite" \
  --label "phase-1b-state-<run>-<attempt>, SHA-256 <digest>, hentet <dato>"
python -m scripts.backend checkpoint status
```

Bootstrap importerer data og tekstsider, gemmer det komprimerede checkpoint og konfigurerer indsamling af de sager, baseline faktisk har observeret. De tre målesager beholder deres søgeord og organer fra fase 1B. Hændelserne i baseline er historik og udløser ingen mail. Kommandoen afvises, hvis databasen allerede har en lineage.

3. Kør eventuelt den uafhængige kontrol på den stemplede kopi i databasen:

```sh
python -m scripts.backend checkpoint export "$state_dir/production-baseline.sqlite"
python -m scripts.backend verify-sqlite "$state_dir/production-baseline.sqlite"
```

Slet de lokale filer, når kontrollen er gennemført. De indeholder offentlig sidetekst, men ingen PDF’er.

## 4. Konfigurér GitHub

1. **Settings → Environments → New environment** `production`. Under **Deployment branches and tags** vælges **Selected branches** med `main`. Eventuelt kræves godkendelse før kørsel.
2. Tilføj secrets `MONITOR_DATABASE_URL` og, når Resend er klar, `RESEND_API_KEY` i miljøet.
3. Tilføj variablerne `MAIL_FROM`, `APP_BASE_URL`, `MONITOR_ALERT_EMAIL` og `MONITOR_MAIL_MODE=dry-run` i miljøet. Lad `MONITOR_PRODUCTION_EMAILS` være udefineret.
4. Kør workflowen manuelt første gang: **Actions → Fase 4 – daglig produktionsindsamling → Run workflow**. Vælg `dry-run`. Workflowen kører kun, når repositoryvariablen `MONITOR_PRODUCTION_ENABLED` er `true`. Sæt den under **Settings → Secrets and variables → Actions → Variables** før første kørsel.
5. Læs jobbets resumé. `succeeded` eller `partial` betyder, at data, checkpoint og kørselsrecord er publiceret i samme transaktion. `failed` betyder, at intet blev publiceret, og at næste kørsel fortsætter fra det forrige checkpoint.

### Tidspunkt, sommertid og forsinkelser

GitHub planlægger i UTC. Workflowen har to morgentriggere, kl. 04.23 og 05.23 UTC, og fra fase 6E to reservetriggere kl. 09.47 og 14.47 UTC. Om vinteren svarer de til 05.23 og 06.23 dansk tid, om sommeren til 06.23 og 07.23. Indsamleren springer en planlagt start over før kl. 06.00 dansk tid og efter en gennemført kørsel samme danske dato. Den ene trigger indsamler derfor, og den anden fungerer som genforsøg efter en fejl. Ved skift mellem sommer- og vintertid gælder samme regel. Minuttet er valgt uden for hele og halve timer, hvor GitHub har størst belastning.

GitHub garanterer ikke starttidspunktet og kan droppe planlagte kørsler ved høj belastning. Den 30. november 2026 startede fase 1B-workflowens planlagte kørsel til 06.17 UTC først 19.06 UTC. En forsinket kørsel indsamler stadig, så længe der ikke er en gennemført kørsel samme danske dato. Mails dateres efter den danske indsamlingsdato. Workflow-concurrency og en PostgreSQL-lås sikrer, at kun én kørsel skriver ad gangen.

### Begrænsninger pr. kørsel

| Område | Grænse |
|---|---|
| Nye sagsanmodninger | Højst 5 identifikationer pr. kørsel, 20 åbne pr. bruger, 3 automatiske tekniske forsøg med 6 timers interval |
| Kildeopslag | Serielle HTTPS-kald til godkendte EU-værter, mindst 0,75 sekund mellem kald, ét retry ved 502/503/504 |
| Rådets HTML | Ingen. Rådets robots.txt spærrer generel automatisk hentning, og den regel respekteres |
| PDF | 8 filer i den fælles batch, 8 ekstra til nye sager, 16 MiB pr. fil, 25 sekunders Poppler-frist, ingen lagring af PDF |
| Checkpoint | Komprimerede kopier af de 7 nyeste publiceringer i PostgreSQL. Metadata om ældre bevares |
| Østrigs EU-database (fase 6E, når aktiveret) | Standard 120 forespørgsler og 100 sagssider pr. kørsel, mindst 3 (standard 4) sekunder mellem kald; højst halvdelen til den løbende overvågning. Efter 3 forespørgsler i træk uden HTTP-svar (netværksfejl) kontaktes databasen ikke igen i kørslen; resten af køen venter til næste kørsel |
| WK-lister (fase 6E) | Én CELLAR-forespørgsel og højst 4 offentlige lister pr. kørsel, læst i hukommelsen |
| Jobbet | 60 minutters timeout. Internt tidsbudget på 40 minutter (`--time-budget 40`): derefter starter Østrigs EU-database, WK-lister og PDF-batchen ingen nye forespørgsler, så publicering, rapport og sekundær checkpointkopi altid når at blive færdige. Udskudt arbejde bliver i de permanente køer, og rapporten viser `time_budget` |

## 5. Resend

1. Opret en Resend-konto efter godkendelse, og tilføj et domæne, som ejeren kontrollerer. Indsæt de DNS-poster, Resend angiver, og vent på verifikation. Kontrollér den aktuelle kvote og pris.
2. Opret en API-nøgle med **Sending access**, begrænset til domænet. Gem den kun som secret `RESEND_API_KEY` i miljøet `production`.
3. Sæt `MAIL_FROM` til en adresse på domænet.

Indsamleren sender `POST https://api.resend.com/emails` med header `Idempotency-Key`. Resend gemmer nøglen i 24 timer. Samme nøgle og samme indhold giver samme svar uden ny afsendelse. Hver mail gemmes færdigrenderet i `monitor.notification`, før første forsøg. Et genforsøg sender derfor nøjagtigt samme indhold. Timeouts, netværksfejl, 5xx og 409 `concurrent_idempotent_requests` giver status `ambiguous` og prøves igen med samme nøgle inden for 23 timer. Derefter forbliver status `ambiguous`, og driftsansvarlig får én advarsel. Kontrollér da afsendelsen i Resends dashboard, før en mail eventuelt sendes manuelt. 422 og andre valideringsfejl giver `failed`. 429 `rate_limit_exceeded` prøves igen ved næste kørsel. [Resend: idempotens](https://resend.com/docs/dashboard/emails/idempotency-keys) · [Resend: fejlkoder](https://resend.com/docs/api-reference/errors)

### Dry-run og forhåndsvisning

`dry-run` danner den daglige mail, gemmer HTML og tekst i `monitor.notification` med status `dry_run` og markerer ændringerne som behandlet. Når mails aktiveres senere, sendes derfor kun nye ændringer, ikke alt siden baseline. Forhåndsvisningen nedenfor skriver de mails, der ville blive dannet nu, til filer uden at skrive i databasen. Filerne indeholder ikke modtageradresser.

```sh
python -m scripts.backend notify preview --output "$(mktemp -d)"
```

## 6. Aktivér produktionsmails

Forudsætninger: fase 1B’s måleperiode er gennemgået, ejeren har godkendt aktiveringen, Resend-domænet er verificeret, og mindst én dry-run-kørsel er kontrolleret.

1. Sæt `MONITOR_MAIL_MODE=send` og `MONITOR_PRODUCTION_EMAILS=enabled` i miljøet `production`.
2. Næste kørsel sender én samlet mail pr. bruger med ændringer. Dage uden relevante ændringer giver ingen mail. En brugers første import af en ny sag giver ingen mail.
3. Slå udsendelse fra igen ved at slette `MONITOR_PRODUCTION_EMAILS` eller sætte `MONITOR_MAIL_MODE=dry-run`.

## 7. Drift

- **Pause:** sæt `MONITOR_PRODUCTION_ENABLED=false`. Brugerne kan fortsat bruge webapplikationen. En pause i mere end én dag kan give et hul i RSS-vinduet, som næste kørsel markerer.
- **Manuel kørsel:** Run workflow. En manuel kørsel ignorerer reglen om én kørsel pr. dag.
- **Status:** dashboard og sagens datakilder viser seneste produktionskørsel. `monitor.production_run` har detaljer og fejl. `monitor.operational_alert` viser aktive driftsproblemer. Samme problem rapporteres kun igen, efter det har været løst.
- **Sagsanmodninger:** `python -m scripts.backend requests list` viser køen. Brugerne kan annullere og genforsøge i webapplikationen.
- **Fejlet jobstart:** GitHub sender som standard en mail til den, der ejer workflowen, når jobbet fejler.

## 8. Backup og gendannelse

| Lag | Formål | Levetid |
|---|---|---|
| Checkpoints i `monitor.collector_checkpoint` | Fortsættelse af indsamlingen. Hver publicering gemmer den præcise SQLite-fil, der blev importeret | De 7 nyeste komprimerede kopier |
| Supabase-backup eller `pg_dump` | Hele databasen inkl. brugere, overvågninger og notifikationshistorik | Efter plan eller egen opbevaring |
| `checkpoint export` til privat lager | Uafhængig kopi af indsamlingshistorikken | Ejerens valg, f.eks. månedligt |
| Actions-artifact `production-checkpoint-*` | Ekstra kopi efter hver kørsel | 30 dage. Aldrig eneste backup |

Eksportér mindst månedligt og før migrationer:

```sh
python -m scripts.backend checkpoint export "eulm-checkpoint-$(date +%F).sqlite"
```

Eksporten kontrolleres som en gendannelse: SHA-256, SQLite-integritet, lineage og at den indeholder databasens nyeste publicerede kørsel. Opbevar filen privat. Den indeholder metadata og dokumenthoveder (første side af offentlige PDF'er). En eksport fra før december 2026 indeholder fuld offentlig sidetekst.

**Gendannelse af indsamlingen:** sker automatisk ved hver kørsel fra det nyeste gemte checkpoint. Fejler kontrollen, stopper kørslen uden at skrive. Databasen kan ikke nulstilles ved et uheld: en tom database kræver `bootstrap` eller den eksplicitte `--initialize`, og en database med publicerede kørsler uden lineage afvises.

**Katastrofegendannelse:** hvis databasen er tabt, gendannes en Supabase-backup. Er kun en eksporteret checkpointfil tilbage, kan korpusset genskabes i en ny database med samme lineage. Brugere, overvågninger og notifikationshistorik skal da genoprettes separat.

```sh
supabase db push
python -m scripts.backend checkpoint recover eulm-checkpoint-2026-12-31.sqlite
```

**Afbrudt publicering.** Data, importkvittering, checkpoint og kørselsrækkens henvisning til checkpointet skrives i én transaktion. Ved rollback kan kørselsrækken stadig registrere fejlen. Den næste kørsel gendanner det forrige checkpoint og indsamler igen. Observationer fra det fejlede forsøg skal genfindes og kan mangle, hvis kilden har ændret sig i mellemtiden. Notifikationer dannes efter publiceringen og genoptages ved næste kørsel. Allerede dannede mails sendes ikke igen.

**Ældre data:** et ældre checkpoint eller et checkpoint fra en anden historik afvises ved import. Adgangsstatus, som er trukket tilbage direkte i PostgreSQL, kan kun ophæves af nyere autoritativt belæg.

## 9. Fase 6E – idriftsættelse af kø, WK-lister og mødeblokke

Rækkefølgen er vigtig: databasen først, derefter indsamling og web. [Fase 6E-rapport](phase-6e-report.md)

1. **Migrationer.** Kør **Fase 5A – installér migrationer i hosted Supabase** fra `main` som dry-run. Den skal vise præcis tre ventende migrationer: `20261202000400_meeting_blocks.sql` (mødeblokke, hurtigere mødedokument-views, sagsfiltrerede sprogudgaver og publiceret historikkø), `20261202000500_rss_document_index.sql` (kompakt RSS-indeks, som fyldes én gang fra arkivet) og `20261202000600_source_observation_relation.sql` (ét indeks; uden det tog oversigten »Mine sager« 18 s med accepttestens datamængde og overskred grænsen på 8 s). Alle tre er additive: nye views, funktioner, ét indeks og to nye tabeller; `monitor.body_family`, `public.monitor_search` og `public.monitor_meeting_documents` erstattes med samme signatur og kolonner. Kør derefter apply med projektbekræftelse og læs verifikationen (forventet skema i `supabase/expected-schema.json`). Webappen fra denne PR kræver migrationerne; deploy den først bagefter.
2. **Indsamleren uden ændrede variabler.** Næste daglige kørsel publicerer mødeblokkene for de eksisterende data straks (de er views). WK-listerne er slået til som standard (`MONITOR_WK_LISTS` tom eller `on`, højst 4 lister pr. kørsel via `MONITOR_WK_MAX_LISTS`). De læser CELLAR og offentlige PDF'er fra `data.consilium.europa.eu` i hukommelsen. Slå dem fra med `MONITOR_WK_LISTS=off`.
3. **Østrigs EU-database** (kun efter ejerens bekræftelse af privat, ikke-kommerciel brug): sæt `MONITOR_AT_MODE=live`. Første gang planlægges alle år for alle aktive sager; eksisterende sager skal ikke slettes eller oprettes igen. Køen fortsætter selv over flere kørsler. Anbefalet til indhentningen: `MONITOR_AT_MAX_REQUESTS=300` og `MONITOR_AT_MAX_ITEMS=250` (ca. 20 minutter med 4 sekunders interval inden for kørslens tidsbudget på 40 minutter). Når **Kildestatus → Historisk indsamling** viser »Afsluttet inden for søgegrundlaget« for alle sager, sættes budgettet tilbage til standarden (120/100). Valgfrit: `MONITOR_AT_REVISIT_DAYS` (30), `MONITOR_AT_ITEM_REVISIT_DAYS` (90), `MONITOR_AT_MAX_DEPTH` (2).
4. **RSS** (fase 6C) aktiveres uændret med `MONITOR_RSS_ENABLED=true` og en første manuel kørsel af **Fase 6C – dokumentfeeds hver fjerde time**. Den første planlagte kørsel (2. december kl. 14.10 UTC) blev sprunget over, fordi variablen ikke er sat; se rapporten.
5. **Kontrol.** Kørselsresumeet (`production.json`) har `parliament_at.history` pr. sag (søgninger pr. tilstand, åbne og fejlede dokumentsider, `historical_complete`) og `wk_lists` (læste lister, kandidater pr. sikkerhedsgrad og `backlog`: ulæste lister, der nævner en af sagernes arbejdsgrupper). Søgningen efter lister i Østrigs EU-database kører kun, når `MONITOR_AT_MODE=live`, med sit eget budget på 3 forespørgsler pr. kørsel, og fortsætter på næste side i næste kørsel. I databasen: `SELECT * FROM public.monitor_history_status;`.
6. **Stop og genoptagelse.** `MONITOR_AT_MODE=off` standser kaldene; køen ligger i checkpointet og fortsætter, når tilstanden sættes til `live` igen. En afbrudt kørsel publicerer intet, og næste kørsel genoptager fra det seneste publicerede checkpoint. Søgninger og dokumentsider, der fejler tre gange, prøves igen efter genbesøgsintervallet og vises imens som åbne.
7. **Mail** forbliver i dry-run; intet i fase 6E sender mail.

### Statusblad på eu.dk (3. december 2026)

COM-nummeret i sagshovedet linker til forslagets statusblad på eu.dk. Indsamleren slår forslagets folketingssamling op i Folketingets åbne data (`oda.ft.dk`). Det er én forespørgsel pr. sag pr. kørsel. Opslaget er slået til som standard og kræver ingen migration. Det kan slås fra med variablen `MONITOR_FT_MODE=off`. Linket vises efter den første kørsel med opslaget. Indtil da vises COM-nummeret uden link.

### Populærtitel og statusbladets titel (4. december 2026)

**Rækkefølge.** Fase 5A kan kun køre fra `main`, så PR'en merges først. Kør straks derefter **Fase 5A – installér migrationer i hosted Supabase** som dry-run. Den skal vise én ventende migration: `20261204000200_case_label.sql`. Kør apply og læs verifikationen. Det skal ske før næste daglige kørsel og før webappen deployes. Indsamleren skriver kolonnen `label`, når en anmodning bliver til en overvågning, og den nye webapp sender `p_label` til `monitor_follow_or_request`. Ingen af delene findes før migrationen. Indtil migrationen er installeret, fejler »Tilføj sag« og »Gem« under Indstillinger. Sagssiderne og menuen virker. Den gamle webapp virker også efter migrationen, fordi `p_label` har standardværdien `null`.

**Migrationen** tilføjer kolonnen `label` (højst 22 tegn) til `public.monitor_watches` og `public.monitor_case_requests` og tilføjer `label` sidst i viewene `public.monitor_my_cases` og `public.monitor_my_requests`. Den erstatter `public.monitor_follow_or_request(text)` med `public.monitor_follow_or_request(text, text default null)` og opdaterer `monitor.complete_case_requests`, så navnet følger med, når en anmodning bliver til en overvågning. Den sætter populærtitlerne BusinessWallet (2025/0358(COD)), CSA-forordningen (2022/0155(COD)), Digital Networks Act (2026/0013(COD)) og Kids-act (2026/0286(COD)) på alle eksisterende overvågninger af de sager, som endnu ikke har en populærtitel. Hvis andre brugere følger de sager, får de samme navn og kan ændre det under Indstillinger.

**Statusbladets titel** kræver ingen migration. Den hentes i ODA-opslaget, som allerede kører, og vises efter den første daglige kørsel med den nye kode.

### Luk sag, når andre følger sagen, og påmindelse ved vedtagne sager (4. december 2026)

**Rækkefølge.** Fase 5A kan kun køre fra `main`. Merge først, og kør straks derefter **Fase 5A** som dry-run. Den skal vise én ventende migration: `20261204000300_case_followed_by_others.sql`. Kør derefter apply og læs verifikationen. Migrationen er additiv og tilføjer kun funktionen `public.monitor_case_followed_by_others(p_case)`. Indsamleren bruger den ikke. Indtil migrationen er installeret, viser dialogen den hidtidige tekst, fordi webappen behandler et fejlet opslag som »ukendt«. Sagssiden fejler ikke.

**Luk sag.** Sagssiden spørger databasen, om andre følger sagen eller har en åben anmodning på den. Det er samme test, som `monitor_close_case` laver. Svaret er kun ja eller nej og gives kun for sager, brugeren selv følger. Er svaret ja, hedder dialogen »Fjern … fra dit overblik?«, og knappen hedder »Fjern fra mit overblik«. Teksten siger, at sagen alene fjernes fra brugerens eget overblik, og at intet slettes. Er svaret nej, siger dialogen, at indsamlingen stopper, og at sagens data slettes. Når brugeren bekræfter, afgør `monitor_close_case` igen, hvad der sker. Beskeden bagefter viser det faktiske udfald, også hvis andre er begyndt eller holdt op med at følge sagen imens.

**Påmindelse.** På en vedtaget sag ser en bruger, der følger den, en påmindelse om, at sagen med fordel kan lukkes. Sagen regnes for vedtaget, når CELLAR-status er »Vedtaget«, eller fasen er nået til »Vedtaget«. Linket »Luk sagen« åbner den samme dialog.

### Luk sag og lagerplads (4. december 2026)

**Rækkefølge.** Kør **Fase 5A – installér migrationer i hosted Supabase** som dry-run. Den skal vise én ventende migration: `20261204000100_close_case.sql`. Den er additiv: tabellen `monitor.case_closure`, viewet `public.monitor_case_closures`, funktionerne `public.monitor_close_case` og `public.monitor_storage_usage` samt `DELETE`-rettighed for indsamlerrollen på `public.monitor_case_requests` og `public.monitor_watches`. Kør apply og læs verifikationen. Migrationen skal være installeret, før denne kode kører: indsamleren læser `monitor.case_closure` i starten af hver produktionskørsel og fejler uden tabellen, og webappen kalder de nye funktioner.

**Luk sag.** Knappen **Luk sag** i sagshovedet vises kun for brugere, der følger sagen. Brugeren skal skrive sagsnummeret for at bekræfte, og databasen kontrollerer det igen. Lukningen fjerner brugerens egen overvågning og egne anmodninger. Følger andre stadig sagen, sker der ikke mere. Ellers stopper indsamlingen straks (`collection_config.active=false`), og sagen markeres som `pending` i `monitor.case_closure`.

**Sletning.** Den næste produktionskørsel sletter sagens egne data i SQLite-checkpointet før indsamlingen og i PostgreSQL i samme transaktion som publiceringen. Det gælder dokumenter, versioner, sprogudgaver, tekst, møder, milepæle, relationer og kildebelæg. Dokumenter og møder, som en anden sag også bruger, bevares. Følges sagen igen inden eller under kørslen, annulleres sletningen (`cancelled`, »Sagen følges igen«), og indsamlingen genoptages. En fejlet kørsel sletter intet. Kørselshistorik, ændringsloggen og det fælles RSS-arkiv bevares. Kørselsresumeet har `closed_cases.planned` og `closed_cases.purged`.

**Begrænsning.** De op til 7 ældre checkpoints (`KEEP`) indeholder stadig sagens data, indtil de er roteret ud efter 7 vellykkede kørsler. Pladsen i databasen frigives først helt, når PostgreSQL har genbrugt den (autovacuum). Den samlede databasestørrelse falder derfor ikke nødvendigvis med det samme.

**Lagerplads.** **Indstillinger → Lagerplads** viser databasens størrelse mod grænsen, det nyeste checkpoint mod indsamlerens grænse på 512 MiB, fordelingen på områder og et groft skøn for 10 og 20 sager. Grænsen er 500 MB (Supabases gratisplan, ikke kontrolleret mod projektets faktiske plan). Sæt `MONITOR_STORAGE_LIMIT_MB` i webappens miljø ved en anden plan.

### Lagerforbrug og dataindsamling (4. december 2026)

Webappen har ikke længere fuldtekstsøgning. Indsamleren gemmer kun dokumenthovedet fra hver offentlig PDF (første side, højst 4.000 tegn). Den eksisterende tekst ud over hovedet ryddes op. Den daglige kørsel læser kun de ændrede rækker i RSS-arkivet, og publiceringen sender kun det, databasen mangler. Målinger, valg og begrænsninger: [Lagerforbrug og dataindsamling](storage-optimization.md).

**Rækkefølge.**

1. **Merge først.** Den nye indsamler virker på det nuværende skema. Uden `20261204000700` læser den hele RSS-arkivet som hidtil (`reason: "not_installed"`). Indtil `20261204000500` er installeret, publiceres en dansk udgave, der ikke er hentet, som `pending`. Den hidtidige indsamler virker derimod ikke efter `20261204000400`, fordi den skriver `monitor.search_metadata`. Den hidtidige webapps søgeside kalder `public.monitor_search`. Installér derfor ikke migrationerne, før `main` har den nye kode.
2. **Migrationer.** Kør straks **Fase 5A – installér migrationer i hosted Supabase** som dry-run. Den skal vise præcis fire ventende migrationer:
   - `20261204000400_remove_search.sql` fjerner søgefunktionen, `monitor.search_metadata`, tsvector-kolonnen med de to GIN-indekser og `monitor.version.metadata`.
   - `20261204000500_header_text.sql` sletter tekst ud over dokumenthovedet i `monitor.text_page` og tillader status `not_needed`.
   - `20261204000600_header_text_compact.sql` omskriver `monitor.text_page` og `monitor.version` med `CLUSTER`, så pladsen frigives straks.
   - `20261204000700_rss_change_marker.sql` tilføjer ændringsmarkøren `change_xid`, tre indekser og tre triggere på RSS-tabellerne.

   Vælg et tidspunkt uden RSS-kørsel (Fase 6C kører hver fjerde time) og uden daglig kørsel. `CLUSTER` tager en kort eksklusiv lås på de to tabeller. `20261204000700` blokerer skrivning til RSS-tabellerne, mens kolonner og indekser oprettes. Lokalt tog hver migration 0,02–0,21 s på et syntetisk RSS-arkiv for 2 år. Kør apply med projektbekræftelse, og læs verifikationen (`supabase/expected-schema.json`).
3. **Variabler.** Ingen nye variabler er nødvendige. `MONITOR_RSS_SWEEP_ROWS` er valgfri. Den bestemmer, hvor mange rækker af arkivet en ny, genåbnet eller ændret sag gennemgås med pr. kørsel (standard 250.000, mindst 1.000).

**Første kørsel efter migrationerne** er den planlagte eller en manuel kørsel af **Fase 4**. Kontrollér:

- `production.json` → `text_cleanup`: Første gang er `pages_removed` og `text_bytes_removed` over 0 og `compaction` er `"compacted"`. På kopien af produktionscheckpointet fra 4. december blev 3.085 sider og 9.525.986 byte tekst fjernet, og filen faldt fra 29.569.024 til 16.736.256 byte. Fra næste kørsel er alle tre tal 0, og `compaction` mangler.
- RSS-kontrollen `retained_document_history` (kilde `rss` i kørselsrapportens `measurement.json`): Første gang er `mode` `"full"` og `reason` `"no_snapshot"`. Hele arkivet læses én gang som hidtil. Fra næste kørsel er `mode` `"incremental"`, `reason` er `null`, og `rows_read` viser `delta`, `targeted` og `tracked`.
- **Kildestatus → Historisk indsamling** viser »Rådets RSS-arkiv« for hver sag. En ny eller genåbnet sag gennemgås mod hele arkivet over en eller flere kørsler og viser imens, hvor mange poster der er gennemgået.
- Dokumentversionerne viser dokumenthovedet som før. Menuen har ikke længere »Søg«. **Indstillinger → Lagerplads** viser »Dokumenthoveder« i stedet for tekst og søgeindeks.

**Hvornår pladsen frigives.**

- **PostgreSQL:** Teksten og søgeindekserne fjernes ved migrationerne. `CLUSTER` giver pladsen tilbage med det samme.
- **Checkpoints:** Hver vellykket kørsel gemmer et checkpoint uden fuld tekst, og den ældste af de 7 komprimerede kopier fjernes (`compressed=NULL`). Efter 7 vellykkede kørsler indeholder ingen gemt kopi fuld tekst. Ældre kopier omskrives ikke. PostgreSQL genbruger den frigjorte plads (autovacuum). Den samlede databasestørrelse falder ikke af det uden `VACUUM FULL`.
- **Actions-artefakter:** Artefakterne `production-checkpoint-*` og `production-report-*` fra før omlægningen indeholder fuld tekst. GitHub sletter dem efter 30 dage. De omskrives eller slettes ikke af oprydningen.
- **Eksporterede checkpointfiler** (`checkpoint export`) ændres ikke. Filer fra før omlægningen indeholder fuld offentlig sidetekst.

**Fuld genmatchning.** Kør **Fase 4** manuelt med **rss_rematch** markeret, hvis matchningen ændres uden ny version af `MATCHER_VERSION`, eller hvis der er tvivl om RSS-projektionen. Gør det også ved den første kørsel efter en gendannelse af databasen. Kørslen læser hele arkivet én gang (`reason: "rematch"`). Hvis transaktionstælleren står bag det gemte snapshot, sker det også automatisk (`reason: "snapshot_regression"`).

**Tilbagerulning.**

- **Koden** kan rulles tilbage med en revert på `main`, så længe migrationerne ikke er installeret og den nye kode ikke har kørt.
- **Efter den første kørsel med den nye kode** kan checkpointet indeholde status `not_needed` (en dansk udgave, der ikke er hentet). Den hidtidige indsamler kan kun publicere den status, når `20261204000500` er installeret.
- **Efter `20261204000400`** kræver den hidtidige kode en ny, kompenserende migration. Den skal genskabe `monitor.search_metadata`, `monitor.text_page.search_vector` med GIN-indekserne, `monitor.version.metadata` og `public.monitor_search` som i `20261129000100_monitor.sql`, `20261129000200_read_api.sql` og `20261202000400_meeting_blocks.sql`. De installerede migrationer ændres aldrig.
- **`20261204000700`** kræver ingen tilbagerulning. Den hidtidige kode ignorerer kolonnerne, triggerne og indekserne.
- **Den slettede tekst** kan ikke genskabes fra databasen. Den findes i de ældre checkpoints, indtil de er roteret ud, i Actions-artefakter i 30 dage og i eksporterede checkpointfiler. Den sikre vej tilbage er en Supabase-backup fra før migrationerne (hele databasen) eller `checkpoint recover` af en eksporteret fil (kun korpusset; se afsnit 8). **Eksportér derfor et checkpoint før migrationerne** (afsnit 8).

### Genoptagelse efter RLS-fejlen den 2. december 2026

Den manuelle kørsel på `3489371` brugte Østrig i live-tilstand, RSS-arkivet, WK-lister og mail i dry-run. Efter 29 min. 25 sek. fejlede publiceringstrinnet ved `COPY FROM` til `monitor.collection_queue`. Loggen viser nul behandlede sagsanmodninger, en gemt fejlrapport og en oversprunget sekundær checkpointkopi. Den separate RSS-kørsel var lykkedes tidligere samme aften. [Produktionslog](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46967372566/job/143772042606) · [RSS-kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46966884560)

Fejlen indtraf før importkvitteringen og lagringen af det nye checkpoint. Transaktionen rullede også køsletningen og de allerede udførte dataændringer tilbage. Det hidtil publicerede korpus, brugerdata og checkpointhistorikken bevares. Kørselsstatus, eventuelle driftsalarmer og det særskilt indsamlede RSS-arkiv har egne transaktioner. Arbejdet i runnerens midlertidige SQLite-fil skal gentages. Konklusionen bygger på jobloggen, koden og regressionstesten på en disponibel database.

1. Efter review og merge kontrolleres, at `main` indeholder 6E.1. Start en **ny** kørsel af **Fase 4 – daglig produktionsindsamling** med **Run workflow** på `main`. GitHubs **Re-run jobs** på det fejlede job bruger den gamle commit.
2. Vælg `mail_mode=off`, behold det sædvanlige PDF-budget, og lad **initialize** stå umarkeret. Brug det eksisterende `MONITOR_DATABASE_URL` til indsamlerloginnet. Kørslens restore verificerer checkpointets kontrolsummer, SQLite-integritet, lineage og seneste publicerede indsamlingskørsel.
3. Åbn `production.json` i kørselsrapporten. Kontrollér `restored.initialized=false`, at `restored.last_run` svarer til seneste vellykkede checkpoint, og at `publication.digest` og `publication.checkpoint` er ens og udfyldt. `succeeded` eller `partial` kan begge have publiceret data. Ved `partial` gennemgås kildeproblemerne. Se køstatus pr. sag under **Kildestatus → Historisk indsamling**.
4. Ved behov viser den læsende kommando `python -m scripts.backend checkpoint status` med indsamlerforbindelsen checkpointets digest, lineage og kørselsnummer. Kontrollér, at den nyeste post er `restorable`, og at dens `last_run` svarer til `published_last_run`. Hvis restore fejler, bevar historikken og undersøg fejlrapporten før et nyt forsøg.

I den gennemgåede 6E-kode anvender de øvrige bulkimporter `COPY` til midlertidige tabeller og `INSERT … SELECT` til måltabellerne, også for dokumenternes mærkninger. RSS-indekset bruger parameteriseret `INSERT … ON CONFLICT DO UPDATE` med indsamlerrollens eksisterende politik. Østrigs opgavekø og WK-listernes læsestatus gemmes først i det lokale SQLite-checkpoint. Mødeblokkene læses via views.

Fejlrapporten bevarer PostgreSQLs fejltype og tekst. Ved denne fejl nævnte PostgreSQL hverken tabel eller importtrin. En fremtidig forbedring er at medtage et fast trinnavn som `import_queue` sammen med fejltypen, uden at logge SQL-parametre eller kildedata.

## 10. Senere Vercel-deploy

Følg [web-setup.md](web-setup.md). Sæt `APP_BASE_URL` til det endelige domæne, så links i mails peger rigtigt. Webapplikationen bruger stadig kun den offentlige nøgle og brugerens session.

## Opfølgning på produktionsydelse

Den næste målerunde følger ti ordinære indsamlinger efter godkendt release. Rapporten beskriver historisk jobtid, kilde- og fasemålinger, de isolerede forsøg og rollback. [Ydelse i den daglige produktionskørsel](production-performance.md)
