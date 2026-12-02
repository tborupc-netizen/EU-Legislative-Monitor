# Accepttest – mødekonsolidering (fase 6E/7A)

Mødeoversigten viser nu **én samlet mødeblok pr. lovgivningssag og kalenderdato**. Kilderegistreringer fra EU Law Tracker, CELLAR, Rådets RSS, Rådets mødesider og Østrigs parlament bevares uændret og hver for sig i databasen og vises som underoplysninger i blokken. Konsolideringen ligger ét sted, i databasen, og bruges af alle dele af appen og af notifikationerne. [Migration](../supabase/migrations/20261202000400_meeting_blocks.sql) · [Webhjælpere](../web/lib/meeting-blocks.ts) · [Mødefanen](../web/components/meetings.tsx) · [Scenarietest](../tests/postgres/test_meeting_blocks.py) · [Konsistenstest](../tests/phase3/consistency.py) · [Hovedrapport](phase-6e-report.md)

## Resultat

| Krav | Resultat |
|---|---|
| Én blok pr. sag og dato | **Bestået.** Nul gentagne datoblokke i databasen og i brugerfladen for alle fem kontrolsager og den syntetiske belastningssag. |
| Ingen tabte relationer | **Bestået.** Antallet af møde-dokumentrelationer og mødetilknyttede versioner er det samme før og efter for alle sager. |
| Kildebelæg bevaret | **Bestået.** Hver kilderegistrering og hver kilde pr. registrering findes i blokkens detaljer. Ingen kildedata er ændret eller slettet. |
| »Mulig dublet« fjernet | **Bestået.** Mærket findes ikke længere i koden, og browsertesten kontrollerer, at det ikke vises. |
| De 14 obligatoriske scenarier | **Bestået** som PostgreSQL-tests (15 tests inkl. en samlet kontrol af tabte relationer). |
| Samme model overalt | **Bestået.** Mødefane, mødedatoer i dokumentoversigten, dokumentdetaljer, sagens næste møde, sagskortene, søgefilteret og notifikationerne læser blokkene. |

## Model

Databasen har tre nye views og én ny funktion. Ingen eksisterende tabel er ændret.

| Objekt | Indhold |
|---|---|
| `monitor.meeting_block_id(sag, dato, møde)` | Den stabile blokidentitet `sag@dato`. Et møde uden dato får `sag@undated:<møde-id>` og lægges aldrig sammen. Identiteten er den samme ved hver kørsel. |
| `public.monitor_meeting_registrations` | Hver accepteret sag-møde-registrering med normaliseret organ (`body_family`), kildefamilier, flyttede datoer, dagsordenspunkter og om registreringen er en procedurehændelse eller et møde. |
| `public.monitor_meeting_blocks` | Én række pr. sag og dato: datointerval, stærkeste sikkerhedsgrad, status, antal registreringer og organer samt registreringerne som JSON grupperet pr. organ. |
| `public.monitor_meeting_block_documents` | Hver dokumentversion én gang pr. blok, med stærkeste dokumentrelation og de registreringer, der nævner den. |

**Organer.** `monitor.body_family` normaliserer organnavne før sammenlægningen: »Working party« (Law Tracker), »WP on Competitiveness and Growth (Public Procurement)« (RSS) og »Working Party on Competitiveness and Growth (Public Procurement)« (Østrigs parlament) bliver samme familie. Tyske navne fra Østrigs parlament (»Gruppe "Zollunion"«, »Ausschuss der Ständigen Vertreter (AStV) - 1. Teil«) og RSS-præfikserne »(Poss.)« og »Tbc_Poss.« genkendes. En generisk betegnelse lægges kun sammen med et specifikt organ af samme slags, hvis der er præcis ét sådant organ den dag.

**Forskellige organer samme dag.** En arbejdsgruppe og Coreper samme dag vises som én datoblok med to organer. Hvert organ har sine egne registreringer, sin egen sikkerhedsgrad og sine egne dokumentrelationer. Brugerfladen siger udtrykkeligt, at organerne er registreret hver for sig. Der påstås ikke, at det er samme fysiske møde.

**Sikkerhedsgrad.** Blokkens sikkerhedsgrad er den stærkeste registrerings. Hver registrering og hver dokumentrelation beholder sin egen. En bekræftet registrering gør derfor ikke en mulig Coreper-registrering samme dag bekræftet. Standardvisningen viser blokke med bekræftet behandling; »Vis også mulige møder« viser alle.

