# Accepttest – dokumentdækning (fase 6E/7A)

Accepttesten måler, hvor mange af de dokumenter, der vides at høre til fem kontrolsager, appen faktisk finder, og hvor sikkert den knytter dem til sagen. Den sammenligner tre niveauer på samme frosne datagrundlag. Vækst i antal fundne dokumenter er ikke dækning; dækning måles kun mod uafhængige, daterede referencelister. [Hovedrapport](phase-6e-report.md) · [Møder](meeting-consolidation-acceptance.md) · [Kildeobservationer](data-sources.md) · [Måleværktøj](../scripts/monitor/acceptance.py)

## Resultat

| | Resultat |
|---|---|
| Genfinding af uafhængige referencer (grunddokument) | Udbud 18 af 20 referenceposter (manglende: CM 4853/2026 og dens REV 1), AI 175/175, told 2/2, Data Act 126/126. ECF har ingen uafhængig referenceliste og kan ikke måles. |
| Genfinding uden WK-listerne (kilder, 6E ikke selv læser) | Udbud 18/20, AI 11/11, told 2/2, Data Act 1/1. Det er det bedste mål for uafhængig dækning; grundlaget er lille for told og Data Act. |
| Præcision (manuel gennemgang af 6E's nye fund) | Bekræftet: 115 af 116 relevante, 1 usikker. Sandsynlig: 66 relevante, 30 usikre (alle versioner af Coreper- og rådsdagsordener), 0 forkerte. Mulig: 5 relevante, 7 beslægtede, men ikke sagsdokumenter. |
| Afviste sider fra Østrigs EU-database | 110 af 111 med rette afvist, 1 overset (et formandskabs-»flash« fra sagens arbejdsgruppemøde). |
| Opgavens regressionsdokumenter (11.4) | 10 af 11 fundet (6 bekræftet, 4 sandsynlige). CM 4853/2026 findes kun på Rådets mødeside, som robots-reglerne og en browserkontrol udelukker. |
| 6D's 92 AI-kandidater fra WK-listerne | Alle 92 fundet: 90 sandsynlige, 2 bekræftede (6D: 17 mulige, 2 bekræftede, 0 i produktionen). |
| Fuldstændig dækning | **Kan ikke påvises.** Rådets register er ikke tilgængeligt på tilladte vilkår, LIMITE-mærkede WK-lister hentes ikke, og titelregler overser dokumenter uden sagsnummer eller kendt titel. |

Væksten i antal dokumenter er ikke dækning: AI-sagen gik fra 21 til 258 grunddokumenter, men det siger kun noget om dækning målt mod referencerne ovenfor.

## 1. Kontrolsager

| Sag | Kort navn | Status | Hvorfor valgt |
|---|---|---|---|
| 2026/0265(COD), COM(2026) 590 | Udbud | Aktiv, i arbejdsgruppen | Eksisterende kontrolsag (hovedsag) |
| 2021/0106(COD), COM(2021) 206 | AI-forordningen | Vedtaget 2024 | Eksisterende kontrolsag med lang historik og mange WK-dokumenter |
| 2023/0156(COD), COM(2023) 258 | Toldreform | Aktiv, trilog | Eksisterende kontrolsag |
| 2025/0555(COD) | Den Europæiske Konkurrenceevnefond (ECF) | Aktiv, Ad hoc-gruppen om den flerårige finansielle ramme | Ny aktiv sag uden kendt CELEX/COM i kilderne |
| 2022/0047(COD), COM(2022) 68 | Dataforordningen (Data Act) | Vedtaget 2023 (afsluttet) | Ny ældre sag; Rådets telekomlister giver en uafhængig reference |

De to nye sager blev tilføjet gennem den almindelige brugerflade-funktion (`monitor_follow_or_request` som en almindelig bruger), gik gennem anmodningskøen (»afventer« → »indsamler«) og blev indsamlet uden nogen sagsspecifik kode, søgeord eller dokumentnumre.

## 2. Metode

**Samme datagrundlag.** Alle tre niveauer måles på det samme frosne grundlag:

| Niveau | Hvad |
|---|---|
| Produktion | Det frosne produktionscheckpoint fra 1. december 2026 kl. 11.28 UTC (workflowkørsel 46636730163). De to nye sager findes ikke her. |
| Fase 6C+6D | Det frosne checkpoint + fase 6D's Østrig-adapter (hentet fra `main` før fasen, commit `d22bdd2`) med samme cachede svar fra Østrigs EU-database + fase 6C's RSS-matchning på samme RSS-snapshot (43 feeds, 2. december kl. 12.37 UTC). |
| Fase 6E | Det frosne checkpoint gendannet i en lokal Supabase-database og kørt gennem den almindelige produktionskørsel (`scripts.backend.production.run`) med 6E-koden, til historikken var afsluttet, WK-listerne for sagernes arbejdsgrupper var læst og listesøgningen havde dækket alle år, dog mindst 7 kørsler. Svarene fra Østrigs EU-database kom fra samme cache som niveau 2. |

**Referencelister.** Referencerne blev fastlåst, før 6E-resultatet blev målt, og er uafhængige af 6E's beslutningsregler:

| Liste | Fastlåst | Indhold |
|---|---|---|
| [`phase-6e-references.json`](data/phase-6e-references.json) | 2. december 2026 kl. 12.40 UTC | Rådets officielle WK-lister for telekom- og toldgrupperne, gennemgået med en angivet regel (rækkens egen celle nævner akten ved officiel korttitel; »Trade and Technology Council« udelukkes), Legislative Observatory, tidligere daterede fund (registeret 29. november, Rådets mødeside, EU Law Tracker, CELLAR fase 1B) og opgavens regressionsdokumenter |
| [`phase-6e-cited-references.json`](data/phase-6e-cited-references.json) | Efter 6E-kørslen | Rådsdokumenter citeret i den offentlige tekst af dokumenter, der var *bekræftet allerede i produktionscheckpointet*. Teksten blev udtrukket under 6E-kørslen (produktionscheckpointet havde kun forslagenes tekst). Citater er ikke relevansvurderet og rapporteres for sig. |

**Afhængighed.** WK-listerne er både referencekilde og (i fase 6E) indsamlingskilde. Kun gennemgangsreglen er uafhængig. Genfinding rapporteres derfor særskilt for referencer fra WK-lister og fra andre kilder.

**Genfinding (recall).** For hver reference: findes grunddokumentet, findes den eksakte version (når referencen har en version), og med hvilken sikkerhedsgrad. Opgjort pr. sag, serie, sikkerhedsgrad og periode (før/efter oktober 2025; ifølge fase 6D får Østrigs EU-database først fra oktober 2025 den fulde strøm af WK-dokumenter, før da kun dem, et østrigsk ministerium videresendte).

**Præcision.** Et seedet, lagdelt udsnit (højst 25 pr. sag og sikkerhedsgrad) af dokumenter, som 6E fandt, men produktionen ikke havde, blev gennemgået manuelt ud fra titel, belæg og kilde. Derudover et udsnit af sider, som 6E vurderede irrelevante, og WK-listerækker, der nævner akten, men ikke blev knyttet til sagen. [Udsnit og vurdering](data/phase-6e-precision-review.json)

**Kørsel.** Den første fulde accept-indsamling (2. december ca. kl. 14.03–14.33 UTC, 7 kørsler) blev brugt til præcisionsgennemgangen, som afslørede tre fejl i reglerne for links (se [hovedrapporten](phase-6e-report.md), afsnit 3). Efter rettelsen blev det frosne checkpoint indsamlet igen (kl. 14.40–14.56, 7 kørsler). For ikke at hente de samme offentlige WK-lister igen blev den første indsamlings udtrukne listerækker og søgetilstand genbrugt (samme parserversion); alle sagstilknytninger, Østrig-vurderinger og PDF-tekster blev beregnet på ny. Slutcheckpointet (sha256 `1673f196…`) er grundlaget for alle tal nedenfor. Østrigs EU-database leverede 1.073 unikke svar, alle hentet live 2. december med mindst 4 sekunders mellemrum og derefter læst fra en privat cache. 275 offentlige WK-lister er læst med den endelige parser.

## 3. Antal fundne dokumenter

Grunddokumenter / versioner. Vækst er ikke dækning.

| Sag | Produktion | Fase 6C+6D | Fase 6E |
|---|---:|---:|---:|
| Udbud 2026/0265(COD) | 25 / 32 | 33 / 52 | 34 / 54 |
| AI 2021/0106(COD) | 21 / 33 | 77 / 102 | 258 / 307 |
| Told 2023/0156(COD) | 74 / 103 | 120 / 168 | 132 / 188 |
| ECF 2025/0555(COD) | – | 104 / 120 | 195 / 251 |
| Data Act 2022/0047(COD) | – | 34 / 39 | 186 / 207 |

De to nye sager findes ikke i produktionscheckpointet. På niveau 6C+6D har de kun Østrigs database og RSS (Law Tracker og CELLAR er ikke kørt for dem på det niveau), så de tal er ikke sammenlignelige med 6E.

### Opgavens målepunkter (fase 6E, i parentes produktion)

| Målepunkt | Udbud | AI | Told | ECF | Data Act |
|---|---|---|---|---|---|
| Grunddokumenter efter serie | WK 17, CM 7, ST 5, SWD 3, COM 1, SEC 1 | WK 164, ST 55, CM 32, COM 2, SWD 2, andre 3 | ST 66, CM 35, WK 25, COM 2, SWD 2, andre 2 | WK 78, ST 70, CM 42, COM 2, SWD 2, SEC 1 | WK 124, ST 35, CM 21, andre 6 |
| Versionstyper | INIT 28, REV 8, ADD 6, REV+ADD 6, FINAL 4, COR 1, øvrige 1 | INIT 253, REV 30, ADD 10, COR 6, øvrige 8 | INIT 124, REV 30, ADD 11, REV+COR 5, REV+ADD 5, øvrige 13 | INIT 189, REV 34, ADD 10, REV+COR 5, øvrige 13 | INIT 181, REV 18, ADD 4, øvrige 4 |
| Offentlighed (offentlig / ukendt / ikke offentlig) | 39 / 13 / 2 (8 / 24 / 0) | 84 / 223 / 0 (24 / 9 / 0) | 113 / 75 / 0 (15 / 88 / 0) | 154 / 97 / 0 | 57 / 150 / 0 |
| LIMITE-mærkede versioner | 29 (0) | 74 (0) | 73 (0) | 99 | 34 |
| Versioner med DA / EN fuldtekst | 7 / 30 (1 / 0) | 15 / 29 (3 / 4) | 27 / 21 (4 / 4) | 27 / 25 | 8 / 13 |
| Tekstsider DA / EN | 591 / 1.299 | 1.693 / 2.031 | 1.687 / 766 | 588 / 1.015 | 792 / 976 |
| Bekræftet / sandsynlig / mulig | 48 / 6 / 0 (32 / 0 / 0) | 124 / 176 / 7 (33 / 0 / 0) | 172 / 15 / 1 (103 / 0 / 0) | 207 / 40 / 4 | 79 / 128 / 0 |
| Versioner med / uden mødetilknytning | 34 / 20 (27 / 5) | 89 / 218 (2 / 31) | 136 / 52 (86 / 17) | 164 / 87 | 56 / 151 |
| Versioner pr. kilde | Østrig 51, CELLAR 32, Law Tracker 32, RSS 34 | WK-lister 170, Østrig 151, CELLAR 33, Law Tracker 14, RSS 5 | Østrig 138, CELLAR 103, Law Tracker 87, RSS 55 | CELLAR 160, Law Tracker 157, Østrig 166, RSS 95 | WK-lister 125, Østrig 89, CELLAR 17, Law Tracker 1 |
| Kun én kilde | Østrig 9, RSS 2 | WK-lister 146, Østrig 102, RSS 2 | Østrig 65, RSS 13 | Østrig 51, RSS 26 | WK-lister 116, Østrig 65, CELLAR 2 |
| Historisk Østrig-kø | afsluttet, 0 åbne | afsluttet, 0 åbne | afsluttet, 0 åbne | afsluttet, 0 åbne | afsluttet, 0 åbne |

»Ukendt« offentlighed er fortrinsvis WK-dokumenter, som kun kendes fra lister eller Østrigs database. LIMITE er en mærkning, ikke en offentlighedsstatus, og vises separat. Fuldtekst findes kun for offentlige DA/EN-filer; efterslæbet behandles med 24 filer pr. kørsel (afsnit 7).

## 4. Genfinding af referencer

Referenceposter er enten et grunddokument eller en eksakt version. [Alle poster](data/phase-6e-reference-recall.csv) · [Sammenligning](data/phase-6e-comparison.json)

| Sag | Referenceposter | Produktion | 6C+6D | 6E | 6E, eksakt version | 6E, sikkerhedsgrad |
|---|---|---:|---:|---:|---:|---|
| Udbud | 20 (alle fra andre kilder end WK-lister) | 10 | 18 | 18 | 12 af 13 | 14 bekræftet, 4 sandsynlig |
| AI | 175 (164 WK-liste, 11 andre) | 10 | 33 | 175 | 164 af 164 | 13 bekræftet, 162 sandsynlig |
| Told | 2 (Legislative Observatory) | 0 | 2 | 2 | 1 af 1 | 2 bekræftet |
| ECF | 0 | – | – | – | – | Kan ikke måles |
| Data Act | 126 (125 WK-liste, 1 Legislative Observatory) | 0 | 2 | 126 | 125 af 125 | 1 bekræftet, 125 sandsynlig |

**Uden WK-listerne** (kilder, som 6E ikke selv indsamler på den måde): udbud 18 af 20, AI 11 af 11, told 2 af 2, Data Act 1 af 1. Alle WK-listereferencer stammer fra før oktober 2025. Fase 6D's Østrig-adapter fandt kun 22 af AI's 164 og 1 af Data Acts 125, fordi databasen før oktober 2025 kun fik WK-dokumenter, et østrigsk ministerium videresendte. 6E finder dem via Rådets offentlige WK-lister.

**Citerede dokumenter** (særskilt liste, ikke relevansvurderet): AI 2 af 2, udbud 1 af 1, told 5 af 9. De fire manglende toldcitater (ST 5981/2026, ST 6507/2026, ST 6985/2026, ST 15005/2025) står i Coreper-oversigter over mange sager (ST 7127/2026 REV 1, ST 8153/2026 REV 1) eller er et WCO-dokument og er ikke sagsdokumenter.

## 5. Præcision

Udsnittet er seedet og lagdelt; populationen er alle relationer, som 6E fandt, og produktionen ikke havde. [Udsnit med begrundelse pr. dokument](data/phase-6e-precision-review.json)

| Sag | Bekræftet (udsnit af population) | Sandsynlig | Mulig | Afviste Østrig-sider |
|---|---|---|---|---|
| Udbud | 16 af 16: 16 relevante | 6 af 6: 4 relevante, 2 usikre | 0 | 11 af 11: 10 korrekt afvist, 1 overset |
| AI | 25 af 91: 25 relevante | 25 af 176: 25 relevante | 7 af 7: 4 relevante, 3 beslægtede | 25 af 61: 25 korrekt afvist |
| Told | 25 af 69: 25 relevante | 15 af 15: 3 relevante, 12 usikre | 1 af 1: 1 relevant | 25 af 58: 25 korrekt afvist |
| ECF | 25 af 207: 24 relevante, 1 usikker | 25 af 40: 9 relevante, 16 usikre | 4 af 4: 4 beslægtede | 25 af 65: 25 korrekt afvist |
| Data Act | 25 af 79: 25 relevante | 25 af 128: 25 relevante | 0 | 25 af 87: 25 korrekt afvist |

- **Usikre sandsynlige** er alle versioner af Coreper- og rådsdagsordener, som RSS-reglen fra fase 6C knytter til sagen, fordi en anden version af samme dagsorden er belagt for sagen. Sagen kan være tilføjet eller fjernet mellem versioner; det er ikke efterprøvet dokument for dokument.
- **Usikker bekræftet:** ST 11765/2025 (forslaget om Horisont Europa), som Østrigs database og RSS knytter til ECF-proceduren; de to forslag er en pakke.
- **Beslægtede mulige:** Kommissionens meddelelser (AI-tilgangen, konkurrenceevnekompasset) og dokumenter om Horisont Europa. De vises kun, når brugeren slår mulige relationer til.
- **Før rettelsen** gav den første indsamling 92 mulige relationer. I udsnittet var de fleste andre punkter fra samme arbejdsgruppe (WCO-holdninger, digitale partnerskaber, formandskabsprogrammer). Rettelsen fjernede 80 af dem; bekræftede og sandsynlige relationer var uændrede (630 og 365 → 364).
- **Oversete:** WK 17255/2026 (formandskabets flash fra arbejdsgruppens møde om sagen 11. november; kun sessionsbelæg) og uden for udsnittet WK 6130/2021 (»Proposal for a Regulation on Artificial Intelligence – Impact Assessment«; titlen bruger hverken korttitlen eller sagens titelfrase). Begge kræver belæg, som reglerne bevidst ikke godtager alene.
- **WK-listerækker, der nævner akten, men ikke er knyttet:** 0 for AI og 0 for Data Act.

## 6. Regressionsdokumenter og 6D's AI-kandidater

[Klassifikation pr. dokument og niveau](data/phase-6e-regression-classification.json)

| Dokument | Produktion | 6C+6D | 6E | Kilder i 6E | Bemærkning |
|---|---|---|---|---|---|
| CM 4828/2026 | – | bekræftet | bekræftet | Østrig, RSS | Offentlig |
| ST 15211/2026 | – | bekræftet | bekræftet | Østrig, RSS | Offentlig |
| ST 15694/2026 | – | bekræftet | bekræftet | Østrig, RSS | Offentlig |
| WK 15018/2026 | – | mulig | sandsynlig | Østrig | LIMITE, adgang ukendt, 1 møde |
| WK 15445/2026 | – | mulig | sandsynlig | Østrig | LIMITE, adgang ukendt, 1 møde |
| WK 16163/2026 | – | bekræftet | bekræftet | Østrig, RSS | LIMITE-mærket, men offentlig ifølge RSS |
| WK 18045/2026 INIT | – | sandsynlig | sandsynlig | Østrig | LIMITE, 2 møder |
| WK 18045/2026 ADD 1 | – | sandsynlig | sandsynlig | Østrig | LIMITE |
| WK 16561/2026 REV 1 | – | – | bekræftet | Østrig | LIMITE; fundet via sessionssøgning (WFP_031) |
| CM 4835/2026 REV 1 | – | sandsynlig | bekræftet | Østrig, RSS | Offentlig |
| CM 4853/2026 (+ REV 1) | – | – | – | – | Kun på Rådets mødeside; se mangellisten |

De 92 AI-kandidater, som fase 6D fandt i WK-listerne: produktionen havde 0, 6C+6D 17 mulige og 2 bekræftede, 6E alle 92 (90 sandsynlige, 2 bekræftede). WK-listernes emne bruger kun korttitlen »Artificial Intelligence Act«, som giver *sandsynlig*; den automatiske accept er ikke hævet for at forbedre målingen.

## 7. Mangellister pr. sag

| Sag | Kendt mangel | Årsag | Kan løses i fasen? |
|---|---|---|---|
| Alle | Dokumenter, som kun Rådets register kender | Registerets robots-regler og browserkontrol; adapteren er deaktiveret | Nej, kræver adgang på tilladte vilkår |
| Alle | WK-dokumenter fra LIMITE-mærkede lister (24 lister registreret, ikke hentet) | Listerne er ikke offentlige | Nej |
| Alle | Dokumenter i Østrigs sessionslister for sessioner, hvor sagen ikke vides behandlet (»tilbageholdt«: udbud 20, AI 259, told 37, ECF 13, Data Act 241) | Sessionen alene er ikke belæg; rækkerne genåbnes, hvis et sagsdokument senere nævner sessionen | Nej, bevidst afgrænsning |
| Udbud | CM 4853/2026 og REV 1 (dagsorden for Konkurrenceevnerådet 3. december) | Kun linket fra Rådets mødeside; `robots.txt` og mødesiden svarede 2. december HTTP 403 »Browser check« | Nej |
| Udbud | WK 17255/2026 (flash fra mødet 11. november) | Kun sessionsbelæg | Nej uden at genindføre en regel med lav præcision |
| Udbud | 2 offentlige filer uden tekst | PDF-efterslæb (24 pr. kørsel) | Ja, i de næste kørsler |
| AI | WK 6130/2021 (præsentation af konsekvensanalysen) | Titlen bruger ikke korttitel eller titelfrase | Kun med et brugerdefineret søgeord for sagen |
| Told | 68 offentlige DA/EN-filer uden tekst | PDF-efterslæb | Ja, i de næste kørsler |
| Told | Ingen WK-lister efter forslaget | Toldgruppens lister fra 2024–2025 er LIMITE-mærkede | Nej |
| ECF | Ingen uafhængig referenceliste | Legislative Observatory og offentlige WK-lister har intet for sagen | Nej; dækningen kan ikke måles |
| ECF | 99 offentlige DA/EN-filer uden tekst | PDF-efterslæb | Ja, i de næste kørsler |
| Data Act | Mødetilknytning for 151 af 207 versioner mangler | WK-listerne giver dato og emne, ikke møde | Delvis; kræver mødedatoer i kilderne |
| Udbud, AI, told, ECF | Én offentlig fil hver med teknisk fejl (fx HTTP 404 for WK 14963/2026 COR 1) | Kilden | Nej; forsøges igen |

## 8. Begrænsninger

- Referencelisterne er små for told (2) og udbud (20) og findes ikke for ECF. AI og Data Act er målt mod mange referencer, men overvejende fra WK-lister, som 6E også selv læser.
- Præcisionen er vurderet ud fra titel, belæg og kilde, ikke ud fra dokumenternes indhold (de fleste er LIMITE eller uden offentlig tekst).
- Svarene fra Østrigs EU-database er et øjebliksbillede fra 2. december; niveau 6C+6D og 6E brugte samme svar.
- Den automatiske indsamling er kørt lokalt mod en midlertidig database. Den er ikke kørt i produktion (se hovedrapportens afsnit 9).
