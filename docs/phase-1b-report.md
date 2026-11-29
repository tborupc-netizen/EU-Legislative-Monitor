# Fase 1B – datakvalitet og måleperiode

Den 29. november 2026 gav den automatiske historiske undersøgelse **74 grunddokumenter, 103 versioner og 39 bekræftede mødehændelser** for toldreformen. Tre lokale observationer samme søndag afprøvede indsamling, genstart og genbrug af indeks. Måleperioden har dermed **0 observerede hverdage** i dette forsøg. Først efter ti forskellige danske hverdage kan rapporterne belyse feedudskiftningen over den ønskede periode. [Maskinlæsbar sammenligning med versionslister og mødebelæg](../examples/phase-1b-measurement.json) · [Driftsvejledning](../README.md#daglig-måling-af-tre-sager)

## Faktiske observationer for de tre sager

Tallene er det kumulative resultat kl. 23.28 dansk tid. En grundnøgle består af institution, serie, nummer og år. En sprogudgave er en kombination af version og sprog. Et møde tælles som en registrering med et kilde-id. Kilderne giver ikke altid et fysisk mødenummer. Alle sagens dokumenter indgår, også når de kun optræder i proceduren eller har uafklaret adgang.

| Målepunkt | Udbud 2026/0265(COD) | AI 2021/0106(COD) | Told 2023/0156(COD) |
|---|---:|---:|---:|
| Unikke grunddokumenter / versioner | 25 / 32 | 21 / 33 | 74 / 103 |
| Versioner med offentlig / delvis / ikke-offentlig / uafklaret adgang | 8 / 0 / 0 / 24 | 24 / 0 / 0 / 9 | 15 / 0 / 0 / 88 |
| Observerede sprogudgaver DA / EN | 28 / 28 | 17 / 30 | 90 / 93 |
| DA / EN med kildebelagt publiceret PDF-link | 4 / 8 | 11 / 24 | 9 / 13 |
| Procedurehændelser med særskilt anker | 13 | 36 | 79 |
| Møderegistreringer før måledato / på eller efter måledato | 9 / 44 | 1 / 0 | 42 / 21 |
| Bekræftet / sandsynlig / mulig sagsbehandling | 11 / 1 / 41 | 1 / 0 / 0 | 39 / 0 / 24 |
| Grunddokumenter / versioner uden mødetilknytning | 5 / 5 | 20 / 31 | 11 / 17 |
| Versioner med indekseret tekst | 1 | 23 | 13 |
| Sider med tekst DA / EN | 285 / 274 | 1.666 / 1.883 | 716 / 1.000 |
| Behandlede fysiske sider DA / EN, inklusive tomme | 285 / 274 | 1.666 / 1.890 | 716 / 1.020 |
| UTF-8-byte sidetekst tilskrevet sagen | 1.643.998 | 7.187.937 | 5.269.733 |

En post i CELLARs offentlige katalog med en konkret PDF-fil er et publiceringsbelæg. Den faktiske download kan stadig fejle. I sidste kørsel havde henholdsvis 10, 2 og 4 filer en teknisk downloadfejl. Antallet af fildele kan overstige antallet af sprogudgaver. Forslagets hoveddel og bilag kan eksempelvis begge starte på side 1. Databasens faktiske fælles størrelse var 22.585.344 byte. Fordelingen af tekstbyte ovenfor omfatter kun sideteksten. Overlappende sager kan dele samme lagrede fil.

### Kilder og dokumenter med én kilde

| Kilde | Udbud, grunddok. / versioner | AI, grunddok. / versioner | Told, grunddok. / versioner |
|---|---:|---:|---:|
| EU Law Tracker, JSON og undersøgt XML samlet | 25 / 32 | 11 / 14 | 74 / 103 |
| CELLAR, dossier-/hændelsesrelationer og initierende forslag | 25 / 32 | 21 / 33 | 74 / 103 |
| Supplerende direkte råds-PDF angivet i opgaven | 0 / 0 | 0 / 0 | 1 / 1 |
| Rådets to dokumentfeeds i de observerede vinduer, sagsrelevante | 0 / 0 | 0 / 0 | 0 / 0 |
| Kun én kildefamilie | 0 / 0 | 10 / 19, alle i CELLAR | 0 / 0 |

De ti AI-grunddokumenter, der alene fandtes i CELLAR i prøven, var ST 8115, 9661, 9797, 11205, 11217 og 12778 fra 2021, ST 8364 og 15698 fra 2022 samt ST 7536 og 10199 fra 2024. Der var også enkeltkildeversioner af et grunddokument med flere kilder. For toldreformen indeholdt JSON alene 87 versioner. XML-eksporten gav belæg for 103. Law Tracker og CELLAR kan bygge på samme EU-metadata, så overlappet er ikke en uafhængig fuldstændighedskontrol. [Identifikatorer pr. kilde og version](../examples/phase-1b-measurement.json)

**Dateret manuel kontrol.** På en særskilt kopi blev fase 1-registeropslagene fra 29. november genlæst fra lokale HTML-filer. Udbud nåede 32 grunddokumenter og 50 versioner efter registertilføjelsen, heraf 25 offentlige, 13 ikke-offentlige og 12 uafklarede. For AI gav de tilgængelige førstesider 42 grunddokumenter og 55 versioner, heraf 44 offentlige, 2 ikke-offentlige og 9 uafklarede. De næste AI-resultatsider var ikke gemt. Disse tal omfatter de automatiske fund plus de daterede registeropslag. Der er ingen tilsvarende manuel toldregisterprøve. Der blev ikke fundet en delvis offentliggørelse i disse sagsudvalg. [Liste over daterede kontrolopslag](../examples/council-lookups.json) · [Tidligere prøve inklusive mødesider](phase-1-report.md)

### Møder efter organ, år og bevis

| Sag | År | Bekræftede mødehændelser efter organ |
|---|---|---|
| Udbud | 2026 | Arbejdsgruppe 8, Coreper I 1, Rådet uden angivet formation 2 |
| AI | 2024 | Coreper I 1 |
| Told | 2024 | Coreper II 1, ECOFIN 1 |
| Told | 2025 | Working Party on Customs Union 21, arbejdsgruppe uden sikkert navn 3, Coreper II 7, Coreper uden sikkert delnummer 1, ECOFIN 2 |
| Told | 2026 | Coreper II 3 |

For udbud var 9 af de bekræftede registreringer afholdt og 2 kommende. Én kommende behandling var sandsynlig og 41 mulige. For AI var den bekræftede behandling afholdt. For told var alle 39 bekræftede afholdt, mens 3 afholdte og 21 kommende møder alene var mulige. Et officielt organ i sagens header eller et planlagt Coreper-møde er utilstrækkeligt som belæg for et bestemt dagsordenspunkt. Den komplette fordeling efter år og organ, inklusive kandidater i 2027, findes i sammenligningen. En kalenderpost og en historisk hændelse kan betegne samme fysiske møde, når et fælles mødenummer eller andet entydigt belæg mangler. [Årsfordeling og dokumentversioner pr. bekræftet møde](../examples/phase-1b-measurement.json)

## Historisk kontrol af EU’s toldreform

CELLAR knyttede 2023/0156(COD) til COM(2023) 258 final og CELEX 52023PC0258. Law Tracker angav Working Party on Customs Union og Economic and Financial Affairs Council som ansvarlige organer. Indsamlingen følger det eksakte dossier eller en eksplicit dokumentreference i en af sagens hændelser. Andre forslag i reformpakken kan kun dele en dokumentversion, når der er selvstændigt belæg for forbindelsen til hver sag. Generelle pakkeord giver ingen bekræftelse. EUR-Lex’ procedure- og CELEX-sider gav HTTP 202 med tom HTML ved kontrollen. Rådets danske politiske tidslinje er en oplyst reference. Der blev ikke foretaget automatisk HTML-opslag på den. [EU Law Tracker](https://law-tracker.europa.eu/procedure/2023_156?lang=en) · [EUR-Lex](https://eur-lex.europa.eu/procedure/EN/2023_156) · [Rådets tidslinje](https://www.consilium.europa.eu/da/policies/modernising-the-eu-customs-union/timeline-modernising-the-customs-union/)

| Dato og organ | Versioner, som kilden knytter til behandlingen |
|---|---|
| 10. december 2024, ECOFIN | ST 16237/2024 INIT (foreløbig dagsorden) og ST 16192/2024 INIT |
| 2. april 2025, Working Party on Customs Union | CM 2096/2025 INIT (foreløbig dagsorden) og ST 7694/2025 INIT |
| 27. juni 2025, Coreper II, delvist forhandlingsmandat | ST 10603/2025 REV 1, ST 10603/2025 REV 1 ADD 1, ST 10461/2025 INIT og ST 10462/2025 INIT |

Teksten på side 2 i ST 10461/2025 INIT angiver, at arbejdsgruppen behandlede forslaget fra juni 2023. Punkt 7 oplyser 73 møder under Spanien, Belgien og Ungarn, og punkt 8 oplyser 34 under Polen om reformpakken. I de automatiske data fandtes 24 bekræftede arbejdsgruppehændelser, alle i 2025. For 21 kunne gruppen navngives fra dagsordensbelægget. Det er dokumentation for et hul i den historiske synlighed. Referencens opgørelsesenhed og sagsafgrænsning giver ikke grundlag for at beregne en dækningsprocent eller oprette de manglende møder. Sidefoden på den offentligt hentede fil bar mærkningen LIMITE. [Rådets dokument, side 2](https://data.consilium.europa.eu/doc/document/ST-10461-2025-INIT/en/pdf#page=2)

| Formandskab | Versioner med dokumentdato | Bekræftede mødehændelser |
|---|---:|---:|
| Sverige, 2023 H1 | 5 | 0 |
| Spanien, 2023 H2 | 5 | 0 |
| Belgien, 2024 H1 | 0 | 0 |
| Ungarn, 2024 H2 | 4 | 2 |
| Polen, 2025 H1 | 37 | 20 |
| Danmark, 2025 H2 | 28 | 14 |
| Cypern, 2026 H1 | 13 | 3 |
| Irland, 2026 H2 | 2 | 0 |
| Uden dokumentdato | 9 | — |

Efter år i **dokumentnummeret** var fordelingen 14 versioner fra 2023, 4 fra 2024, 69 fra 2025 og 16 fra 2026. Tildelingen til formandskab bruger i stedet dokumentets oplyste dato. Hverken 1. eller 2. kvartal 2024 havde daterede versioner eller bekræftede møder i udtrækket. Der var derfor intet observeret spring omkring april 2024. December 2024 havde 2 versioner og 2 møder. Januar og februar 2025 havde 0 af begge, marts havde 3 versioner, og april havde 10 versioner og 5 møder. Den synlige stigning begynder i foråret 2025. Data kan ikke afgøre, om et kildesystem skiftede praksis ved et af de to foreslåede tidspunkter.

JSON leverede 69 hændelser i ét svar uden næste-side-link. To kontrolkald med `page=1&size=1` og `page=2&size=1` gav samme 69 ankre i samme rækkefølge. Den komplette XML-eksport var 38.123.987 byte og indeholdt 78 direkte hændelser med belæg for dossieret, heraf 2 uden eksplicit type. Indlejrede fremmede dossierer indgår kun i optællingen af identifikatorer. CELLAR havde 79 forskellige hændelsesankre. I det sidste udtræk gav dokumentforespørgslen 181 rækker, hændelsesforespørgslen 152 og identifikatorforespørgslen 174. De krævede to sider hver ved 150 rækker pr. side. Klienten sorterer deterministisk og henter en ekstra kontrolrække. Loftet er 16 sider pr. forespørgsel. En gentaget side, fejl eller resterende kontrolrække ved loftet fremgår af kildejournalen. Tjenesternes absolutte serverlofter er ukendte. [JSON](https://law-tracker.europa.eu/notice/timeline?reference=2023_156&version=null&lang=en) · [XML](https://law-tracker.europa.eu/notice/export?reference=2023_156&lang=en) · [CELLAR](https://publications.europa.eu/webapi/rdf/sparql)

Blandt de 103 versioner havde 31 en REV-komponent, 15 en ADD-komponent og 9 en COR-komponent. Kategorierne kan overlappe. ST 16224/2025 REV 1 COR 1 og REV 2 COR 1 blev bevaret under samme grunddokument. ST 10372/2025 REV 1 ADD 2 og REV 1 ADD 2 REV 1 bevarede forskellig identitet. COM 258/2023 FINAL var fortsat fuldt søgbart blandt de 17 versioner uden påvist mødetilknytning.

## Fuldtekst og ressourceforbrug med faktiske filer

Toldprøven gav tekst i 20 PDF-filer fordelt på 13 dokumentversioner, herunder det initierende forslag, tillæg, en revideret tillægsversion og dokumenter fra flere år. Kataloget havde også rettelser uden et verificeret PDF-link. Begge publicerede DOC-komponenter af Kommissionens forslag kunne behandles på hvert sprog. Et opslag efter `toldmyndighederne` gav 414 sidetræffere fordelt på 5 versioner. `"customs authorities"` gav 541 sidetræffere fordelt på 5 versioner. Begge gav en træffer på side 2 i COM 258/2023 FINAL, DOC_1, i det respektive sprog. `"Union Customs Code"` gav 65 sidetræffere fordelt på 11 versioner. Disse tal udelader titelfund. Udvalget er begrænset af, hvilke udgaver der var offentligt listet og kunne hentes.

| Lokal kørsel, dansk tid 29. november | Samlet tid | Filforsøg / filer med tekst | PDF-byte modtaget | Fysiske sider | PDF-tid / Poppler CPU | SQLite efter kørsel |
|---|---:|---:|---:|---:|---:|---:|
| 23.21, historisk med XML, grænse 48 | 99,75 s | 48 / 34 | 30.619.333 | 4.181 | 68,71 / 38,84 s | 16.433.152 byte |
| 23.24, gendannet kopi, grænse 32 | 64,48 s | 27 / 25 | 18.490.731 | 1.670 | 39,28 / 21,53 s | 22.138.880 byte |
| 23.28, samme kopi, grænse 8 | 26,95 s | 0 / 0 | 0 | 0 | 0 / 0 s | 22.585.344 byte |

Ingen af de 48 PDF-adresser fra første batch blev hentet i den anden. Tredje kørsel fandt ingen fil klar til nyt forsøg. De 16 transportfejl gav HTTP 406. Tre af de 59 læsbare filer havde enkelte sider uden udtrukket tekst. Download- og tekstudfald føres særskilt fra kildens adgangserklæring. Koden anvender en filgrænse på 16 MiB, en tekstgrænse på 12 MiB og 25 sekunders Poppler-frist. Lager- og tidsforbruget er målt lokalt og kan variere på en GitHub-runner.

## Feedvinduer og de ti hverdage

LD og LPD havde hver 500 forskellige GUID’er ved alle tre aflæsninger. LD havde 159 offentligt linkede og 341 eksplicit utilgængelige poster, LPD havde 500 offentliggjorte links. Hver af de næste to aflæsninger havde overlap 500 i begge feeds, nul nye versioner og nul ændrede adgangssignaler. Kildens datoer strakte sig henholdsvis fra 26. og 18. november til 24. december. Systemet lagrede faktisk observationstid i UTC for hver aflæsning. Ved nul overlap markeres et potentielt hul, og en fejlet eller ugyldig aflæsning kan ikke blive næste gyldige sammenligningsgrundlag. Heller ikke et positivt overlap kan udelukke kortlivede poster mellem målingerne.

Workflowen kører på hverdage efter merge og kan startes manuelt. En komplet afstemning kræver gyldige dokumentvinduer og afstemning af alle tre sager. PDF-fejl er synlige ved siden af denne status. Før måleperioden er gennemført, kan hverken normal daglig omsætning, ferieeffekter, forsinkelser eller antallet af oversete poster sættes på tal. [Workflow](../.github/workflows/phase-1b.yml) · [Bevarelse af målehistorik](../README.md#daglig-måling-af-tre-sager)

## Syntetisk regression og resterende begrænsninger

`python -m unittest discover -s tests -q` gennemførte **43 tests**. Testene dækker bl.a. forældede og gentagne observationer, tilbagetrækning, deludgivelse ved samme URL, særskilt EXT-udgave, forkerte sprog, retry, flerdelte PDF’er, kontrol af gamle databaser, skift mellem feeds, ugyldige vinduer, nul overlap og tabt historik. Manuel godkendelse, afvisning og genåbning er afprøvet lokalt. Flere tests bruger rigtige Poppler-kald på syntetiske PDF’er. Workflowens syntaks er kontrolleret med actionlint 1.7.9.

Delvis offentlighed og nul overlap er verificeret med konstruerede forløb. De opstod ikke i de tre faktiske vinduer. Enkelte katalogposter giver HTTP 406, papirskanninger kan mangle tekst, foreløbige dagsordener kan ændres, og mange metadata mangler en fil på dansk eller engelsk. En afsluttende kontrol kl. 23.34 på en separat kopi af tredje checkpoint bevarede serien, gav nul nye PDF-forsøg og skrev både fuld JSON, kompakt sammenligning og Markdown. Der er ingen OCR eller automatisk indsamling af Rådets register-HTML. Et gammelt fase 1-lager kan kun migrere de kontroloplysninger, som stadig findes. Hverken hosted checkpoint-gendannelse over flere hverdage eller en fuld produktionsmigration er dokumenteret af denne lokale prøve. [Forslag til fase 2](database-design.md)
