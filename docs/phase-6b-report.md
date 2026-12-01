# Fase 6B – Rådets dokumentregister som primær datakilde

Fasen gør Rådets dokumentregister til den primære kilde i datamodellen og indsamlingen. En separat registeradapter understøtter søgning på sagsnummer, COM/KOM-henvisning, dokumentnummer og titelord. Den paginerer fuldstændigt og samler historik ind, når en sag tilføjes. Den løbende opdatering er inkrementel. Adapteren er **deaktiveret som standard**. [Kildeundersøgelse, adapter og aktivering](council-register.md)

Kildeundersøgelsen den 1. december 2026 viste to ting. Rådets åbne registerdatasæt er officielt nedlagt, og endpoints giver HTTP 404. Rådets websted besvarer desuden automatiske forespørgsler, selv efter robots.txt, med en browserkontrol (HTTP 403). Registeret kan derfor ikke aktiveres automatisk, før Rådet har givet tilladelse. Datakvalitetsrapporten nedenfor bygger på det, der faktisk er observeret: den automatiske indsamling og de daterede registeropslag fra fase 1.

## Grundlag for sammenligningen

| Grundlag | Indhold | Afgrænsning |
|---|---|---|
| Automatisk indsamling | Produktionens checkpoint fra GitHub Actions-kørsel 46636730163 den 1. december 2026 kl. 11.28 UTC (publiceringsdigest `13150e1f…`). Kilder: EU Law Tracker (JSON og for told XML), CELLAR, Rådets RSS og kontrolreferencen. | Tre målinger fra 29. november til 1. december |
| Registeret, udbud | Daterede opslag fra 29. november: komplet sagsnummersøgning (28 versioner, 13 grunddokumenter, 2 sider), titelsøgninger og to nummeropslag | Data er dokumenteret i [datakilder](data-sources.md) og [fase 1-rapporten](phase-1-report.md). De gemte HTML-sider indgår ikke i repoet. |
| Registeret, AI | Første side (20 af 70 træffere) af sagsnummersøgningen og første side af titelsøgningen | Delvis. Kun antallet af træffere kan bruges. |
| Registeret, told | Intet registeropslag | Ikke målt |

Tallene er genskabt med `python -m scripts.monitor --db <checkpoint> register-quality --output <mappe>`. Kommandoen beregner hverken kildeunikke lister eller dækningsgrad, når en komplet registersøgning mangler i checkpointet. [Værktøj](../scripts/monitor/register_quality.py)

## Den automatiske indsamling pr. kategori

### Grunddokumenter og versioner

| Sag | Grunddokumenter | Versioner | Heraf Rådet / Kommissionen (versioner) | EU Law Tracker, grunddok. / versioner | CELLAR, grunddok. / versioner |
|---|---:|---:|---|---:|---:|
| Udbud 2026/0265(COD) | 25 | 32 | 27 / 5 | 25 / 32 | 25 / 32 |
| AI 2021/0106(COD) | 21 | 33 | 29 / 4 | 11 / 14 | 21 / 33 |
| Told 2023/0156(COD) | 74 | 103 | 98 / 5 | 67 / 87 | 74 / 103 |

Rådets RSS bidrog ikke med sagsrelevante dokumenter i de tre aflæsninger. Kontrolreferencen bidrog med én version for told (ST 10461/2025 INIT).

### WK-, ST- og CM-dokumenter

| Sag | ST grunddok. / versioner | WK grunddok. / versioner | CM grunddok. / versioner | Øvrige versioner |
|---|---|---|---|---:|
| Udbud | 3 / 9 | 12 / 13 | 5 / 5 | 5 (COM, SEC, SWD) |
| AI | 16 / 27 | 0 / 0 | 0 / 0 | 6 (COM, SEC, SWD, PE) |
| Told | 42 / 71 | 1 / 1 | 26 / 26 | 5 (COM, SEC, SWD) |

### Versionskomponenter

Kategorierne overlapper. »Kombineret« betyder mere end én komponent, fx REV 1 ADD 1.

| Sag | INIT | REV | ADD | COR | Kombineret | Kommissionens FINAL / uspecificeret |
|---|---:|---:|---:|---:|---:|---|
| Udbud | 16 | 6 | 7 | 0 | 2 | 4 / 1 |
| AI | 16 | 7 | 8 | 1 | 3 | 3 / 1 |
| Told | 55 | 31 | 15 | 9 | 12 | 4 / 1 |

