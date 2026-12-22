# Fase 6A.1 – webappens performance

Basen er `0938948` på `main`. Den tidligere fase 6A målte regionsafstand, lokal JWT-verifikation og router-cache. Fase 6E fandt planer, der voksede voldsomt ved mange møder, samt et manglende indeks på kildebelæg. Denne runde tester den nuværende kode, inklusive ændringer siden begge rapporter. [Fase 6A](phase-6a-report.md) · [Fase 6E](phase-6e-report.md)

## Database før og efter

PostgreSQL 17, samme syntetiske datasæt og rollen `authenticated` med RLS. Datasættet omfatter 10 sager, heraf én med 1.000 grunddokumenter, 3.000 versioner, 12.000 sprogposter, 480 dokumenthoveder, 1.500 møderegistreringer og 3.000 møde-dokumentrelationer. Tabellen viser medianen af syv gentagelser. `EXPLAIN (ANALYZE, BUFFERS)` køres for de samme forespørgsler på begge skemaer.

| Forespørgsel | Før, ms | Efter, ms |
|---|---:|---:|
| `monitor_my_cases`, alle nøgletal | 282,10 | 9,73 |
| `monitor_my_cases`, titler og brugernavn til menu/indstillinger | 1,34 | 1,74 |
| `monitor_versions`, første 400 versioner | 276,67 | 4,64 |
| `monitor_meeting_blocks`, første 400 blokke | 1.643,34 | 86,29 |
| `monitor_next_meetings`, de fulgte sager | 1.481,74 | 77,05 |
| `monitor_meeting_block_documents`, første 400 dokumentrelationer | 30,78 | 27,83 |
| `monitor_case_editions`, alle slags sprogposter, første side | 4,61 | 4,82 |
| `monitor_case_editions`, kun filer der kan publiceres, første side | 13,85 | 15,14 |
| `monitor_case_first_pages`, første 400 dokumenthoveder | 29,01 | 36,62 |
| `monitor_source_coverage`, sag og fælles | 2,19 / 1,82 | 4,58 / 3,80 |

Versionsplanen kasserede 2.997.000 rækker i et nested loop. Meeting-block-planen undervurderede antallet af accepterede relationer og beregnede den normaliserede organfamilie flere gange. Migrationen genbruger `monitor.accepted_relations` og lader PostgreSQL genbruge organfamilien for samme navn. Der er ingen ekstra indeks, tabeldata, materialiserede views eller vedligeholdelse ved indsamlerens skrivninger. `monitor_source_coverage` returnerede nul rækker i det syntetiske scenarie. Den måling siger kun lidt om et stort arkiv med kildebelæg, og viewet er bevaret. Forespørgslen på publicerede sprogposter er dyrere pr. side, men reducerer antallet af sider og bytes. Det samme dokumenthoved kan fortsat bidrage til titel, afsender, modtager og emne.

## Navigation og data

- Menu og indstillinger henter brugerens sagsnavne uden at beregne alle nøgletal. Oversigten henter fortsat nøgletal og genbruger mødeblokkene til næste møde og procedurefasen. Pausede sager beholder deres visning og kræver ingen opslag til aktive sagskort.
- Case-header, fase og aktiv fane genbruger én pagineret læsning af blokke pr. serveranmodning. Dokumentvisningen starter samtidig med headerens øvrige opslag. Møderne henter som udgangspunkt kun dokumentrelationer for de datoer, der kan åbnes på siden. Alle tidligere datoer er tilgængelige via den eksisterende visning.
- Dokumentvisningen bruger stadig hele sagens versionsindeks til korrekte tal, emner, sortering, mødegrupper og filtre. Appen springer et ubrugt ændringsopslag over, henter kun publicerede udgaver til rækkernes linkvalg, og henter uafhængige kildelinks parallelt. Den sender afledte titler og kompakte versioner til browseren. Den fulde detaljevisning med samtlige sprog, evidens og relationer læses ved åbning. De fælles dokumenthoveder er stadig nødvendige for at matche emnefiltrene på tværs af hele sagen. Viewet eller læsemodellen kan opdele dette arbejde på en anden måde i en senere fase, hvis yderligere profilering retfærdiggør det.
- Klikindikatoren og den eksisterende 30 sekunders router-cache er bevaret. Der er ingen delt cache af sagshoveder eller privat indhold. URL'erne med `?fane=` er bevaret, og brugerhandlingerne invaliderer fortsat router-cachen. Første besøg på hver fane kræver stadig et serveropslag. Tidligere Suspense-forsøg lagde en visningsforsinkelse på op til ca. 300 ms. Fuld forudindlæsning af alle sagsfaner ville øge forespørgslerne ved hvert besøg og er ikke aktiveret.

[Navmåleren](../tests/performance/navigation.py) registrerer synlig feedback, klar tilstand, Supabase-kald og overførte bytes. CI bygger begge revisioner, tester samme datasæt med simuleret 2 og 76 ms ekstra tid pr. rundtur og gemmer median og p90 pr. rute for første besøg og genbesøg. Den lokale måling bruger Chromium, PostgREST og GoTrue i en isoleret PostgreSQL-stak. Den lokale Auth-konfiguration bruger en symmetrisk testnøgle, så der kan være et ekstra Auth-kald i forhold til CI's lokale signaturkontrol med ES256. Målingerne omfatter ingen Vercel-kolde starter eller hosted pooler. Repoet placerer fortsat webfunktioner i `dub1`; den aktive produktionsregions runtime er ikke verificeret.

## Migrationsrækkefølge og roadmap

1. Gennemgå read-model-paritet og RLS på den syntetiske belastning og dataene fra det betroede fase 1B-checkpoint i den almindelige test-CI. Benchmarket sammenligner autentificerede snapshots for ni views før og efter migrationen.
2. Efter godkendelse kan `20261222000100_web_read_plans.sql` lægges efter eksisterende migrationer. Derefter kan webbranchen frigives normalt. Ændringerne til læseviews kan testes med den eksisterende webversion. Der er ingen afhængighed til produktionskørsels-PR'en.
3. Mål median og p90 under godkendte hosted forhold ved første klik, direkte kald og genbesøg. Skeln de almindelige menuskift fra en tung sag og fra faneskift. Supplér med Vercels kolde starter, Auth-kald og en case med stor kildehistorik, før den samlede produktionseffekt vurderes.

Rollback kan ske ved at rulle webændringen tilbage. Hvis SQL-planerne også skal rulles tilbage, opret en ny kompenserende migration med de tidligere definitioner af `monitor_versions` og `monitor_meeting_registrations` fra `20261202000400_meeting_blocks.sql` og `monitor_meetings` fra `20261129000200_read_api.sql`, alle med `CREATE OR REPLACE VIEW` og deres eksisterende `security_invoker`. Anvend SQL og web som ordinære godkendte releases. Datagendannelse er ikke nødvendig.