**Procedurehændelser.** En registrering, der alene stammer fra EU Law Trackers eller CELLARs procedurehændelser, er mærket »Procedurehændelse«. Der vises intet mødenummer, ingen mødeside og ingen dagsorden, som kilden ikke har. En blok med kun procedurehændelser har `meeting_evidence = false`.

**Status.** En blok er aflyst, når alle dens registreringer er aflyst. En aflyst registrering på en dag med et afholdt møde vises som underoplysning. En flyttet registrering viser den tidligere dato (fra ændringshændelsen `meeting_moved`). Et møde over flere dage beholder sin slutdato; Rådets mødesider giver nu slutdatoen for fx »9-10 December 2026«.

**Notifikationer.** En ny kilde til en kendt mødedato giver ikke en ny »Nyt bekræftet møde«. To nye kilder til samme nye dato i samme kørsel giver én. Testen fejler uden logikken (3 mod 1 punkt). [Test](../tests/postgres/test_production.py)

## De 14 scenarier

Alle kører mod en rigtig PostgreSQL-database med alle migrationer og importerer syntetiske registreringer gennem den almindelige import.

| # | Scenarie | Forventet | Test |
|---|---|---|---|
| 1 | Samme sag og dato i tre kilder | Én blok | `test_01_three_sources_same_case_and_date_are_one_block` |
| 2 | To møde-id'er for samme behandling | Én blok med begge kilder | `test_02_different_meeting_ids_for_one_treatment_keep_both_sources` |
| 3 | 5 dokumenter i én kilde, 3 andre i en anden | 8 unikke dokumenter | `test_03_and_04_…` |
| 4 | Samme version i flere kilder | Ingen dublet | `test_03_and_04_…` |
| 5 | To revisioner | Ét grunddokument, to versioner | `test_05_two_revisions_are_one_base_with_both_versions` |
| 6 | Bekræftet og mulig samme dato | Én blok, sikkerhedsgrad pr. relation | `test_06_confirmed_and_possible_on_one_date_keep_their_own_levels` |
| 7 | Arbejdsgruppe og Coreper samme dag | Én datoblok, to organer, egne relationer | `test_07_working_party_and_coreper_same_day_are_one_block_with_two_bodies` |
| 8 | Samme arbejdsgruppe, to datoer | To blokke | `test_08_same_body_on_two_dates_are_two_blocks` |
| 9 | To sager på samme møde | Vist under begge | `test_09_one_meeting_for_two_cases_appears_under_both` |
| 10 | Flyttet og aflyst møde | Korrekt status og historik | `test_10_moved_and_cancelled_meetings`, `test_10b_…` |
| 11 | Procedurehændelse uden mødebelæg | Intet opfundet møde | `test_11_a_procedure_event_does_not_invent_a_meeting` |
| 12 | Møde uden sikker dato | Ingen sammenlægning | `test_12_undated_registrations_are_never_merged` |
| 13 | Gentagen indsamling | Ingen ny dublet eller hændelse | `test_13_repeated_collection_adds_no_block_and_no_change` |
| 14 | Ny kilde tilføjer dokument | Vises på eksisterende blok | `test_14_a_new_source_adds_a_document_to_the_known_block` |

`test_no_relation_is_lost_by_consolidation` kontrollerer desuden, at summen af registreringer i blokkene og antallet af møde-dokumentrelationer er det samme før og efter.

## Faktisk måling

`python -m scripts.monitor.acceptance meetings --database <lokal database> --output …` læser views'ene direkte. »Før« er de oprindelige kilderegistreringer og relationer (`monitor_meeting_registrations`, `monitor_meeting_documents`); »efter« er blokkene. Den tidligere brugerflade viste én række pr. registrering.

### Produktionens frosne checkpoint (1. december kl. 11.28 UTC)

| Sag | Kilderegistreringer | Unikke datoer | Blokke | Sammenlagte registreringer | Blokke med flere organer | Gentagne datoblokke | Relationer før / efter | Mødetilknyttede versioner før / efter | Tabte kildebelæg |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Udbud 2026/0265(COD) | 57 | 38 | 38 | 19 | 15 | 0 | 47 / 47 | 27 / 27 | 0 |
| AI 2021/0106(COD) | 1 | 1 | 1 | 0 | 0 | 0 | 2 / 2 | 2 / 2 | 0 |
| Told 2023/0156(COD) | 65 | 62 | 62 | 3 | 2 | 0 | 101 / 101 | 86 / 86 | 0 |