### Ikke-offentlige dokumenter og ændret offentlighed

| Sag | Offentlig | Delvis | Ikke offentlig | Uafklaret | Registrerede ændringer i offentlighed |
|---|---:|---:|---:|---:|---:|
| Udbud | 8 | 0 | 0 | 24 | 0 |
| AI | 24 | 0 | 0 | 9 | 0 |
| Told | 15 | 0 | 0 | 88 | 0 |

**Uden registeret kender systemet ingen ikke-offentlige dokumenter for de tre sager.** De supplerende kilder angiver ikke eksplicit, at et dokument er lukket. Derfor er 121 af 168 versioner uafklarede. Ved registeropslaget den 29. november var 9 af 28 versioner i udbudssagens sagsnummersøgning eksplicit ikke-offentlige, og 11 af 43 i titelsøgningen. Ændringer i offentlighed kan kun observeres pålideligt med gentagne registeropslag. Der er ingen observerede ændringer i måleperioden.

### Møderegistreringer

| Sag | Møderegistreringer | Bekræftet / sandsynlig / mulig | Versioner med bekræftet møderelation | Versioner med mødedato fra registeret |
|---|---:|---|---:|---:|
| Udbud | 57 | 11 / 1 / 45 | 27 | 0 |
| AI | 1 | 1 / 0 / 0 | 2 | 0 |
| Told | 65 | 39 / 0 / 26 | 86 | 0 |

Registerets felt »Date of meeting« gemmes fremover som metadata. Det opretter aldrig en møderelation.

### Sprogudgaver

| Sag | DA / EN sprogudgaver | DA / EN med kildebelagt PDF-link |
|---|---|---|
| Udbud | 28 / 28 | 4 / 8 |
| AI | 17 / 30 | 11 / 24 |
| Told | 90 / 93 (+ 1 EN fra kontrolreferencen) | 9 / 13 (+ 1 EN) |

Alle sprogudgaver i den automatiske indsamling stammer fra CELLAR. Registeret viste den 29. november direkte engelsk PDF-link for alle 19 offentlige versioner i udbudssagens sagsnummersøgning. Tre af dem havde også et dansk link.

## Sammenligning med registeret

### Udbudsforordningen

| Kategori | Register, 29. november | Automatisk indsamling, 1. december |
|---|---|---|
| Sagsnummersøgning, versioner / grunddokumenter | 28 / 13 | – |
| Rådsversioner / -grunddokumenter i alt | 37 / 19 i alle registeropslag | 27 / 20 |
| Ikke-offentlige versioner | 9 i sagsnummersøgningen | 0 |
| Offentlige versioner med direkte EN-link | 19 | 8 med EN-PDF-link i CELLAR |

**Dokumenter, der kun fandtes i registeret.** Fase 1 fandt syv grunddokumenter alene i registeret: CM 4828, ST 15211, ST 15694, WK 15018, WK 15445, WK 16163 og WK 18045, alle fra 2026. **Ingen af de syv findes i den automatiske indsamling den 1. december.** Det samme gælder dagsordenen CM 4853/2026 fra mødesiden. To versioner fra registeret mangler også, selv om grunddokumentet er kendt: WK 16561/2026 REV 1 (kun INIT er automatisk kendt) og CM 4835/2026 REV 1 (kun REV 2 er kendt). WK 18045/2026 INIT og ADD 1 var eksplicit ikke-offentlige i registeret.

**Dokumenter, der kun findes i de supplerende kilder.** Fase 1 målte 25 grunddokumenter i Law Tracker og CELLAR mod 19 i registeropslagene. De præcise lister kan ikke genskabes, fordi de gemte registersider ikke er bevaret. Listen beregnes derfor ikke. Kommissionens fem dokumenter (COM, SEC, SWD) findes kun i de supplerende kilder.

### AI-forordningen

Registerets sagsnummersøgning viste **70 træffere** den 29. november. Den automatiske indsamling har 29 rådsversioner. I udbudssagens komplette søgning var hver træffer en særskilt rådsversion med sagsnummeret. Gælder det også her, mangler mindst 41 registerposter i den automatiske indsamling. Det er en nedre grænse og ingen dækningsgrad, fordi kun første side blev læst. Fase 1B fandt ti AI-grunddokumenter, som kun CELLAR kendte: ST 8115, 9661, 9797, 11205, 11217 og 12778 fra 2021, ST 8364 og 15698 fra 2022 samt ST 7536 og 10199 fra 2024. Om registeret kender dem, er ikke målt.

