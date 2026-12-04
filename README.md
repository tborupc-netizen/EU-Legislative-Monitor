# EU Legislative Monitor

Dansk arbejdsredskab til at følge EU-lovgivning gennem Rådet. Python-indsamleren samler dokumentversioner, sprogudgaver, møder og kildebelæg, publicerer dem til PostgreSQL og danner daglige notifikationer. Fase 1B måler fortsat tre sager dagligt i sin egen SQLite-historik. [Fase 1B-rapport](docs/phase-1b-report.md) · [Fase 1-rapport](docs/phase-1-report.md) · [Datakilder](docs/data-sources.md)

## Automatisk drift (fase 4)

Den daglige produktionskørsel behandler nye sagsanmodninger, indsamler alle aktive sager, publicerer data og et komprimeret SQLite-checkpoint til PostgreSQL i samme transaktion og danner én dansk dagsmail pr. bruger med ændringer. Kørslen starter omkring kl. 06 dansk tid via GitHub Actions og kan startes manuelt. Mails dannes som dry-run, indtil ejeren eksplicit aktiverer udsendelse. [Produktionsopsætning](docs/production-setup.md) · [Fase 4-rapport](docs/phase-4-report.md) · [Workflow](.github/workflows/production.yml)

Brugere tilføjer sager i webapplikationen med sagsnummer (`2023/0156(COD)` eller `COD/2023/0156`), COM- eller KOM-nummer, CELEX eller et link fra EUR-Lex eller EU Law Tracker. Identiteten verificeres i Law Tracker og CELLAR. Samme sag tilføjet med forskellige identifikatorer eller af flere brugere indsamles én gang. Den første historiske import danner baseline og udløser ingen mail.

```sh
python -m scripts.backend identify 'KOM(2023) 258 endelig'
python -m scripts.backend checkpoint status
python -m scripts.backend production-run --output resultat --trigger manual --mail-mode dry-run
python -m scripts.backend notify preview --output forhaandsvisning
python -m scripts.backend checkpoint export backup.sqlite
```

Migrationerne installeres i det permanente Supabase-projekt med en manuel workflow, der som standard kun kører dry-run og verificerer resultatet. Produktionsbaseline fra fase 1B etableres på samme måde med indsamlerens begrænsede login. [Installation i hosted Supabase](docs/supabase-hosted-install.md) · [Produktionsbaseline](docs/production-baseline.md)

`identify` læser kun officielle kilder og skriver intet. De øvrige kommandoer kræver `MONITOR_DATABASE_URL` i servermiljøet. En database får sin produktionshistorik én gang med `checkpoint bootstrap` fra et fase 1B-checkpoint, eller med `--initialize` på en tom database. Herefter afvises fase 1B-checkpoints, så to historikker ikke blandes.

## Udvidet RSS-dækning (fase 6C)

Efter ejerens aktivering aflæser en særskilt workflow 43 danske og engelske dokumentfeeds hver fjerde time. Den daglige indsamling knytter også tidligere ufordelte feedposter til aktive sager. Ved idriftsættelse installeres migrationen først, hvorefter ejeren kan sætte repository-variablen `MONITOR_RSS_ENABLED=true`. [Datakvalitet, opbevaring og trinvis opsætning](docs/phase-6c-report.md) · [RSS-workflow](.github/workflows/document-rss.yml)

## Østrigs parlaments EU-database (fase 6D)

Det østrigske parlaments EU-database modtager Rådets dokumenter fra Delegates Portal, herunder metadata for LIMITE-dokumenter. En separat adapter læser databasens offentlige JSON-søgning og sagssider. Den henter aldrig dokumentfiler og respekterer parlamentets robots.txt. Den er deaktiveret som standard og aktiveres med repository-variablen `MONITOR_AT_MODE=live`. [Undersøgelse, måling og aktivering](docs/phase-6d-report.md)

```sh
python -m scripts.monitor.at_audit --checkpoint /sti/til/kopi.sqlite --rss-audit docs/data/phase-6c-feed-audit.json \
  --cache /privat/mappe --output at-audit.json --wk-list "ST 11462/2023 INIT"
```

