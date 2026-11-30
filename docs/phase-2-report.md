# Fase 2 – PostgreSQL, Supabase og backend

Den 30. november 2026 blev to faktiske lokale fase 1B-checkpoints migreret hver for sig til PostgreSQL 16.2. Alle 20 datasammenligninger stemte for begge. Den største tekstsamling indeholder 5.851 fysiske sider. Der var faktiske danske og engelske sidetræf for udbudsforordningen, AI-forordningen og toldreformen. [Opsætning og API](supabase-setup.md) · [SQL](../supabase/migrations) · [Import og verifikation](../scripts/backend)

## Hvilke data blev migreret?

Den første kopi er målerens afsluttende lokale genstartskontrol. Den anden har også fase 1's daterede registeropslag. Materialet overlapper og er importeret i to selvstændige databaser. Kontrollen genlæste begge kilder og sammenlignede både antal og indhold med PostgreSQL, inklusive hver tekstside og filens fysiske sidenummer.

| Måling | Automatisk checkpoint | Checkpoint med registeropslag |
|---|---:|---:|
| SQLite-fil, byte | 23.105.536 | 23.334.912 |
| Grunddokumenter / versioner | 120 / 168 | 148 / 208 |
| Versioner, offentlig / delvis / ikke-offentlig / uafklaret | 47 / 0 / 0 / 121 | 84 / 0 / 15 / 109 |
| Sprogudgaver | 286 | 519 |
| Verificerede fillinks / filer med indeksforsøg | 75 / 75 | 315 / 51 |
| Fysiske tekstsider | 5.851 | 3.227 |
| Procedurehændelser / møder | 128 / 101 | 128 / 101 |
| Typede relationer / manuelle relationsevalueringer | 675 / 0 | 715 / 0 |
| Sagsversioner uden registreret møde | 53 | 93 |
| Kildebelæg / daterede adgangspåstande | 3.400 / 546 | 4.160 / 912 |
| Ændringshændelser / kildetjek | 0 / 460 | 305 / 322 |
| Kørsler / målingsresuméer | 4 / 4 | 4 / 2 |
| Feedvinduer / medlemsrækker / eksplicitte forbindelser til kørsler | 8 / 4.000 / 6 | 4 / 2.000 / 2 |
| Første import / gentagelse, sekunder | 6,545 / 0,087 | 4,129 / 0,117 |
| PostgreSQL-database / tabeller i monitor inkl. indeks, byte | 63.615.459 / 54.796.288 | 50.737.635 / 41.910.272 |

SHA-256 for den konsistente SQLite-backup var `5d8d31c43acc7b0a7e2f80f758261678972da7d2fad45dd9ed7ec21bac42cb05` og `b13e1943bdacffaafe85badc446469b5977cd9e34ef0ac378447bcc92c8bfd74`. Begge gentagelser gav `already_imported: true`. Ingen af disse kopier havde tekstsider, der skulle udelades som tilbagekaldte. Den automatiske kopi havde 2.667 danske og 3.184 engelske sider, 56 fuldt indekserede filer, tre filer med enkelte tekstløse sider og 16 tekniske downloadfejl. Registerkopien indeholdt desuden metadata for 203 sprogudgaver uden for DA/EN.

### Checkpoint fra GitHub Actions

GitHub-runneren gendannede artifactet fra den manuelle måling på `main` og afprøvede det på en tom PostgreSQL-database. Alle 20 sammenligninger stemte efter anden import. Det faktiske checkpoint gav **168 versioner, 286 sprogudgaver, 101 møder, 675 relationer, 2.786 kildebelæg og 426 fysiske tekstsider**. De to feedvinduer havde tilsammen 1.000 medlemsrækker. SHA-256 var `d0d1c8e0d10433123b922f1816eca7a7c347da4c2fde329f803edeed2ae8b576`. Direkte download fra udviklingsmiljøet gav HTTP 403. GitHubs læsetilladelse på runneren gav adgang. [Kildemåling](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46319257239) · [Bestået import af artifactet](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46394943434/job/141766456596) · [Kontrolworkflow](../.github/workflows/phase-2.yml)

## Søgning i de faktiske dokumenttekster

PostgreSQL bruger danske og engelske ordbøger til almindelige ord. Ordrette fraser bruger tilstødende, ordrette normaliserede tokens, også stopord. Operatorerne `NOT`, `AND` og `OR` har almindelig præcedens og understøtter parenteser. Et sidetræf kræver match på én fysisk side i én fil. Søgefunktionen grupperer på grunddokument efter filtrering. En delt version kan returnere flere sagsnumre i samme træf.

Nedenstående er medianen af fem lokale kald efter ét opvarmningskald pr. forespørgsel som `authenticated`, med op til 20 grupper og tre viste træf pr. gruppe. Træf omfatter både metadata og sider. Alle seks eksempeltræf i tabellen er tekstsider i DOC_1. Tid omfatter eksekvering og overførsel til den lokale Python-klient. [Måleprogram](../tests/postgres/benchmark.py)

