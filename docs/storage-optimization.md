# Lagerforbrug og dataindsamling (december 2026)

Formålet er at bruge mindre lagerplads og læse færre data uden at miste dækning. Webappen har ikke længere fuldtekstsøgning. Indsamleren gemmer kun dokumenthovedet fra hver offentlig PDF. Den daglige kørsel læser kun de ændrede rækker i RSS-arkivet, og publiceringen sender kun det, databasen mangler. Ibrugtagning, kontrol af første kørsel og tilbagerulning: [Produktionsopsætning](production-setup.md#lagerforbrug-og-dataindsamling-4-december-2026).

Alle tal nedenfor er målt, medmindre de er markeret som skøn. Målingerne er lavet på disponible, lokale PostgreSQL-databaser og ikke i hosted Supabase. Afsnittet [Metode](#metode) beskriver data og kommandoer.

## Resultat

Målt på en kopi af produktionscheckpointet fra 4. december 2026 og et syntetisk RSS-arkiv for 30 dage. En almindelig kørsel er den anden kørsel efter migrationerne. Den første læser RSS-arkivet én gang helt.

| Mål | Før | Efter |
|---|---:|---:|
| Samlet PostgreSQL-størrelse efter to kørsler | 116,7 MB | 74,8 MB |
| Samlet PostgreSQL-størrelse efter `VACUUM FULL` | 94,3 MB | 63,4 MB |
| Tekstdata og søgeindekser (`text_page`, `search_metadata`) | 31,7 MB | 0,1 MB |
| Rå SQLite-checkpoint | 29,5 MB | 16,8 MB |
| Komprimeret checkpoint (gzip 6) | 4,4 MB | 1,6 MB |
| Syv komprimerede checkpoints (skøn: 7 × seneste) | 30,8 MB | 11,3 MB |
| RSS-rækker læst ved en almindelig kørsel (PostgreSQL-statistik) | 106.178 | 63.351 |
| RSS-rækker læst ifølge projektionen | hele arkivet | 791 (`delta` 776, `targeted` 9, `tracked` 6) |
| RSS-overførsel fra databasen | 12,3 MB | 0,46 MB |
| RSS-tid (læsning og matchning) | 3,29 s | 0,16 s |
| Publicering: sendt til databasen | 21,5 MB | 6,9 MB |
| Publicering: tid | 3,64 s | 0,79 s |
| PDF-tid for 16 filer (live, Poppler) | 3,622 s (CPU 3,181 s) | 0,578 s (CPU 0,378 s) |
| Tekst fra de 16 filer (UTF-8) | 1.741.703 byte | 27.301 byte |
| Downloadede PDF-byte for de samme 16 filer | 8.174.058 | 8.174.058 |
| Grunddokumenter | 598 | 598 |
| Dokumentversioner | 751 | 751 |
| Møder | 262 | 262 |
| Dokumentrelationer | 2.222 | 2.222 |

RSS-faktaene efter to kørsler er ens før og efter (3.337 fakta og 2.118 rækker i adgangsloggen, sammenlignet række for række). Kildebelæg (11.707), adgangsobservationer (3.829), ændringer (2.252) og RSS-arkivets rækker er også ens.

**Netværk og behandling er opgjort hver for sig.** Den hidtidige og den nye behandling henter de samme hele PDF-filer. Besparelsen på PDF'er ligger i tekstbehandlingen (tid og CPU) og i lageret. Den eneste netværksbesparelse er en dansk udgave, der ikke hentes, når den engelske udgave giver dokumenthovedet. I den målte batch var det 1 fil på 345.085 byte (skøn, se [PDF-behandling](#pdf-behandling)). PDF-budgettet pr. kørsel er uændret, så de frigjorte pladser bruges til andre filer. Den samlede downloadmængde pr. kørsel falder derfor ikke nødvendigvis. På databasesiden er overførslerne målt på forbindelsen: RSS-læsningen faldt fra 12,3 MB til 0,46 MB og publiceringen fra 21,5 MB til 6,9 MB pr. kørsel.

## Arkitektur

### Fuldtekstsøgning er fjernet

- **Web:** menupunktet »Søg«, siden `/soeg`, `web/components/search.tsx` og de hjælpefunktioner, kun søgningen brugte.
- **Database** (`20261204000400_remove_search.sql`): `public.monitor_search`, `monitor.compile_query`, `monitor.search_metadata`, den genererede tsvector-kolonne `monitor.text_page.search_vector` med GIN-indekserne `page_da_fts` og `page_en_fts`, `monitor.search_vector`, `monitor.lang_config` og `monitor.version.metadata`.
- **Import:** søgetermerne skrives ikke længere.
- **Bevaret:** dokument- og emnefiltre, versionsvisninger, titler, sagssider og `public.monitor_first_pages`, som viser dokumenthovedet. Indsamlerens egen matchning af sager mod titler, nøgleord og RSS-poster er uændret. Den bruger ikke databasens søgeindeks.

### Kun dokumenthovedet fra almindelige PDF'er

- **Udtræk:** `extract_header` i `scripts/monitor/pdf.py` kører `pdftotext -f 1 -l 1` og gemmer højst 4.000 tegn af første side (`HEADER_CHARS`). Det svarer til det, webappen viste før (`left(body, 4000)` af side 1).
- **Værn som før:** kun HTTPS og tilladte værter, højst 16 MiB pr. fil, PDF-signaturen kræves, 25 s, 512 MiB hukommelse og 12 MiB tekst. PDF'en ligger kun i hukommelsen og gives til Poppler på stdin. Den gemmes aldrig.
- **Hele filen hentes stadig.** En PDF's krydsreferencetabel ligger normalt sidst i filen, så første side kan i almindelighed ikke udtrækkes fra filens begyndelse alene. Delvis download (HTTP Range) er ikke indført. Det ville kræve flere forespørgsler pr. fil og antagelser om kildernes servere og filernes opbygning. Det er ikke målt.
- **Dansk og engelsk:** Begge sprog behandles som før. Webappen viser den engelske udgaves dokumenthoved først. Har den engelske udgave af samme version og komponent et dokumenthoved med emnefelt (`header_subject`, samme regel som webappens `parseHeader`), hentes den danske udgave ikke. Den får status `not_needed`, og Kildestatus viser »Ikke hentet: engelsk dokumenthoved bruges«. Fejler den engelske udgave, mangler emnefeltet, eller trækkes den tilbage, hentes den danske udgave som før.
- **WK-lister** læses stadig på alle sider, både i den daglige kørsel (`pdftotext -bbox`) og i analyseværktøjerne (`extract`). Som før gemmes kun listernes rækker og de linjer, der ikke kunne henføres.

### Oprydning i eksisterende tekst

- **PostgreSQL:** `20261204000500_header_text.sql` sletter sider efter den første og afkorter første side til 4.000 tegn. `20261204000600_header_text_compact.sql` omskriver `monitor.text_page` og `monitor.version` med `CLUSTER`, så pladsen gives tilbage med det samme.
- **SQLite-checkpointet:** `scripts/backend/text_cleanup.py` kører på den gendannede arbejdskopi i starten af hver produktionskørsel. Oprydningen publiceres sammen med kørslens øvrige ændringer eller slet ikke.
  - Den er idempotent: En arbejdskopi uden sådan tekst efterlades uændret og skrives ikke om.
  - Den kan genoptages: Sletningen er én transaktion. En afbrudt kørsel publicerer intet, og næste kørsel starter igen fra det seneste publicerede checkpoint.
  - De frigjorte sider nulstilles (`secure_delete`). Er der mindst 1 MiB fri plads, komprimeres filen med `VACUUM INTO`. Den nye fil bruges kun, hvis ændringslogens række-id'er (PostgreSQL bruger dem som nøgle i `monitor.change_event`), alle tabellers rækketal, `user_version` og integriteten er uændrede. Ellers beholdes den nulstillede fil. Den fjernede tekst ligger derfor hverken i filen eller i det komprimerede checkpoint.
- **Bevaret:** filstatus, SHA-256, størrelse og forsøg. Ingen fil hentes igen, og tilbagetrækning af adgang virker fortsat på det, der er tilbage. Identifikatorer, lineage, kørselsnumre, relationer, metadata og ikke-offentlige metadata er urørte.
- **Ældre kopier omskrives ikke:** de 6 ældre checkpoints i `monitor.collector_checkpoint`, Actions-artefakter og eksporterede filer. Se [Hvornår besparelserne indtræffer](#hvornår-besparelserne-indtræffer).

### RSS-arkivet: den daglige kørsel læser kun ændringer

Tidligere læste hver daglig kørsel hele det gemte RSS-arkiv og matchede det mod alle sager. Nu læser den kun det, der er ændret siden den kørsel, hvis checkpoint den fortsætter fra (`scripts/backend/rss_inbox.py`, `20261204000700_rss_change_marker.sql`).

- **Markør:** `change_xid` (`xid8`) er den transaktion, der sidst ændrede det, kørslen læser fra en række. Triggere holder markøren ved lige, så RSS-indsamleren og andre skrivere er uændrede.
- **Varigt mærke:** Kørslen gemmer det snapshot, den læste med (`pg_current_snapshot()`), i checkpointet. Næste kørsel læser de rækker, hvis markør det snapshot ikke så. Et tidsstempel eller højeste sekvensnummer er ikke nok: En RSS-kørsel, der startede før snapshottet og committede efter det, har et lavere nummer end rækker, der allerede er læst. Snapshottet ser den ikke, så næste kørsel læser dens rækker. Det er testet med to samtidige forbindelser.
- **Fremdrift gemmes kun ved publicering:** Snapshot, sagernes matchningsgrundlag, gennemgangens fremdrift og fulgte dokumenter gemmes i arbejdskopien i samme transaktion som kørslens fakta og publiceres med checkpointet. En kørsel, der fejler før publiceringen, gemmer intet. Næste kørsel læser de samme rækker igen. Intet springes over, og intet tælles dobbelt, fordi faktaene har faste nøgler.
- **Hvad en kørsel læser:** de ændrede rækker (`delta`), alle poster for et dokumentnummer eller grunddokument, der er kommet til eller fjernet fra en sag (`targeted`), og alle gemte forekomster af et dokument, der er blevet fulgt (`tracked`). Hver række matches mod alle sager.
- **Nye, genåbnede og ændrede sager:** Ændres en sags nøgleord, titel, COM, CELEX, organer, emnekoder eller matchningsregler, gennemgås sagen mod hele arkivet. Gennemgangen er fordelt over kørsler med `MONITOR_RSS_SWEEP_ROWS` rækker pr. kørsel (standard 250.000). Imens matches de ændrede rækker også for sagen. **Kildestatus → Historisk indsamling** viser fremdriften som »Rådets RSS-arkiv«.
- **Hele arkivet læses**, når checkpointet ikke har et snapshot (første kørsel efter migrationen, `no_snapshot`), når databasen mangler markøren (`not_installed`), når `rss_rematch` er valgt i Fase 4 (`rematch`), og når transaktionstælleren står bag det gemte snapshot, f.eks. efter en gendannelse (`snapshot_regression`). Hæves `MATCHER_VERSION`, gennemgås alle sager igen, fordelt over kørsler.
- **Uændret:** RSS-feeds, hyppighed (Fase 6C hver fjerde time) og opbevaringstid. Resultatet er det samme som ved en læsning af hele arkivet. Det er testet for nye poster, ændret adgang, nye og ændrede sager, fjernede poster og samtidige kørsler, og det er målt i begge scenarier nedenfor.

### Publicering: kun det, databasen mangler

`scripts/backend/importer.py` sender nu kun:

- **kørsler** (`collection_run`), deres kontroller (`source_check`), ændringer (`change_event`) og feedprøver, som databasen ikke har;
- **feedvinduer og deres poster**, som databasen ikke har;
- **adgangsloggen pr. døgn:** Kun døgn, hvor antal eller kontrolsum (md5 af rækkernes felter) afviger fra databasens, sendes igen. Et døgn med samme antal, men en anden række, sendes også igen (testet).
- **Sagshenvisninger i tidligere kontroller** følger checkpointet, som før. Antallet pr. sag sammenlignes, og kun afvigende henvisninger rettes.

Kildebelæg (`source_observation`), dokumenter, versioner, sprogudgaver, møder og relationer sendes fortsat hele ved hver publicering og flettes med `INSERT … ON CONFLICT`. Det er den største tilbageværende overførsel (se [Risici](#risici-og-begrænsninger)). Resultatet er testet mod en database, der har fået hele checkpointet publiceret i én omgang. Testen bruger en begrænset login-rolle i `monitor_collector`, med RLS aktiv og uden superuser eller `BYPASSRLS`.

### Lageroversigten

**Indstillinger → Lagerplads** viser »Dokumenthoveder (første side af hver PDF)« i stedet for »Dokumenttekst og søgeindeks«. En note forklarer, at kun dokumenthovedet gemmes, at der ikke er fuldtekstsøgning, og at de 7 gemte kopier af indsamlingshistorikken udskiftes én ad gangen. Noten siger også, at kildebelæg og kørselslog vokser med hver kørsel, også uden nye dokumenter.

## Målinger

### Metode

- **Database:** lokal, disponibel PostgreSQL 16.15. Hver måling brugte nye databaser (`eulm_*`), som blev slettet bagefter. Hosted Supabase blev ikke brugt.
- **Checkpoint:** en kopi af produktionscheckpointet fra Actions-kørsel 47300756320 (artefaktet `production-checkpoint-47300756320-1`, 28.639.232 byte, 7 kørsler fra 29. november til 4. december 2026). Kopien lå kun i en midlertidig mappe og blev slettet efter målingen.
- **Syntetisk RSS-arkiv** (`tests/performance/storage_rss.py archive`, seed 7): 200 dokumenter pr. hverdag ±30 % i de kanaler, et rigtigt dokument optræder i. Produktionens feedvinduer havde 194–226 nye poster pr. hverdag fra 1. til 4. december 2026. Arkivet er lavet for 30 dage og for 2 år (730 dage). Indholdet er syntetisk. Det er ikke kalibreret mod produktionens fordeling af emner og adgang. 0,4 % af de syntetiske dokumenter genbruger et dokumentnummer fra checkpointet, ofte som ikke-offentligt. Tilbagetrækningen fjerner da teksten for den version: Der er 3.154 sider ved 30 dage og 2.042 ved 2 år mod 3.184 i checkpointet. Det sker ens før og efter.
- **Samme forløb før og efter:** Før er `main` (`b040a4f`), efter er denne gren. Først publiceres checkpointet, arkivet skrives og projiceres, og resultatet publiceres. Den tilstand (S0) kopieres til begge forløb. Efter-forløbet installerer først de fire migrationer på sin kopi. Derefter kører begge to dage: RSS-indsamling, projektion og publicering. Til sidst måles størrelser, checkpointet og størrelser efter `VACUUM FULL`. Tallene for en almindelig kørsel er fra dag 2.
- **Måleinstrumenter:** Byte er talt på forbindelsen med en lokal TCP-proxy. Læste rækker er PostgreSQL's egne tabelstatistikker (`seq_tup_read + idx_tup_fetch`) for RSS-tabellerne. Tid er vægurstid på én maskine, fra én kørsel. Checkpointkopierne i `monitor.collector_checkpoint` indgår ikke i databasestørrelsen her, men er opgjort særskilt.

Kommandoerne (før-forløbet med `--root` til en checkout af `main`):

```sh
H="python tests/performance/storage_rss.py"
$H --root ../main setup --db eulm_b30
$H --root ../main copy --source monitor.sqlite --state b30.sqlite
$H --root ../main publish --db eulm_b30 --state b30.sqlite
$H --root ../main archive --db eulm_b30 --state b30.sqlite --days 30
$H --root ../main project --db eulm_b30 --state b30.sqlite --day 0
$H --root ../main publish --db eulm_b30 --state b30.sqlite
psql -c "CREATE DATABASE eulm_a30 TEMPLATE eulm_b30"; cp b30.sqlite a30.sqlite   # S0
$H migrate --db eulm_a30                                   # kun efter-forløbet
$H polls --db eulm_a30 --state a30.sqlite --day 1          # dag 1 og 2, begge forløb
$H project --db eulm_a30 --state a30.sqlite --day 1 --facts a30_facts1.json
$H publish --db eulm_a30 --state a30.sqlite
$H sizes --db eulm_a30; $H checkpoint --state a30.sqlite; $H sizes --db eulm_a30 --vacuum full
```

2-årsmålingen er den samme med `--days 730`.

### Første kørsel efter migrationerne (30 dage)

| Trin | Målt |
|---|---|
| Migrationerne 0400, 0500, 0600 og 0700 | 0,019 s, 0,027 s, 0,039 s og 0,039 s |
| Fysisk frigjort databaseplads ved migrationerne (netto, inklusive de nye RSS-kolonner og -indekser) | 38,1 MB (105,6 MB før, 67,5 MB efter) |
| Første projektion: hele arkivet (`no_snapshot`) | 3,20 s, 12,4 MB læst |
| Første publicering: oprydning i checkpointet | 3.085 sider og 9.525.986 byte tekst fjernet; 29.569.024 → 16.736.256 byte (`compacted`) |
| Første publicering: sendt til databasen | 7,1 MB på 0,96 s |

### Skalering: RSS-arkiv for 2 år

Samme checkpoint og samme forløb med et syntetisk arkiv for 730 dage: 254.307 forekomster og 466.966 rækker i det kompakte indeks.

| Mål | Før | Efter |
|---|---:|---:|
| Samlet PostgreSQL-størrelse efter to kørsler | 604,2 MB | 573,8 MB |
| Samlet PostgreSQL-størrelse efter `VACUUM FULL` | 533,0 MB | 526,3 MB |
| Tekstdata og søgeindekser (`text_page`, `search_metadata`) | 24,4 MB | 0,1 MB |
| RSS-arkivet (tabeller og indekser efter `VACUUM FULL`) | 455,2 MB | 473,3 MB |
| Rå SQLite-checkpoint | 50,7 MB | 37,0 MB |
| Komprimeret checkpoint (gzip 6) | 6,2 MB | 3,2 MB |
| Syv komprimerede checkpoints (skøn: 7 × seneste) | 43,7 MB | 22,2 MB |
| RSS-rækker læst ved en almindelig kørsel (PostgreSQL-statistik) | 1.276.060 | 50.408 |
| RSS-rækker læst ifølge projektionen | hele arkivet | 797 (`delta` 782, `targeted` 9, `tracked` 6) |
| RSS-overførsel fra databasen | 203,5 MB | 0,46 MB |
| RSS-tid (læsning og matchning) | 55,7 s | 0,25 s |
| Publicering: sendt til databasen | 34,0 MB | 18,7 MB |
| Publicering: tid | 4,37 s | 2,50 s |
| Grunddokumenter | 2.108 | 2.108 |
| Dokumentversioner | 2.276 | 2.276 |
| Møder | 262 | 262 |
| Dokumentrelationer | 3.762 | 3.762 |

- RSS-faktaene og adgangsloggen er ens før og efter (24.488 og 15.296 rækker).
- RSS-arkivet vokser med 18,1 MB: ændringsmarkørerne fylder 8 byte pr. række, og de tre indekser fylder 11,9 MB.
- Af de 50.408 læste rækker er 47.214 fra `rss_poll`. Kontrollen af de seneste RSS-kørsler læser hele den tabel som før (2,5 MB).
- Første kørsel efter migrationerne læste hele arkivet én gang: 57,6 s og 208,8 MB.
- Migrationerne tog 0,028 s, 0,075 s, 0,043 s og 0,522 s. Databasen faldt netto med 31,3 MB (594,8 MB før, 563,6 MB efter). Tallet omfatter de nye RSS-kolonner og -indekser.
- Oprydningen i checkpointet fjernede 1.998 sider og 6.153.277 byte tekst. Filen faldt fra 50.720.768 til 36.851.712 byte.
- Publiceringen sender stadig 16,2 MB kildebelæg pr. kørsel (se [Risici](#risici-og-begrænsninger)).

### PDF-behandling

Live-måling på de 16 offentlige PDF'er, som produktionskørslen 4. december 2026 havde læst. Alle gav HTTP 200. Detaljer, kildeadresser og begrænsninger står i [Datakilder](data-sources.md#dokumenthoveder-måling-af-pdf-behandling-4-december-2026).

| | Alle sider (før) | Første side (efter) |
|---|---:|---:|
| Downloadet | 8.174.058 byte | 8.174.058 byte (de samme filer) |
| Sider konverteret | 492 | 16 |
| Tekst (UTF-8) | 1.741.703 byte | 27.301 byte |
| Tid | 3,622 s | 0,578 s |
| CPU i Poppler | 3,181 s | 0,378 s |
| Danske udgaver, der ikke hentes (skøn for batchen) | – | 1 fil, 345.085 byte |

### Indekser

Kun indekser med en målt fordel er tilføjet. Lagerforbruget er medregnet i tabellerne ovenfor.

| Indeks | Formål | 30 dage | 2 år | Målt fordel (2 år) |
|---|---|---:|---:|---|
| `rss_appearance_change` | ændrede forekomster | 0,18 MB | 1,79 MB | `rss_appearance`: 255.795 → 1.489 læste rækker pr. kørsel |
| `rss_index_change` | ændrede rækker i det kompakte indeks | 0,18 MB | 3,26 MB | Med det foregående: 1.239.639 → 518.391 læste rækker og 0,330 → 0,258 s pr. kørsel |
| `rss_index_base` | alle poster for et grunddokument | 0,34 MB | 6,82 MB | 16.780 → 16 læste blokke pr. opslag og 467.765 → 808 læste rækker i `rss_document_index` pr. kørsel |

- **Ændringsmarkørerne:** De to første indekser er målt sammen på 2-årsarkivet uden og med indekserne. Begge kørsler læste endnu hele `rss_document_index` ved opslaget på grunddokumenter.
- **Grunddokumentet:** Opslaget læses, når en sag får eller mister et grunddokument. Nye dokumenter blev knyttet til en sag i 3 af de seneste 4 produktionskørsler (`case_document_link` i ændringsloggen). Uden indekset læste opslaget hele tabellen: 16.780 blokke à 8 KiB (ca. 137 MB) og 58–66 ms (`EXPLAIN ANALYZE`, 3 gentagelser). Med indekset var det 16 blokke og 0,1 ms. Lokalt lå hele tabellen i hukommelsen, så kørslens samlede tid var uændret (0,247 s og 0,248 s). Fordelen er de læste blokke. Den vokser med arkivet.

Fuldtekstsøgningens GIN-indekser (`page_da_fts`, `page_en_fts`, `metadata_fts`) er fjernet sammen med søgningen.

### Målt, skønnet og ikke målt

- **Målt:** alle tal i tabellerne, lokalt og med et syntetisk RSS-arkiv. PDF-tallene er målt live på 16 filer én gang.
- **Skønnet:** syv checkpoints (7 × det seneste; de 7 gemte kopier har forskellige størrelser, indtil de gamle er roteret ud); danske udgaver, der ikke hentes (for én batch); kildebelæggets vækst i produktion (se [Risici](#risici-og-begrænsninger)).
- **Ikke målt:** tider i hosted Supabase og GitHub Actions, netværkets svartider, delvis download af PDF'er og en procentvis besparelse for produktionsdatabasen. Den lokale database får checkpointet publiceret i én omgang og har derfor ikke produktionens historik af gentagne kildebelæg.

### Logisk og fysisk frigjort plads

- **Logisk (30 dage):** `monitor.text_page` gik fra 3.154 rækker (9.652.582 byte tekst) til 69 rækker (126.596 byte). `monitor.search_metadata` er fjernet. I SQLite-checkpointet blev 9.525.986 byte tekst fjernet.
- **Fysisk i PostgreSQL:** Migrationerne frigjorde netto 38,1 MB ved 30 dage og 31,3 MB ved 2 år, fordi `CLUSTER` omskriver tabellerne. Uden `CLUSTER` ville pladsen først blive genbrugt af nye rækker.
- **Fysisk i checkpointet:** Den rå fil faldt fra 29,6 MB til 16,7 MB ved komprimeringen. De nulstillede sider fylder næsten intet efter gzip. Teksten findes ikke i filen bagefter (testet med en markør).
- **Fysisk for de 7 gemte checkpoints:** Pladsen fra en udskiftet kopi genbruges af PostgreSQL (autovacuum). Den samlede databasestørrelse falder ikke, før tabellen omskrives (`VACUUM FULL`), men den vokser heller ikke, før pladsen er brugt.

## Hvornår besparelserne indtræffer

| Tidspunkt | Hvad sker der |
|---|---|
| Migrationerne | Tekst, søgetabel og søgeindekser forsvinder fra PostgreSQL. `CLUSTER` frigiver pladsen straks. |
| Første kørsel | Checkpointet ryddes og bliver mindre. RSS-arkivet læses helt én sidste gang (`no_snapshot`). Det nye checkpoint gemmes, og den ældste af de 7 kopier fjernes. |
| Anden kørsel | Den daglige RSS-læsning er nu kun ændringer, og publiceringen sender kun det nye. |
| Første til syvende kørsel | Én gammel checkpointkopi med fuld tekst udskiftes pr. vellykket kørsel. Efter 7 kørsler har ingen gemt kopi fuld tekst. |
| 30 dage | De sidste Actions-artefakter fra før omlægningen udløber. De omskrives eller slettes ikke af oprydningen. |

## Uændret dækning

- Samme antal grunddokumenter, versioner, sprogudgaver, møder, relationer, kildebelæg, adgangsobservationer og ændringer før og efter i begge scenarier.
- RSS-faktaene og adgangsloggen er identiske før og efter, sammenlignet række for række: 3.337 og 2.118 rækker for 30 dage og 24.488 og 15.296 rækker for 2 år.
- Testen `test_incremental_projection_equals_the_full_projection` sammenligner den trinvise projektion med en fuld projektion og med den hidtidige kode over flere kørsler. Den dækker nye poster, ændret adgang, fjernede poster, dokumenter, som en anden kilde gør kendt, opslag på grunddokumenter, en ny sag, der gennemgås over flere kørsler, og ændrede nøgleord.
- Dokumenthovedet er det samme, som webappen viste før: højst 4.000 tegn af første side.

## Regressionstest

Kørt 4. december 2026 på denne gren:

| Kommando | Resultat |
|---|---|
| `python -m unittest discover -s tests` | 174 test, OK |
| `MONITOR_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres python -m unittest discover -s tests/postgres` | 79 test, OK, 2 sprunget over (serveren tilbyder ikke TLS; `SUPABASE_CLI` er ikke sat) |
| `npm run lint`, `npm run typecheck` og `npm run build` i `web/` | OK (ingen `/soeg`-rute) |
| `node --test tests/web/present.test.mjs tests/web/redesign.test.mjs tests/web/case-page.test.mjs` | 40 test, OK |

Nye og ændrede test:

- `tests/postgres/test_rss_incremental.py`: trinvis projektion lig fuld og hidtidig projektion; en RSS-kørsel, der committer efter snapshottet, læses af næste kørsel; en kørsel, der ikke publiceres, læses igen; fuld læsning, når den er nødvendig; markøren følger kun relevante ændringer.
- `tests/postgres/test_publication_increments.py`: kun nye kørsler, vinduer og døgn i adgangsloggen sendes; sagshenvisninger og døgn følger checkpointet. Begge mod en begrænset rolle i `monitor_collector` med RLS aktiv.
- `tests/postgres/test_production.py`: første kørsel fjerner fuld tekst og lader ældre checkpoints være urørte; den begrænsede indsamlerrolle fjerner fuld tekst fra begge lagre.
- `tests/test_text_cleanup.py`: oprydning, komprimering, idempotens, én transaktion og nulstillede sider, når komprimeringen ville ændre række-id'er.
- `tests/test_phase_1b.py` og `tests/test_monitor.py`: højst 4.000 tegn, historik og tilbagetrækning, sletning af dokumenthoved ved redigering, danske udgaver, der ikke hentes eller hentes, og emnefeltet som i webappen.

## Risici og begrænsninger

1. **Kildebelæg vokser med hver kørsel (skøn, ikke ændret).** `monitor.source_observation` får en ny række, hver gang et uændret faktum observeres igen. Det er verificeret lokalt med tre ens kørsler (1, 2 og 3 rækker). I produktionens seneste kørsel fik ca. 7.200 fakta en ny observationstid og dermed hver en ny række ved publiceringen (CELLAR 4.295, Law Tracker 2.105, Østrigs EU-database 501, RSS 176, WK-lister 102, ODA 10). Med 785 byte pr. række målt i PostgreSQL inklusive indekser er det ca. 5,6 MB pr. kørsel, ca. 2 GB pr. år ved én kørsel pr. dag. Det er det største skønnede bidrag til databasens vækst og større end besparelsen her. Det er ikke ændret, fordi kildebelæggene dokumenterer relevans, offentlighed og ændringer, og fordi webappen viser seneste observation. En løsning kunne være én række pr. uændret observation med første og seneste bekræftelse. Den kræver ejerens beslutning, en ny migration og en ændring af visningerne.
2. **Kildebelæg og entiteter sendes hele ved hver publicering.** Ved 30 dage var kildebelæggene 5,6 af 6,9 MB, ved 2 år 16,2 af 18,7 MB. Databasen skriver kun nye eller ændrede rækker.
3. **RSS-arkivet dominerer over tid.** I det syntetiske 2-årsarkiv fylder RSS-tabellerne 473,3 MB, og hele databasen 526,3 MB efter `VACUUM FULL`, uden checkpointkopierne. Det er over grænsen på 500 MB i Supabases gratisplan. Opbevaringstiden er uændret efter kravet. En databaseplan med plads til arkivet eller en kortere opbevaring kræver ejerens beslutning.
4. **En ændret sag gennemgås mod hele arkivet** over en eller flere kørsler. Det gælder også, når sagens emnekoder eller nøgleord ændres. Imens viser Kildestatus fremdriften.
5. **Fulgte dokumenter:** Den hidtidige projektion nåede visse forekomster af et nyfulgt dokument først i kørslen efter. Den nye gør det i samme kørsel. Efter den kørsel er resultatet ens (testet).
6. **Små arkiver:** Ved 30 dage læste en almindelig kørsel stadig næsten alle rækker i `rss_appearance` og `rss_payload` (23.464 og 22.568 rækker ifølge statistikken). Ved 2 år var det 1.589 og 797 rækker. Begge overførte under 0,5 MB.
7. **Danske udgaver:** Kun dokumenthoveder med et genkendt emnefelt (»Subject:«/»Vedr.:«) sparer den danske udgave. Kommissionens dokumenter fra CELLAR havde ikke et sådant felt i målingen og hentes på begge sprog som før.
8. **Gamle kopier:** Indtil de er roteret ud, indeholder de 6 ældre checkpoints fuld tekst. Det samme gælder Actions-artefakter i op til 30 dage og eksporterede filer.
9. **Hosted Supabase:** Migrationerne og den første kørsel er ikke afprøvet i hosted Supabase. CI installerer migrationerne på en database med `main`'s migrationer og importerer med denne grens kode.