I udbudssagen viste den tidligere mødefane 16 datoer flere gange, fx 3. december 2026 tre gange (Law Tracker med ankeret 20. november, CELLAR og RSS-mødet 147833). Nu er det én bekræftet blok for Konkurrenceevnerådet med alle tre registreringer i detaljerne.

### Efter fase 6E-indsamlingen

Slutcheckpointet fra accept-indsamlingen (afsnit 2 i [dokumentrapporten](document-coverage-acceptance.md)), gendannet i en lokal Supabase-database, 2. december. [Måledata](data/phase-6e-meetings.json)

| Sag | Kilderegistreringer | Unikke datoer | Blokke | Sammenlagte registreringer | Blokke med flere organer | Gentagne datoblokke | Kun procedurehændelser | Relationer før / efter | Mødetilknyttede versioner før / efter | Kildebelæg før / efter |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Udbud 2026/0265(COD) | 70 | 41 | 41 | 29 | 15 | 0 | 0 | 82 / 82 | 34 / 34 | 79 / 79 |
| AI 2021/0106(COD) | 51 | 48 | 48 | 3 | 1 | 0 | 0 | 92 / 92 | 89 / 89 | 52 / 52 |
| Told 2023/0156(COD) | 111 | 80 | 80 | 31 | 6 | 0 | 10 | 193 / 193 | 136 / 136 | 149 / 149 |
| ECF 2025/0555(COD) | 106 | 64 | 64 | 42 | 37 | 0 | 16 | 285 / 285 | 164 / 164 | 161 / 161 |
| Data Act 2022/0047(COD) | 39 | 38 | 38 | 1 | 0 | 0 | 0 | 60 / 60 | 56 / 56 | 39 / 39 |

Nul gentagne datoblokke og nul tabte relationer, versioner eller kildebelæg i alle fem sager. Østrigs sessioner og dagsordener gav mange nye registreringer, som nu lægges sammen med Law Tracker, CELLAR og RSS på samme dato: i ECF-sagen 106 registreringer på 64 datoer, heraf 37 dage med flere organer (fx Ad hoc-gruppen og Coreper samme dag). Uden konsolideringen ville mødefanen have vist 42 ekstra rækker for allerede viste datoer i ECF-sagen, 31 i toldsagen og 29 i udbudssagen.

| Sag | Blokke: bekræftet / sandsynlig / mulig |
|---|---|
| Udbud | 11 / 1 / 29 |
| AI | 28 / 20 / 0 |
| Told | 44 / 10 / 26 |
| ECF | 56 / 4 / 4 |
| Data Act | 19 / 19 / 0 |

Standardvisningen viser kun blokke med en bekræftet registrering; »Vis også mulige møder« viser resten. Mødefanen og databasen gav samme blokke for alle fem sager i browsertesten ([konsistens](data/phase-6e-ui-consistency.json)); hvert grunddokument blev vist én gang, og ingen dato gik igen.

## Store datamængder

Den syntetiske sag 2099/0001(COD) har 1.000 grunddokumenter, 3.000 versioner, 1.500 mødeposter på 600 datoer og 3.000 møde-dokumentrelationer. [Fixture](../tests/phase3/load_fixture.sql)

| Kontrol | Resultat |
|---|---|
| Blokke i database / brugerflade | 1.050 / 1.050 (1.500 registreringer, 1.050 unikke datoer), ingen gentagne datoer |
| Dokumentrelationer i blokkene | 3.000 før og efter; i brugerfladen manglede 0 grunddokumenter i nogen blok |
| Svartid før rettelse | `monitor_meeting_documents` 26–29 s og `monitor_meeting_block_documents` 28–31 s (planneren estimerede én række og lavede en løkke over 3.000 × 3.000) |
| Svartid efter rettelse | 11 ms og 20 ms. Mødeblokkene 256 ms for 1.500 registreringer. Det eksisterende view giver de samme 150 rækker som før på produktionsdata. |
| Mødefanen med alle 1.050 blokke | Indlæst på 4,7 s lokalt (alle tidligere møder udfoldet). Standardvisningen viser de 25 seneste tidligere møder. |
| Faste grænser | De tidligere grænser på 1.000 møder og 2.000 relationer er erstattet af paginering i sider af 400 (under PostgREST's grænse på 1.000 rækker). |