## Rådets dokumentregister (fase 6B)

Rådets dokumentregister er den primære kilde til Rådets dokumenter og offentlighedsstatus. Registeradapteren søger på sagsnummer, COM-henvisning, dokumentnummer og titelord med fuld pagination og inkrementel opdatering. Den er deaktiveret som standard, fordi Rådets robots.txt ikke tillader automatisk hentning, og webstedet svarer med en browserkontrol. Daterede, manuelt gemte opslag kan indlæses uden netværk. [Register og aktivering](docs/council-register.md) · [Fase 6B-rapport og datakvalitet](docs/phase-6b-report.md)

```sh
python -m scripts.monitor --db checkpoint.sqlite register-quality --output datakvalitet
```

## Webapplikation

Webapplikationen i `web/` bruger Next.js App Router, TypeScript, Tailwind og shadcn/ui. Log ind med en oprettet Supabase-bruger for at følge sager, gennemgå dokumentversioner med deres dokumenthoveder og se mødebelæg. Der er ingen fuldtekstsøgning; dokumenter findes gennem sagerne og deres filtre. Start lokal Supabase og importér et checkpoint, angiv de to offentlige Supabase-variabler i `web/.env.local`, og kør `npm ci` og `npm run dev` fra `web/`. [Opsætning](docs/web-setup.md) · [Fase 3-rapport](docs/phase-3-report.md) · [Fase 6A – performance](docs/phase-6a-report.md)

## PostgreSQL-backend

Fase 2 tilføjer et permanent PostgreSQL-skema, en kontrollerbar import fra de faktiske målinger og et Supabase-læse-API til brugergrænsefladen. En bruger kan følge egne sager gennem Supabase Auth. Fase 2's fuldtekstsøgning blev fjernet i december 2026 for at spare lagerplads; databasen har nu kun dokumenthovederne. [Lagerforbrug og dataindsamling](docs/storage-optimization.md)

Start lokalt med Docker og Supabase CLI. Installér Python-afhængigheder med `python -m pip install -r requirements-postgres.txt`, og kør `supabase start`. Opsætningsvejledningen viser, hvordan du indlæser den private serverforbindelse, henter et Actions-checkpoint, importerer det to gange og verificerer alle sider og relationer. Den eksisterende hverdagsmåling bruger fortsat SQLite og sine oprindelige afhængigheder. [Supabase, import og API](docs/supabase-setup.md) · [Faktiske testresultater](docs/phase-2-report.md) · [PostgreSQL-test i Actions](.github/workflows/phase-2.yml)

## Installation og test af SQLite-prototypen

