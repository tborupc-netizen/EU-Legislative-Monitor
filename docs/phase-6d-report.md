# Fase 6D – Østrigs parlaments EU-database og historiske WK-lister

Det østrigske parlaments EU-database (EU-Datenbank) er en brugbar, maskinlæsbar supplerende kilde til Rådets dokumentmetadata. Den indeholder også LIMITE-dokumenter. Målingen 1. december 2026 kørte den nye adapter historisk for de tre kontrolsager og sammenlignede med produktionens checkpoint fra kl. 11.28 UTC. Adapteren fandt **136 versioner, der ikke var i produktionen**: 16 i udbudssagen, 67 i AI-sagen og 53 i toldsagen. Heraf er 102 bekræftede, fordi kilden selv angiver sagsnummeret. Alle syv grunddokumenter, som tidligere kun var fundet i Rådets register, blev genfundet. Adapteren er udviklet, testet og **deaktiveret som standard**. [Maskinlæsbar måling](data/phase-6d-at-audit.json) · [Adapter](../scripts/monitor/sources/parlament_at.py) · [Måleværktøj](../scripts/monitor/at_audit.py) · [Fase 6C](phase-6c-report.md)

## Konklusion

| Spørgsmål | Svar |
|---|---|
| Teknisk adgang | Ja. Offentlig JSON-søgning med POST og JSON-sagssider med GET. Alle 443 loggede kald gav HTTP 200 eller 303. Der var ingen blokering, browserkontrol eller rate limit. |
| Tilladt brug | Betinget. EU-databasen er **ikke** et af parlamentets 25 CC BY 4.0-datasæt. Webstedets generelle brugsvilkår tillader private, ikke-kommercielle formål med kildeangivelse. Ejeren bekræftede den 1. december 2026, at projektet er til privat og ikke-kommerciel brug. Ved ændret formål skal vilkårene vurderes igen. |
| Robots | `/Filter/`, `/gegenstand/` og `?json=TRUE` er tilladt. Dokumentnummersøgningen `/eu-internationales/eu-datenbank/dokumentennummer` og `/suche` er forbudt. De bruges ikke. |
| Dækning | Væsentlig forbedring. WK- og ikke-offentlige dokumenter for alle tre sager, versioner via »samemat«, mødedatoer og arbejdsgruppe. Fuld WK-strøm findes først fra oktober 2025. Før da er WK-dokumenterne et udvalg. |
| Anbefaling | Ejeren aktiverer med `MONITOR_AT_MODE=live` efter bekræftelse af formålet. Titelfund (sandsynlige) gennemgås i den eksisterende relationsgennemgang. |

## Kilden og vilkårene