### Toldreformen

Ingen registermåling. Fase 1B-rapporten dokumenterer, at arbejdsgruppen ifølge ST 10461/2025 INIT holdt over 100 møder om reformpakken fra 2023 til 2025. Den automatiske indsamling har 39 bekræftede mødehændelser, alle fra 2024 og senere. Der er 1 WK-dokument mod 71 ST-versioner. For udbudssagen fandt registeret derimod mange WK-dokumenter. Det tyder på et hul i de supplerende kilder, men giver ikke grundlag for at tælle de manglende dokumenter.

### Usikre eller manglende sagstilknytninger

| Kategori | Udbud | AI | Told |
|---|---:|---:|---:|
| Sandsynlige eller mulige sagsrelationer i den automatiske indsamling | 0 | 0 | 0 |
| Registerposter med sagsnummer for flere sager | Ikke målt | Ikke målt | Ikke målt |
| Registerposter uden sagsnummer, fundet via titel | 5 af 29 medtagne titelfund var ikke i sagsnummersøgningen (29. november) | Ikke målt | Ikke målt |

Den automatiske indsamling følger kun eksakte dossierrelationer og hændelsesankre, så alle relationer er bekræftede. Prisen er, at dokumenter uden en sådan relation ikke findes. Registeradapteren markerer titel- og COM-fund som sandsynlige eller mulige. De kan godkendes eller afvises manuelt i den eksisterende gennemgang.

## Konklusion

1. Den automatiske indsamling mangler ikke-offentlige dokumenter, en del WK- og CM-dokumenter og nyere versioner af kendte grunddokumenter. Registeret er den eneste kilde til eksplicit offentlighedsstatus.
2. Registeret er ikke fuldstændigt alene. Kommissionens dokumenter og nogle rådsdokumenter uden sagsnummer i registeret findes via Law Tracker og CELLAR. Kilderne skal kombineres.
3. Der er ikke et verificeret sammenligningsgrundlag til at beregne en dækningsgrad. Datakildesiden viser derfor altid, at fuldstændig dækning ikke er dokumenteret.

## Anbefaling til aktivering

1. **Nu:** Behold registerintegrationen deaktiveret i produktion. Rådets robots.txt forbyder automatisk hentning, og webstedet svarer med en browserkontrol.
2. **Inden for få uger:** Ejeren kontakter Rådets generalsekretariat (åbenhed og aktindsigt) og spørger om et maskinlæsbart registeradgangspunkt eller tilladelse til højst 40 serielle forespørgsler om dagen med projektets User-Agent.
3. **Imens:** Ejeren foretager ugentligt et dateret, manuelt sagsnummeropslag for hver kontrolsag i en browser og gemmer siderne. `python -m scripts.monitor --db kopi.sqlite register --captures manifest.json --historical` indlæser dem i en kopi af checkpointet uden netværk. Så kan `register-quality` beregne kildeunikke lister og ændringer i offentlighed på et verificeret grundlag.
4. **Ved tilladelse:** Aktivér `live` med `MONITOR_REGISTER_APPROVAL` og et budget på 10 forespørgsler i den første uge. Følg kildestatus på datakildesiden.
5. **RSS:** Indfør en let feedkørsel hver 4. time på hverdage, når produktionsworkflowen må ændres. Den mindsker risikoen for tabte LD-poster. [Måling og begrundelse](council-register.md#3-rss-hyppigere-end-dagligt)

## Verifikation

| Kontrol | Resultat |
|---|---|
| `python -m unittest discover -s tests` | 92 tests bestod lokalt med Python 3.13, heraf 16 nye registertests. |
| PostgreSQL-tests for backend og produktion | 25 tests bestod lokalt mod PostgreSQL 16. Produktionstesten kontrollerer, at registeret er slået fra som standard. |
| CI | Se pull requesten |
| Fase 1B | Målingen kalder indsamlingen uden registerindstillinger og er uændret |
| Netværk | Ingen registersøgning blev sendt. Dagens kildeundersøgelse brugte robots.txt på to værter, fire HEAD-kald til det nedlagte datasæt, to aflæsninger af LD og én af LPD, ét PDF-kald og dataportalens søge-API. |