Kommandoerne køres i repoets rod på Linux med Python 3.11+, SQLite og Popplers `pdftotext` på PATH. På Debian og Ubuntu findes programmet i `poppler-utils`. SQLite-prototypens eneste Python-afhængighed er lxml.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python poc/poc.py
```

## Daglig måling af tre sager

Workflowen måler udbudsforordningen, AI-forordningen og toldreformen på hverdage kl. 06.17 UTC (07.17 dansk vintertid, 08.17 dansk sommertid). Planen fortsætter efter den tiende hverdag. Efter merge til standardbranchen kan **Actions → Fase 1B – daglig måling → Run workflow** starte en ekstra måling på samme branch. Pull requests kører offline-regressionstest. [Workflow](.github/workflows/phase-1b.yml) · [Fase 1B-rapport](docs/phase-1b-report.md) · [Databaseforslag](docs/database-design.md)

```sh
python -m scripts.monitor --db maaling.sqlite measure --output maaling --pdf-limit 8
python -m scripts.monitor --db maaling.sqlite measure --output historik --pdf-limit 32 --history
```

Brug samme database ved næste kørsel. `--history` medtager den store XML-eksport for toldreformen. Hver måling læser hver af de otte tilladte feeds én gang og afstemmer alle tre sager med Law Trackers JSON og CELLAR. Resultatmappen indeholder den fulde `measurement.json`, den kompakte `comparison.json` og den læsbare `report.md`. Måling og rapport viser faktisk måletid, problemer og status for hverdagsmålet. JSON indeholder desuden samtlige medlemmer af LD og LPD, første/seneste observation, overlap, nye versioner, ændret adgang og dokumenterne på hvert møde. Første vindue er en baseline. Manglende overlap eller et ugyldigt vindue markeres. Flere kørsler på samme danske dato tæller som én hverdag. Målingen gemmer brugbare delresultater ved kildefejl. Læs `complete`, `problems`, `gaps` og `complete_weekdays` for datakvaliteten.

**Historik mellem Actions-kørsler.** Hver kørsel downloader den senest udgivne kumulative SQLite-fil fra samme repositorium, workflow og standardbranch, kontrollerer databasens integritet og tidligere gennemførte kørsler og udgiver et nyt `phase-1b-state-<run>-<attempt>`. Workflowen serialiserer skrivning og bruger kun `contents: read` og `actions: read` til målejobbet. GitHubs artifact-tjeneste håndterer upload. Rapporten har sit eget artifact. En kopi af state-artifactet kan pakkes ud og bruges med CLI’en på en anden maskine.

Hvert artifact har op til 90 dages opbevaring inden for repositoriets loft. En ny kørsel fornyer opbevaringen af hele den hidtidige serie. Ved en længere pause skal den seneste SQLite-fil arkiveres privat inden udløb. Mangler historikken fra en tidligere gennemført kørsel, stopper workflowen. Kun en tom serie uden tidligere gennemførte kørsler initialiseres automatisk. Nuværende visning og historiske sikkerhedskopier har forskellige levetider. Fjern berørte ældre artifacts og sikkerhedskopier særskilt ved en tilbagetrækning, der også kræver sletning fra backup.

**Adgang og dokumenthoveder.** Fra hver offentlig PDF gemmes kun dokumenthovedet: første side, højst 4.000 tegn. Det viser dokumenttype, afsender, modtager og emne ved versionen. Der er ingen fuldtekstsøgning. Publicerede deludgaver behandles som egne filer. En fuld udgave kan blive trukket tilbage, selv om dens URL er den samme. Kun en præcist dokumenteret, fortsat tilladt fil kan gemme et dokumenthoved. Hver batch gennemgår filerne på tværs af sager, år og versionstyper, herunder tillæg, rettelser og flerdelte manifestationer. Den engelske udgave læses først. Den danske udgave af samme komponent hentes kun, når den engelske ikke er offentliggjort, fejler eller ikke har et emnefelt; ellers registreres den som »ikke hentet«. Standardgrænsen er otte filforsøg. `--pdf-limit 0` måler kilder uden downloads. Status skelner mellem afventende filer, manglende publiceringslink, læst dokumenthoved, første side uden tekst, ikke hentet dansk udgave samt transport- og udtræksfejl. Et teknisk fejlresultat bevares, og et nyt automatisk forsøg kan tidligst ske efter ét døgn. Workflowen sender ingen mail.

En relation kan godkendes, afvises eller genåbnes. Brug dens type og de to kanoniske nøgler i kompakt JSON-format. `sample` og målingens JSON viser nøgler og belæg. Eksemplet kræver den registrerede relation i den lokale database.

```sh
python -m scripts.monitor --db maaling.sqlite review '["case_document","2023/0156(COD)","ST 10461/2025 INIT"]' approved --reviewer redaktoer --reason "Versionen er anført på sagens Coreper-hændelse 27. juni 2025"
```

## Prøv de officielle kilder

```sh
python -m scripts.monitor --db udbud.sqlite collect --xml
python -m scripts.monitor --db udbud.sqlite coverage
python -m scripts.monitor --db udbud.sqlite checks
python -m scripts.monitor --db ai.sqlite collect --case '2021/0106(COD)' --skip-feeds
```

`collect` bruger EU Law Tracker, CELLAR, EUR-Lex og de officielt udbudte RSS-feeds. `--xml` undersøger desuden identifikatorer i Law Trackers XML-træ. Brug `--case`, `--celex`, gentaget `--term` og `--body` til andre sager. Første søgeterm bør være sagens præcise titel, efterfølgende termer fungerer som supplerende søgeord. Udbudsforordningen, AI-forordningen og toldreformen har forudfyldte værdier.

Exitkode 0 betyder, at de valgte læsere gennemførte den afgrænsede kørsel. Exitkode 2 betyder, at der er brugbare delresultater eller registrerede kildeproblemer. `checks` viser den seneste kørsels konkrete URL'er, HTTP-status, svarformat, begrænsninger og fejl. Eksempelvis har EUR-Lex både leveret læsbart HTML med HTTP 200 og tomt HTML med HTTP 202.

## Prøv dokumenthoveder fra et rent checkout

Følgende prøve læser de tidligere verificerede, offentlige links fra det lille JSON-udvalg og henter filerne igen. De udvalgte sprogudgaver omfatter dansk og engelsk ST 12969/2026 ADD 4 samt engelsk CM 4835/2026 REV 1 og REV 2. Resultatet viser status, filens størrelse og checksum samt størrelsen af det gemte dokumenthoved. [Faktisk prøveudvalg](examples/phase-1.json)

```sh
python -m scripts.monitor --db pdf-demo.sqlite pdf-demo examples/phase-1.json
```

PDF-data går fra HTTPS til Poppler gennem hukommelsen. Hele filen hentes (højst 16 MiB), men Poppler konverterer kun første side (`pdftotext -f 1 -l 1`). En midlertidig fil til udtrukket tekst lukkes efter behandling. Den lokale database beholder dokumenthovedet, checksum og status. Ved en registreret adgangsbegrænsning fjernes de berørte dokumenthoveder. Brug `--refresh-pdf` til at genkontrollere allerede behandlede links i en almindelig indsamling. Arbejdsdokumentlister (WK) og andre opdagelsesopgaver læser fortsat alle sider, men gemmer ingen tekst.

## Gentag register- og mødekontrollen

Rådets aktuelle crawlerregel spærrer generel automatisk HTML-hentning. `collect --council-html` kontrollerer reglen med projektets egen brugeragent. Register- og kalenderadapterne kan også læse daterede, lokalt gemte sider fra konkrete opslag. RSS og de øvrige kilder fungerer uafhængigt heraf. [Kildeoversigt og adgangsvilkår](docs/data-sources.md)

1. Kopiér [listen over de konkrete opslag](examples/council-lookups.json) til en lokal mappe uden for Git som `captures.json`.
2. Åbn de ønskede officielle URL'er i listen og gem den oprindelige HTML i samme mappe med det angivne filnavn. Opdatér `observed` til det faktiske tidspunkt med tidszone. Hver resultatside har sin egen URL. Listen angiver også de seks mødesider for udbudssagen.
3. Kør samme import to gange mod samme database. Den første import etablerer en baseline. Efterfølgende importer viser ændringer og beholder tidligere fund, når en kilde mangler.

```sh
python -m scripts.monitor --db udbud-kontrol.sqlite collect --xml \
  --captures /sti/til/captures.json --number 12969/26 --number 4835/26 \
  --pdf 'ST 12969/2026 ADD 4' --pdf 'CM 4835/2026 REV 1' --pdf 'CM 4835/2026 REV 2'
python -m scripts.monitor --db udbud-kontrol.sqlite coverage
python -m scripts.monitor --db udbud-kontrol.sqlite changes
python -m scripts.monitor --db udbud-kontrol.sqlite sample --document 'WK 18045/2026 ADD 1'
python -m scripts.monitor --db ai-kontrol.sqlite collect --case '2021/0106(COD)' \
  --captures /sti/til/captures.json --max-pages 1 --skip-feeds
```

En enkelt konkret mødeside kan vælges med `--meeting URL`. `--max-pages` begrænser hver registersøgning til 1–10 sider. En afkortet resultatliste fremgår som `partial`. Databasen og rå HTML-opslag hører til lokalt. [Produktkrav](SPECIFICATION.md) · [Oprindelig offlineprototype](poc/README.md)
