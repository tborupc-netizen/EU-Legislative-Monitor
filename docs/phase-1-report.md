# Fase 1 — Rådets behandling af EU-lovgivningssager

Den 29. november 2026 blev udbudsforordningens sagsnummer **2026/0265(COD)**, forslag **COM(2026) 590 final** og **CELEX 52026PC0590** bekræftet i officielle kilder. CELLAR knytter det initierende forslag og begge dokumentidentifikatorer til samme dossier. EU Law Tracker viser førstebehandling, stadie FR. AI-forordningen gav et selvstændigt kontrolforløb med 2021/0106(COD), COM(2021) 206 final, CELEX 52021PC0206 og afsluttet procedure, EOP. [Primærsag](https://law-tracker.europa.eu/procedure/2026_265?lang=en) · [Kontrolsag](https://law-tracker.europa.eu/procedure/2021_106?lang=en)

Prototypen kan samle og søge i versioner fra begge sager. Hovedprøven gav 33 grunddokumenter. En kørsel uden gemt register- og møde-HTML gav 25. De otte ekstra grunddokumenter viser den konkrete betydning af at kunne efterprøve registeret og de officielle mødesider. Daglig, automatisk registerdækning står fortsat åben.

## Beslutning pr. kilde

| Kilde | Beslutning | Faktisk afprøvet grundlag |
|---|---|---|
| Register | Betinget | Direkte HTTP gav fulde resultatsider for alle fem målrettede opslag. Parseren genfandt de viste poster og gemte også lukkede WK-versioner. Den generelle robotregel spærrer uovervåget HTML-indsamling. Daterede enkeltopslag kan indlæses lokalt. |
| Dokument-RSS | Anvend til løbende observation | LD gav 500 poster, heraf 341 med eksplicit adgangsbegrænsning. LPD gav 500 PDF-links. Ingen relevante dokumenter fra disse vinduer kom med i primærsagens import. |
| Møde- og presse-RSS | Anvend til varsling | Arbejdsgruppe-, Coreper- og ministerfeeds gav hver 50 poster. Pressefeedet gav 20. Sagen var nævnt i ministerfeedets beskrivelse af 3. december. Relevante organer alene giver mulige møder. |
| Law Tracker JSON | Anvend med identitetskontrol | To sagsforløb, stadier, ansvarlige institutioner og versionerede dokumentlinks. Kontrol af hvert hændelsesanker beskytter mod observerede fremmede sager i et ellers korrekt svar. |
| Mødekalender og mødesider | Betinget | Kalender og seks mødesider gav datoer, organer, konkrete mødenumre, dagsordenspunkter eller dokumenthenvisninger. Nogle henvisninger åbner kun et bredt nummeropslag. Samme HTML-begrænsning som registeret. |
| EUR-Lex HTML | Supplerende | Begge CELEX-opslag leverede læselige svar i mindst ét forsøg. HTTP 202 forekom også. Disse svar udløste kildefejl. |
| CELLAR og Law Tracker XML | Anvend CELLAR til sagsafstemning | Bekræftede identifikatorer, versioner, sproglige metadata, begivenheder og relationer til ændrede retsakter. XML-træet viste yderligere interne identifikatorer. Direkte RDF-opslag på to af disse gav 404. |

De konkrete HTTP-adresser, statuskoder, afprøvede identifikatortyper og adgangsvilkår fremgår af kildeoversigten. [Datakilder](data-sources.md)

## Målt datadækning

| Størrelse | Udbudsforordningen | AI-forordningen |
|---|---:|---:|
| Grunddokumenter, alle institutioner | 33 | 42 |
| Heraf grunddokumenter fra Rådet | 28 | 38 |
| Dokumentversioner, alle institutioner | 51 | 55 |
| Heraf versioner fra Rådet | 46 | 51 |
| Offentlige / delvis offentlige / ikke-offentlige / uafklarede versioner | 25 / 0 / 13 / 13 | 28 / 0 / 2 / 25 |
| Grunddokumenter med mindst én offentlig / ikke-offentlig version | 13 / 8 | 23 / 2 |
| Katalogiserede sprogudgaver DA / EN | 27 / 38 | 16 / 49 |
| Direkte offentlige PDF-links DA / EN | 3 / 25 | 6 / 28 |
| Kommende / afholdte møder i udvalget | 42 / 2 | Mødestikprøve fravalgt |
| Sagens møder, bekræftede / sandsynlige / mulige | 1 / 2 / 41 | Ikke målt |
| Grunddokumenter med en bekræftet møderelation | 2 | Ikke målt |
| Grunddokumenter med kun sandsynlig møderelation | 4 | Ikke målt |
| Grunddokumenter uden registreret møderelation | 27 | 42 i det afgrænsede datasæt |

Version og sprog tælles hver for sig. Et grunddokument kan have både offentlige og ikke-offentlige versioner. DA/EN omfatter også sprogmetadata i CELLAR. En offentlig fil tælles kun under PDF-links, når kilden har vist den konkrete adresse. De 51 sagsrelationer til versioner på udbudssagen omfatter 43 bekræftede og otte sandsynlige. Sagsnumre, dokumenttitler og kildebelæg indgår i afgrænsningen. Der er ingen dokumenteret total for samtlige relevante rådsdokumenter.

| Kilde til dokumentmetadata | Udbud, grunddokumenter / versioner | AI, grunddokumenter / versioner |
|---|---:|---:|
| Register | 19 / 37 | 25 / 31 |
| Law Tracker JSON | 25 / 32 | 11 / 14 |
| CELLAR | 25 / 32 | 21 / 33 |
| Mødesider | 2 / 2 | Ikke målt |
| Dokument-RSS | 0 / 0 | Ikke målt |

De syv grunddokumenter, som kun blev fundet i registeret på udbudssagen, var CM 4828, ST 15211, ST 15694, WK 15018, WK 15445, WK 16163 og WK 18045, alle fra 2026. Dagsordenen CM 4853/2026 blev kun fundet på en mødeside. `coverage` returnerer også listen over kildeunikke grunddokumenter for en anden indsamling. Summerne pr. kilde overlapper.

**Kontrol mod registeret.** Alle 28 poster i udbudssagens sagsnummersøgning blev genfundet, herunder de ni lukkede versioner og alle otte poster på side 2. Titelsøgningen gav 43 versioner, hvoraf 29 blev medtaget. Ved nummeropslag på 12969/26 blev tre WK-versioner med samme nummer som seks relevante ST-versioner sorteret fra. Den sekundære AI-kontrol var bevidst begrænset til første side af to søgninger. Sagsnummeret viste 70 træffere og titlen viste 216. Importen læste 20 fra hver og registrerede begge søgninger som delvise. [Optællinger og konkrete eksempler](data-sources.md) · [De enkelte resultatsider](../examples/council-lookups.json)

## Hvad møderelationerne viser

Ministermøde nr. 4217 den 3. december var det eneste møde i udvalget med et bekræftet dagsordenspunkt om udbudsforordningen. Mødesiden knyttede ST 12969/2026 INIT og CM 4853/2026 REV 1 direkte til mødet. De to afholdte møder, Coreper I den 18. november og arbejdsgruppen den 20. november, havde sagsrelevante papirer og nummerhenvisninger til dagsordener. Her er versionskoblingerne sandsynlige. En rå mødedato i registeret opretter ingen møderelation. [Ministermødet](https://www.consilium.europa.eu/en/meetings/compet/2026/12/03/)

De 41 mulige møder omfatter abonnementsudvalgets arbejdsgrupper, Coreper og ministerråd med uafklaret dagsorden. RSS-kandidater for organer er begrænset til 100 dage på hver side af indsamlingstidspunktet. Tidslinjehændelser uden entydig mødeidentitet opbevares særskilt. På udbudssagen gav sammenstillingen 13 forskellige hændelsesankre mod 12 JSON-hændelser. En forskel mellem vist dato og kildeanker står åben for afstemning. En registerhenvisning uden version bevares med nummer, titel og URL.

## PDF, søgning og lager

Følgende fire offentlige PDF'er blev hentet med HTTP 200 og sendt til Poppler. Hver lagret tekstside beholder sit versionsnummer, sprog og oprindelige sidetal.

| Dokument | Sprog | PDF-byte modtaget | Sider | Udtrukne UTF-8-byte |
|---|---|---:|---:|---:|
| ST 12969/2026 ADD 4 | DA | 438.886 | 7 | 19.072 |
| ST 12969/2026 ADD 4 | EN | 439.279 | 6 | 17.370 |
| CM 4835/2026 REV 1 | EN | 203.611 | 2 | 2.216 |
| CM 4835/2026 REV 2 | EN | 204.946 | 2 | 2.336 |

De 17 sider fyldte 40.994 byte i UTF-8. De fire PDF-overførsler udgjorde i alt 1.286.722 byte. SQLite-filen for hovedprøven fyldte 1.142.784 byte efter to importer, inklusive metadata, belæg, kørselslog og sider. FTS5-indekset bygges til den lokale søgning. Målingen giver endnu ikke grundlag for et driftsbudget pr. år.

Frasen »offentlige udbud« gav fuldteksttræffere på side 1–6 i det danske tillæg og træffere i metadata. »provisional agenda« gav side 1 i både REV 1 og REV 2 af CM 4835/2026. En læser kan gentage PDF-testen direkte fra et rent checkout. Det begrænsede eksempel indeholder fem versioner under tre grunddokumenter, med en lukket post, konkrete mødebelæg og højst 180 tegn fra første læselige side pr. indekseret udgave. [Kørselsvejledning](../README.md) · [JSON-eksempel](../examples/phase-1.json)

## Verifikation og åbne spørgsmål

| Verifikationsform | Resultat |
|---|---|
| Faktiske kilder | Direkte HTML-opslag i register og kalender, seks mødesider, seks feeds, to procedurer i Law Tracker og CELLAR, EUR-Lex samt fire offentlige PDF'er. Kildesvar med HTTP 202, 404 og den brede SPARQL-prøves timeout er registreret særskilt. |
| Gentagen import af faktiske data | Hovedprøvens baseline kl. 22.38 og gentagelsen kl. 22.39 dansk tid gav begge 33 grunddokumenter, 51 versioner og nul ændringshændelser. EUR-Lex svarede først 202 og derefter 200. Den supplerende kilde bekræftede den eksisterende sagsidentitet. |
| Automatiske offline-tests | 22 tests bestod i et rent Python-miljø. Den tidligere prototypes assertions bestod også. De nye tests afprøver bl.a. normalisering, søgesider, adgangsstatus, LIMITE, dokumenter med flere eller ingen møder, flere sager, læsning af ældre revision, afviste URL'er, tabte kilder og transaktionsrollback. |
| Syntetiske ændringer | To konstruerede importer afprøvede ny hovedpost, revision, tillæg, rettelse, sprog, ændret offentlighed, nyt møde, flytning, aflysning og en ny dokumentrelation. En identisk gentagelse gav ingen yderligere hændelser. Ægte statusskift, flytninger og aflysninger blev ikke observeret i målevinduet. |
| Delvis eller blokeret adgang | Uovervåget register-HTML er spærret af den aktuelle robotregel. EUR-Lex HTML er ustabilt. Dossieropslag på intconsil gav ingen træffere. De to konkrete indlejrede intproc-aliaser kunne læses i XML, men ikke opløses i de afprøvede opslag. |
| Uafklaret | Faktisk opdateringsfrekvens over flere hverdage, dækningsgrad for dokumenter uden sagsnummer, udtømmende mødeliste og andel af scannede PDF'er. En manglende tekstside registreres i indekset. OCR kræver en særskilt vurdering. |

Verifikationen brugte Python 3.12.14, lxml 6.1.1 og Poppler 25.03.0. De reproducerbare kommandoer til begge indsamlinger, PDF-prøven og de automatiske tests står i projektets README. Adapters, normalisering, SQLite-import og søgning har separate moduler. Et nedbrud under en import ruller faktarækker og tilhørende ændringshændelser tilbage i samme transaktion. [CLI og kode](../scripts/monitor/) · [Tests](../tests/test_monitor.py) · [Kommandoer](../README.md)

## Anbefaling til fase 2

Kør først en afgrænset måleperiode over ti hverdage med begge sager. Mål GUID-overlap, nye versioner, ændret adgang og andelen af sagsfund med direkte mødebelæg. Brug en daglig sagsafstemning i Law Tracker og CELLAR, og sammenhold med daterede registeropslag inklusive lukkede poster. Ved manglende feedoverlap skal et hul fremgå som uafklaret, indtil sagsafstemningen er udført.

Afklar samtidig en tilladt maskinel adgang til historiske registeropslag med Rådet. Indtil da kan en næste lokal sagsvisning vise verificerede kilder, sidste vellykkede opslag og sandsynlige relationer hver for sig. Prioritér gennemgang af de titelbaserede fund og af de fire sandsynligt mødetilknyttede grunddokumenter, før ændringer bruges til daglige notifikationer.