| Sag og sprog | Forespørgsel | Grupper / træf | Eksempel | Median |
|---|---|---:|---|---:|
| Told, DA | `toldmyndighederne` | 3 / 433 | ST 10629/2024 INIT, s. 30 | 46,75 ms |
| Told, EN | `"customs authorities"` | 3 / 537 | COM 258/2023 FINAL, s. 96 | 49,10 ms |
| AI, DA | `"kunstig intelligens"` | 7 / 184 | COM 206/2021 FINAL, s. 3 | 35,45 ms |
| AI, EN | `"artificial intelligence"` | 14 / 257 | ST 8115/2021 ADD 2, s. 6 | 42,60 ms |
| Udbud, DA | `"offentlige udbud"` | 2 / 85 | COM 590/2026 FINAL, s. 161 | 38,56 ms |
| Udbud, EN | `"public procurement"` | 19 / 111 | COM 590/2026 FINAL, s. 5 | 27,90 ms |

AI-søgningerne fandt også ST 9645/2024 ADD 1 REV 2, dansk side 1, og PE 24/2024 REV 1, engelsk side 366. Teksttabellen optog 47.423.488 byte inklusive TOAST og indekser. Dens danske og engelske GIN-indekser optog henholdsvis 7.004.160 og 6.676.480 byte. Metadataindekset optog 278.528 byte. Disse størrelser og svartider gælder det lokale datasæt.

## Arkitektur og datakvalitet

- Den kanoniske dokumentnøgle og det ordnede versionsmærke følger fase 1B. En særskilt sprogudgave kan have flere filkomponenter med eget fysisk sidetal. Normaliserede relationer med typede fremmednøgler understøtter flere sager, flere møder og versioner uden møder.
- SQLite er det kumulative checkpoint og indsamlerens arbejdsdatabase. PostgreSQL er det permanente læsemål. En fælles adapter leverer sagskonfiguration og publicering. PostgreSQL indlæser kun aktive sager. En transaktion bulk-indlæser ændringer, sikrer entydighed og skriver importkvitteringen. Nye observationer kan supplere ældre belæg. Overvågningsindstillinger og manuelle afgørelser har selvstændig lagring.
- Adgangsobservationer, kildehierarki og tid føres med frem. Kun dokumenterede hele og delvise offentliggørelser kan have søgbar tekst. En tilbagetrækning fjerner sider og deres søgeposter i samme transaktion. Efter en lokalt journalført tilbagetrækning kræver genåbning nyere autoritativt belæg og frisk tekst. Filfejl og kørselsfejl er egne felter.
- Læseviews og søgefunktionen anvender kalderens rettigheder. Loggede brugere kan læse det fælles korpus. Egne indstillinger er beskyttet med RLS. Rå kildepayloads, private noter og driftskonfiguration er forbeholdt backend. Kildedækningen angiver, hvad indsamlingen faktisk har observeret.
- Digital Services Act blev tilføjet som fjerde sag gennem PostgreSQL med procedure, COM, CELEX og supplerende konfiguration. Den isolerede indsamling 30. november kl. 10.31 dansk tid gav 43 grunddokumenter og 58 versioner. En inaktiv sag blev sprunget over. Denne kontrol brugte en PDF-batch på nul. [Kildekontrol](data-sources.md#fase-2-kontrol-af-filmanifestationer-og-dynamisk-sag)

## Automatiske test og afgrænsning

43 eksisterende SQLite-/adaptertests og 12 integrationstests på PostgreSQL 16.2 bestod. PostgreSQL-testene anvender syntetiske observationer og to separate brugeridentiteter. De afprøver fremmednøgler, idempotens, afvigende historik, integritetskontrollens fejlsignal, historiske versioner, fraser og filtre, dokumenter med to eller nul møder, delvis offentlighed, nyere afslag, tilbagetrækning, genpublicering og ejerafgrænset læse- og skriveadgang. Et ikke-offentligt dokument kunne findes på metadata. Et uddrag kunne fortsat søges efter en teknisk fejl på samme udgave. [Integrationstests](../tests/postgres/test_backend.py)

I de faktiske kilder var der ingen manuelle relationsevalueringer eller delvist offentlige versioner. Disse forløb blev verificeret med syntetiske data i PostgreSQL. SQLite har kun sidste faktarække pr. kilde, locator og entitet samt den bevarede adgangslog. Ældre overskrevne fakta, manglende forbindelser mellem tidlige feedvinduer og kørsler og ukendte mødedagsordener kan ikke genskabes. Andre sprog bevares som metadata. Tekst fra manglende eller tilbagetrukne udgaver indgår ikke.

Tre kontrollerede CELLAR-items gav igen HTTP 406. Et dokumenteret alternativ hos Rådet leverede samme danske udgave af ST 12969/2026 ADD 1 med 76 sider. De øvrige fejlede udgaver kræver individuel kildekontrol. Hosted Auth-konfiguration, brugergrænseflade og valg af produktionskapacitet hører til en senere opsætning. Fase 1B rapporterer fortsat særskilt, hvor mange hverdage der er observeret. [HTTP-kontroller](data-sources.md#fase-2-kontrol-af-filmanifestationer-og-dynamisk-sag) · [Fase 1B](phase-1b-report.md)