Ifølge parlamentets vejledning overføres Rådets officielle dokumenter fra Delegates Portal elektronisk med deres metadata siden 2012. Databasen vokser med omkring 300 dokumenter om dagen. For LIMITE- og RESTREINT-dokumenter vises kun oversigtssiden. Højere klassifikationer findes kun på papir. Målingens data bekræfter tre overførselsveje. **»U32 Übermittlung«** bringer Rådets ST- og CM-dokumenter (set fra marts 2019). **»CIxP Übermittlung«** bringer alle WK-dokumenter (set fra 8. oktober 2025). Ministerierne har før den tid videresendt et udvalg af WK-dokumenter. [EU-databasen](https://www.parlament.gv.at/eu-internationales/eu-datenbank) · [Vejledning](https://www.parlament.gv.at/eu-internationales/eu-datenbank/leitfaden)

Open data-siden beskriver JSON-API'et generelt: enhver filtersøgning kan hentes som JSON, og detaljesider fås med `?json=TRUE`. Licenssiden lister de 25 CC BY 4.0-datasæt. EU-ausschüsse-udtalelser er med, EU-dokumentdatabasen er ikke. Det, der ikke er beskrevet som open data, »unterliegt den allgemeinen Nutzungsbedingungen«. Brugsvilkårene tillader brug til politisk rapportering, politisk uddannelse og private, ikke-kommercielle formål, med angivelsen »© Parlamentsdirektion«. Tredjepartsrettigheder skal brugeren selv afklare. Rådets egne metadata vises allerede offentligt i Rådets register. Parlamentet forbeholder sig at forbyde en brug. [Open data](https://www.parlament.gv.at/recherchieren/open-data) · [Daten und Lizenz](https://www.parlament.gv.at/recherchieren/open-data/daten-und-lizenz/index.html) · [Nutzungsbedingungen](https://www.parlament.gv.at/services/hilfe/nutzungsbedingungen/index.html) · [robots.txt](https://www.parlament.gv.at/robots.txt)

Løsningen kræver ingen kontakt til Rådet, ingen konto, ingen betaling og intet løbende brugerarbejde. Adapteren læser kun metadata. Den henter hverken parlamentets PDF- eller DOCX-kopier eller noget bag login.

## API'et

| Funktion | Kald | Verificeret |
|---|---|---|
| Søgning (»Suche nach Betreff«) | `POST /Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030&pageNumber=N&pagesize=100` med JSON-krop | Svar `{pages, count, header, rows}`. 15 kolonner, bl.a. modtagelsesdato, dokumenttype, rådsnummer med version og LIMITE, EU-nummer, fuld titel og relativt link. |
| Formularfelter | `POST …?jsMode=FIELDS&FBEZ=WFP_030` | `R_07JM` (T7 eller JM), `JAMO`, `R_AEO`, `R_TYP`, `ITYP` (22 dokumenttyper) og `SUCH` (fritekst i titel og titelens referencedel) |
| Periode | `JAMO` | `YYYYMM` giver en måned og `YYYY` et helt år. Flere måneder i samme kald virker ikke, kun den første bruges. |
| Paginering | `pageNumber`, `pagesize` | For oktober 2026 (6.501 poster, 326 sider à 20) overlappede side 1 og 2 ikke. Adapteren bruger 100 pr. side. |
| Sagsside | `GET /gegenstand/{GP}/EU/{nr}?json=TRUE` | `pagetype=eugeschichtsseite`. En versionsside svarer HTTP 303 til grunddokumentets side, som viser versionerne under `samemat`. |
| Opdatering | – | Ingen ændringsdato i søgningen. Sagssiden har `update` og `einlangen`. Adapteren genlæser derfor det aktuelle år, og i januar også det foregående. |

**Søgemuligheder.**

| Søgning | Resultat |
|---|---|
| Interinstitutionelt sagsnummer | Den egentlige sagsnummersøgning (`FART=INT`) ligger på den robots-forbudte dokumentnummerside og bruges ikke. Sagssiden angiver selv sagsnumre under »Interinstitutionelle Dossiers«. Fritekst `2026/0265` fandt kun titler, der citerer nummeret (CM 4828/26). |
| COM-reference | Fritekst `COM(2026) 590` gav 4 træffere i 2026: CM 4828, følgebrev og COM-dokumentet på to sprog. |
| Rådets dokumentnummer | Fritekst er delstrengssøgning: `7127/26` fandt også WK 17127/26. `12969/26` gav 13 og `WK 14963/26` 9 træffere. |
| WK, ST og CM | Dokumenttypen kan filtreres (`ITYP`, fx `EUWK`). Rådsnummeret med version står i hver række. |
| Titel og emnekoder | `SUCH` søger i titlen. Emnekoder ligger i sagssidens felt `subjectmatter` (Rådets koder, fx MAP, CODEC). Filteret `WFP_032` med `SG=MAP` gav 39 dokumenter i oktober 2026. |
| Arbejdsgruppe og mødedato | Sagssiden har arbejdsgruppe med kode (fx `WWVERG`) og `sessions` med mødedatoer. Filteret `WFP_031` med `EUST=WWVERG` gav tre dagsordener i oktober 2026 og 19 dokumenter, når mødedokumenter var medtaget. |

**Sammenkædede dokumenter på sagssiderne.** `interinst` angiver sagsnumre. `samemat` giver andre versioner og sprog af samme dokument med nummer, dato, mærkning og titel. `samesession` angiver andre dokumenter til samme møde. `reference`, `referenced`, `council` og `proposal` peger på nævnte dokumenter, fx Kommissionens forslag og rådsdokumentet, der videresender det. Adapteren bruger `interinst` og `samemat` til relationer. Dokumentreferencerne gemmes som metadata. `samesession` bruges ikke, fordi et fælles møde ikke viser sagstilknytning.

## Kontroleksemplerne

Alle seks sider svarede HTTP 200 som JSON den 1. december 2026.

| Side | Dokument | Mærkning | Sagsnummer på siden | Arbejdsgruppe / mødedatoer | Bemærkning |
|---|---|---|---|---|---|
| [91063](https://www.parlament.gv.at/gegenstand/XXVIII/EU/91063) | WK 13779/26 | LIMITE | Intet | Vergabe öffentlicher Aufträge / 17.9.2026 | Fundet via titlen, derfor sandsynlig relation |
| [95971](https://www.parlament.gv.at/gegenstand/XXVIII/EU/95971) | WK 14963/26 | LIMITE | 2026/0265 COD | Samme / 17.9., 18.9., 2.10., 30.10.2026 | `samemat` viser REV 1, COR 1 og REV 1 ADD 1–6 |
| [98767](https://www.parlament.gv.at/gegenstand/XXVIII/EU/98767) | WK 16163/26 | LIMITE | 2026/0265 COD | Ingen | Tidligere kun fundet i registeret |
| [100622](https://www.parlament.gv.at/gegenstand/XXVIII/EU/100622) | WK 16826/26 | LIMITE | 2026/0265 COD | Samme / 30.10.2026 | |
| [64736](https://www.parlament.gv.at/gegenstand/XXVIII/EU/64736) | WK 4413/26 | LIMITE | 2023/0156 COD | Zollunion / 23.3.2026 | Henviser til WK 4269/26 |
| [64008](https://www.parlament.gv.at/gegenstand/XXVII/EU/64008) | COM(2021) 206, DE | PUBLIC | 2021/0106 COD | – | Videresendt som ST 8115/21; Parlamentets behandling i Nationalrat og Bundesrat |

## Datakvalitetsmåling

Adapteren søgte hvert år fra sagens start til 2026 på sagsnummeret, COM-referencen, en karakteristisk frase fra den officielle titel og kontrolsagens titelord, i alt 40 søgninger. Den læste 240 sagssider. Sammenligningsgrundlaget er produktionens checkpoint fra workflowkørsel [46636730163](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46636730163) (artefakt `production-checkpoint-46636730163-1`, zip sha256 `8554c777…`, `monitor.sqlite` sha256 `884f0ba0…`). Dette er også grundlaget for 6B og 6C.

| Sag | Søgefraser ud over sagsnummer og COM |
|---|---|
| Udbud 2026/0265(COD) | Public Procurement Act; public contracts and concessions |
| AI 2021/0106(COD) | LAYING DOWN HARMONISED RULES ON ARTIFICIAL INTELLIGENCE; Artificial Intelligence Act |
| Told 2023/0156(COD) | establishing the Union Customs Code and the European Union Customs Authority |

### Grunddokumenter og versioner

| Sag | Produktion: grunddok. / versioner | EU-databasen: grunddok. / versioner | Fælles versioner | **Nye** grunddok. / versioner | Nye bekræftede / sandsynlige | Samlet, hvis kombineret |
|---|---:|---:|---:|---:|---:|---:|
| Udbud | 25 / 32 | 21 / 36 | 20 | **9 / 16** | 12 / 4 | 34 / 48 |
| AI | 21 / 33 | 68 / 89 | 22 | **56 / 67** | 39 / 28 | 77 / 100 |
| Told | 74 / 103 | 77 / 96 | 43 | **47 / 53** | 51 / 2 | 121 / 156 |

Ingen af fundene havde kun mulig tilknytning. Sandsynlige fund har den officielle titelfrase eller kontrolsagens første titelord, men ingen sagsnumre på siden.

### Fordeling på serier (nye grunddokumenter / versioner)

| Sag | WK | ST | CM | Øvrige |
|---|---|---|---|---|
| Udbud | 6 / 13 | 2 / 2 | 1 / 1 | – |
| AI | 25 / 25 | 26 / 35 | 4 / 5 | PE-CONS 1 / 2 |
| Told | 20 / 22 | 25 / 29 | 1 / 1 | PE-CONS 1 / 1 |

Til sammenligning havde produktionen 13, 0 og 1 WK-versioner i de tre sager.

### Konkrete nye dokumenter

- **Udbud.** Alle syv tidligere registereksklusive grunddokumenter blev fundet. CM 4828, ST 15211, ST 15694 og WK 16163 er bekræftede. WK 15018 og WK 15445 (»Presentation by the Commission on the Public Procurement Act«) samt WK 18045/2026 INIT og ADD 1, som var lukkede i registeret, er sandsynlige. Otte af de 16 nye versioner var heller ikke blandt 6C's RSS-kandidater: WK 14963/2026 INIT, REV 1 ADD 3 og ADD 4, WK 15018, WK 15445, WK 18045 INIT og ADD 1 samt WK 18616/2026 fra 30. november. Fra registerets liste mangler fortsat WK 16561/2026 REV 1, CM 4835/2026 REV 1 og dagsordenen CM 4853/2026.
- **AI.** Bl.a. 33 bekræftede ST-versioner fra 2021–2026, fx ST 14278/21, ST 15688/23 med to rettelser og ST 5662/24. Dertil PE-CONS 24/24 INIT og REV 1, Kommissionens WK-præsentationer af artiklerne fra 2021 (fx WK 6771/21 og WK 10396/21) og WK 8796/23 før andet trilogmøde. 28 er sandsynlige via titlen. Tre af dem vedrører anvendelsen af den vedtagne forordning (CM 3805/24, ST 12603/24 og WK 11607/24) og kræver manuel stillingtagen. ST 10623/25, ST 16571/25, ST 6980/26 og ST 7736/26 om forordning 2024/1689 er bekræftede, fordi kilden angiver sagsnummeret.
- **Told.** 22 WK-versioner fra 2026, fx WK 4413/26 og WK 4269/26 om sanktioner, 29 ST-versioner fra 2025–2026 (fx ST 8190/26, rådets førstebehandlingsholdning) og PE-CONS 62/26.

Alle konkrete nye versioner med dato, mærkning, sprog og sagsside står under `examples_new` i den maskinlæsbare måling.

### Hvad EU-databasen ikke fandt

Produktionen kender 13, 11 og 60 versioner, som EU-databasens titelsøgning ikke fandt. Det drejer sig især om dagsordener (CM) og Coreper-dagsordener. Deres titel nævner hverken sag eller COM, fx CM 2096/25 eller ST 16390/24 »PERMANENT REPRESENTATIVES COMMITTEE (Part 2)«. Fase 6C's 12 RSS-kandidater i toldsagen er sådanne Coreper-dagsordener. De findes i databasen, men ikke via titlen. Kilden supplerer derfor CELLAR, Law Tracker og RSS. Den erstatter dem ikke.

### Eksistens, offentlighedsstatus og fuldtekst

| Sag | LIMITE / PUBLIC (versioner) | Fil vist af parlamentet / ikke vist | Mødedato og arbejdsgruppe | Sprog EN / DE |
|---|---|---|---:|---|
| Udbud | 22 / 14 | 14 / 22 | 12 | 36 / 6 |
| AI | 58 / 31 | 31 / 58 | 50 | 75 / 16 |
| Told | 68 / 28 | 28 / 68 | 58 | 92 / 20 |

De tre forhold holdes adskilt:

1. **Eksistens.** Hver fundet version gemmes som kildebelagt version med EU-databasens sagsside som belæg.
2. **Offentlighedsstatus.** Rådets mærkning gemmes. »LIMITE« står i `markings`. Adgangsstatus forbliver »uafklaret«, fordi parlamentets bemærkning »nicht öffentlich zugänglich« kun beskriver deres eget websted. Rådet kan have frigivet dokumentet. »PUBLIC« med en fil vist af parlamentet registreres som svag offentlig angivelse. Den kan aldrig tilsidesætte en registerangivelse eller en eksplicit RSS-oplysning om lukning.
3. **Fuldtekst.** Parlamentets filer hentes aldrig, og der dannes intet downloadlink. Tekstindeksering sker fortsat kun fra Rådets eller CELLAR's offentlige filer.

Mødedatoer og arbejdsgruppe gemmes som metadata på den side, der angiver dem. De danner aldrig en møderelation.

## Historiske WK-lister

Generalsekretariatet udsender offentlige ST-noter med lister over de WK-dokumenter, der er fordelt i en arbejdsgruppe. Parseren udtrækker nummer, version, oprettelsesdato, emne og arbejdsgruppe fra teksten. PDF'en læses i hukommelsen og slettes straks.

**Fundsteder.**

| Kilde | Resultat |
|---|---|
| CELLAR (EUR-Lex' dataarkiv) | En fuldtekstsøgning på `"List of working papers"` gav 278 rådsdokumenter fra 2017–2025. Ingen af dem er fra arbejdsgrupperne for told, telekommunikation eller udbud. ST 11462/2023 findes slet ikke i CELLAR. |
| EUR-Lex | EUR-Lex' søgesider blev ikke brugt. Deres dokumentdata kommer fra CELLAR. |
| EU-databasen | Fritekstsøgningen gav 264, 232, 228, 218 og 53 træffere i 2021–2025. Den fandt lister for Customs Union (ST 5463/21, 10385/21, 5158/22, 11004/22, 5365/23, 11462/23, og LIMITE-mærkede 5061/24, 11895/24, 5279/25) og for Telecommunications and Information Society (ST 7921/21, 11378/21, 6172/22, 5530/23, 5635/23, 5446/24, 6555/24). Desuden fandt den ældre lister for udbudsgruppen (2020–2023), som ligger før den aktuelle sag. |

**Læste lister.** De tre LIMITE-mærkede toldlister blev ikke forsøgt hentet.

| Liste | WK-versioner | Kandidater for sagen | Heraf også i EU-databasen | I produktionen |
|---|---:|---:|---:|---:|
| ST 11462/23, Customs Union jan.–jun. 2023 | 72 | 0 | – | 0 |
| ST 7921/21, telekom m.fl. | 308 | 0 | – | 0 |
| ST 11378/21 | 646 | 0 | – | 0 |
| ST 6172/22 | 264 | 42 (AI) | 16 | 0 |
| ST 5530/23 | 659 | 23 (AI) | 0 | 0 |
| ST 5635/23 | 756 | 23 (AI) | 0 | 0 |
| ST 5446/24 | 489 | 2 (AI) | 1 | 0 |
| ST 6555/24 | 508 | 2 (AI) | 0 | 0 |

Listerne gav **92 unikke WK-kandidater for AI-sagen**. 17 af dem fandt EU-databasen også, ingen var i produktionen. Alle er kun *mulige*, fordi listernes emnefelt kun bruger kortformen »Artificial Intelligence Act«. Arbejdsgruppen er aldrig grundlag for en relation. I toldlisten fra første halvår 2023 nævner ingen række sagen, idet forslaget først kom den 17. maj 2023.

**Begrænsninger ved udtrækket.** Telekomlisterne centrerer celler med flere linjer lodret. En linje over eller under et nummer kan derfor tilhøre nabo-rækken. Kun teksten på nummerlinjen tæller som belæg, den øvrige tekst gemmes som kontekst. Tre rækker i ST 6555/24 har en revisionsbetegnelse uden nummer (fx »WK 14268 2023 REV«). De rapporteres som ufortolkede og gættes ikke. Listerne kan understøtte en manuel gennemgang. De er ikke koblet på den daglige indsamling.

## Adapteren

`scripts/monitor/sources/parlament_at.py` er adskilt i transport, normalisering, relevans og registrering.

- **Transport.** Serielle kald med mindst 3 sekunders mellemrum (standard 4). robots.txt læses før første kald og kontrolleres for hver adresse. Ved robots-forbud, browserkontrol, HTTP 401/403/407/429 eller `Retry-After` stopper resten af kørslen. Der er et loft over forespørgsler og over sagssider pr. kørsel. En omdirigering følges kun til en sagsside på samme vært efter en ny robots-kontrol. Den fælles HTTP-klient har fået `post_json`. Parlamentets vært er tilføjet listen over tilladte værter, men omdirigeringer derfra følges aldrig automatisk.
- **Normalisering.** Rådsnumre (`WK 14963/26 REV1ADD5`, `RAT: WK 14963/26 REV  1 ADD  1`, ST uden præfiks, CM, PE-CONS) bliver til projektets nøgler, fx `WK 14963/2026 REV 1 ADD 5`. Kommissionens numre følger CELLAR (`COM … FINAL`, `SEC … UNSPECIFIED`). **Et nummer accepteres kun, når sagssiden angiver Rådet (`RAT|`) eller Kommissionen (`COM|`) som ophav.** Ellers kunne fx »846/26« (en Antici-note), et nationalt eller et ministerielt nummer blive forvekslet med ST 846/26. Sprog hentes fra første ord, så »deutsch (orginalsprache englisch)« giver `de`. »mehrsprachig« giver intet sprog.
- **Relevans.**
  - *Bekræftet*: sagsnummeret står under »Interinstitutionelle Dossiers«, nummeret står i titlen, eller versionen er kendt fra en anden kilde.
  - *Sandsynlig*: titlen indeholder den officielle titelfrase eller kontrolsagens første titelord.
  - *Mulig*: titlen indeholder et andet titelord.
  - Fraser matches på ordgrænser, så »Artificial Intelligence Act« ikke findes i »Artificial Intelligence Action Summit«. Det fjernede otte falske AI-fund i en tidligere kørsel.
  - En side med andre sagsnumre udelukker titelmatch. Dokumenter med flere sagsnumre knyttes til dem alle.
- **Inkrementel drift.** Første kørsel for en sag læser alle år. Herefter genlæses kun det aktuelle år, og i januar også det foregående. Sagssider genlæses kun, når søgerækken har ændret sig. Tilstanden ligger i checkpointets tabeller `parlament_at_queries` og `parlament_at_items`. Rækker over sidebudgettet udskydes til næste kørsel.
- **Datamodel.** Ingen migration. Kilden hedder `parlament_at` i de eksisterende fakta, belæg og relationer. Webappen viser kilden som »Østrigs parlament, EU-database« og linker til sagssiden. Fil-links er uændrede og kan kun komme fra Rådet eller CELLAR.

**Ressourceforbrug.** Undersøgelsen og målingen sendte i alt 443 loggede forespørgsler. Hertil kommer omkring 25 manuelle `curl`-kald og 30 kald i målingens første kørsel. Kaldene fordelte sig over 30 minutter (21.08–21.37 UTC) og overførte 6,4 MB. Søgekald tog i gennemsnit 4,7 sekunder og højst 9,8 sekunder. En historisk kørsel for de tre sager bruger omkring 300 kald. En daglig kørsel bruger cirka 12 søgekald, robots.txt og typisk 5–30 nye sagssider. Med 4 sekunders interval tager det 1–3 minutter. Det er et planlægningsestimat. Der er ingen måleserie fra drift.

## Idriftsættelse

1. Gennemgå og merge PR'en. Repository-variablen `MONITOR_AT_MODE` er tom, så adapteren er slået fra. Produktionen rapporterer `parliament_at: {mode: off}`.
2. Ejeren har bekræftet privat, ikke-kommerciel brug (1. december 2026). Ændres formålet, slås adapteren fra, og vilkårene vurderes igen.
3. Sæt `MONITOR_AT_MODE=live` under **Settings → Secrets and variables → Actions → Variables**. Valgfrit kan `MONITOR_AT_INTERVAL` (3–120 s, standard 4), `MONITOR_AT_MAX_REQUESTS` (standard 60) og `MONITOR_AT_MAX_ITEMS` (standard 40) sættes. Næste ordinære kørsel læser det aktuelle år for alle sager. Historikken for en sag hentes, når den oprettes som ny sag. For de tre eksisterende sager kan historikken hentes gradvist, ved at budgettet midlertidigt hæves (fx 400/300).
4. Sandsynlige fund gennemgås i den eksisterende relationsgennemgang.
5. For at standse sættes variablen til `off`. De gemte fakta bevares.

Der er ingen ændringer i produktionsdatabasen og ingen nye migrationer, konti eller betalte ressourcer.

## Verifikation

| Kontrol | Resultat |
|---|---|
| `python -m unittest discover -s tests` | 117 tests bestod lokalt (Python 3.13), heraf 19 nye i `tests/test_parlament_at.py`, 3 sprunget over som før |
| `tests/postgres` | Ikke kørt lokalt, fordi sessionens private mappe ikke kan bruges af `postgres`-brugeren. Kører i PR'ens CI (fase 4 og 5A). Produktionstesten kontrollerer nu også, at adapteren er slået fra som standard. |
| Web | `npx tsc --noEmit` og `npx eslint` på de ændrede filer uden fejl |
| Måling | `python -m scripts.monitor.at_audit --checkpoint <kopi> --cache <privat mappe> --rss-audit docs/data/phase-6c-feed-audit.json --wk-list "ST 11462/2023 INIT" … --output at-audit.json`. Adapterstatus `parsed`, 302 kald, 40 søgninger, 240 sagssider, ingen fejl. |

Testene bruger syntetiske data i den observerede JSON-struktur. De dækker:

- normalisering af numre, versioner, sprog og ophav
- kolonnekontrol af søgerækker
- LIMITE som mærkning uden adgangsstatus
- svag offentlig angivelse uden downloadlink
- mange-til-mange sagsrelationer
- mødedatoer uden møderelation
- arbejdsgruppe uden relation
- ordgrænser i frasematch
- omdirigering af versionssider
- robots-forbud, ulæselig robots.txt, HTTP 429 og fejl på en enkelt sagsside
- budget og udskydelse
- idempotent gentagen import
- ny revision som hændelse
- inkrementel plan
- WK-listeparser med fortsættelseslinjer, rækker uden emne og ufortolkede versioner

## Begrænsninger og åbne punkter

- **Brugsvilkår.** Vilkårene er ikke en open data-licens. Parlamentet kan forbyde brugen. Hvis projektet bliver kommercielt eller offentligt, skal vilkårene vurderes igen.
- **Historisk WK-dækning.** Før oktober 2025 kom WK-dokumenter kun med, når et østrigsk ministerium videresendte dem. For AI fandt databasen 25 WK-grunddokumenter, mens WK-listerne viser mindst 92 med kortformen i emnet.
- **Afhængighed af titlen.** Dokumenter uden sagsnummer på siden og uden titelfrase findes ikke, fx dagsordener. Sagsnummersøgningen findes, men ligger bag en robots-forbudt side.
- **Uofficiel kontrakt.** Søgningen er en dokumenteret filtersøgning, men kolonnelayoutet er ikke en garanteret kontrakt. Adapteren kontrollerer kolonnerne og fejler tydeligt ved ændringer.
- **Tidspunkt.** Tallene er et øjebliksbillede fra 1. december 2026 kl. 21.08–21.39 UTC.
