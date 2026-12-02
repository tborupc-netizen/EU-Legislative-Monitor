# Fase 6E og 7A – dokumentdækning, mødekonsolidering og samlet accepttest

Fasen har rettet de kritiske fejl i indsamlingen fra Østrigs parlaments EU-database, udvidet søgningen med sessioner og dokumenthenvisninger, integreret Rådets offentlige WK-lister i den daglige indsamling, samlet møderne til én blok pr. sag og dato i hele appen og gennemført en accepttest med fem kontrolsager mod et uafhængigt, fastlåst referencegrundlag. [Dokumentdækning](document-coverage-acceptance.md) · [Mødekonsolidering](meeting-consolidation-acceptance.md) · [Kildeobservationer](data-sources.md) · [Idriftsættelse](production-setup.md) · [Fase 6D](phase-6d-report.md)

**Kort fortalt.** Østrig-adapteren taber ikke længere opgaver og kan genoptage historisk indsamling. Rådets offentlige WK-lister indgår nu i den daglige indsamling, og møderne vises som én blok pr. sag og dato i hele appen. På samme frosne datagrundlag genfinder 6E alle uafhængigt verificerede referencer for AI (175), Data Act (126) og told (2). For udbud genfindes 18 af 20; de to manglende poster er dagsordenen CM 4853/2026 (og dens REV 1), som kun findes på en side, robots-reglerne udelukker. Den manuelle præcisionsgennemgang fandt ingen forkerte bekræftede relationer. Accepttesten afslørede elleve fejl, som er rettet og dækket af tests (afsnit 11), blandt dem tre i reglerne for links og et manglende databaseindeks, der fik oversigten til at overskride tidsgrænsen. **Fuldstændig dokumentdækning kan ikke påvises:** Rådets register er ikke tilgængeligt på tilladte vilkår, LIMITE-mærkede WK-lister hentes ikke, og ECF har intet uafhængigt referencegrundlag. Intet er aktiveret i produktion; de tre nye migrationer og variablerne kræver godkendelse (afsnit 9).

| Område | Resultat | Rapport |
|---|---|---|
| Genfinding | AI 175/175, Data Act 126/126, told 2/2, udbud 18/20, ECF ikke målbar | [Dokumentdækning](document-coverage-acceptance.md) |
| Præcision | Bekræftet 115/116 relevante (1 usikker); sandsynlig 66 relevante og 30 usikre dagsordensversioner; ingen påvist forkert | [Dokumentdækning](document-coverage-acceptance.md#5-præcision) |
| Møder | 0 gentagne datoblokke, 0 tabte relationer, versioner eller kildebelæg i alle fem sager | [Mødekonsolidering](meeting-consolidation-acceptance.md) |
| Brugerflade mod database | Fuld overensstemmelse for de fem sager og den syntetiske sag med 1.000 grunddokumenter | Afsnit 10 og 11 |

## 1. Udgangspunkt

Arbejdet bygger på `main` efter PR #13 (merge `d22bdd2`); PR #14 (`2a2d75e`) er senere flettet ind. Produktionsbaselinen er det frosne checkpoint fra workflowkørsel 46636730163 (1. december 2026 kl. 11.28 UTC, `monitor.sqlite` sha256 `884f0ba0…`), samme grundlag som fase 6B–6D. Begge migrationer fra fase 6C og 7 (`20261201000600_document_rss.sql`, `20261202000100_first_pages.sql`) blev installeret i det permanente projekt 2. december kl. 11.44 UTC af workflowkørsel 46874195361 (verifikation uden afvigelser). Østrig-adapteren, registeret og RSS-udvidelsen var slået fra eller ikke kørt i produktion; se afsnit 9.

## 2. Rettelser i Østrigs EU-database-adapter

De seks risici i opgaven blev verificeret i koden fra fase 6D og er rettet. [Adapter](../scripts/monitor/sources/parlament_at.py) · [Tests](../tests/test_parlament_at.py)

| Risiko i fase 6D | Verificeret årsag | Rettelse |
|---|---|---|
| Historisk søgning markeret som gennemført, før dokumentsiderne var hentet | En søgning fik `complete=1`, når alle resultatsider var læst, også når rækkernes sagssider var udskudt af budgettet | Søgninger har nu tilstandene *planlagt*, *delvis*, *ufuldstændige resultater*, *dokumentsider afventer*, *dokumentsider behandlet* og *afsluttet*. En søgning bliver først afsluttet, når hver række er behandlet for den pågældende sag |
| Dokumenter overses permanent ved opbrugt budget | Udskudte rækker blev ikke gemt; ældre år blev ikke søgt igen | Hver fundet række gemmes straks i køen (`parlament_at_pending`) og bevares, også når et senere kald fejler |
| Historiske søgninger genbesøges ikke | Et afsluttet år blev aldrig søgt igen | Afsluttede søgninger og behandlede dokumenter genbesøges efter 30 og 90 dage (indstillelige) |
| Cachede sider på tværs af sager | »Set«-markeringen var global pr. sagsside, så en sag 2 sprang en side over, som sag 1 havde læst | Behandling registreres pr. sag og side. En kompakt cache af tolkede sider deles, men hver sag vurderer siden selv |
| Ældre dokumenter genkontrolleres ikke | Kun ændret søgerække gav ny læsning | Ændret række (mærkning, version, titel) giver ny læsning; derudover rullende genbesøg |
| Én stor sag bruger hele budgettet | Sagerne blev kørt i rækkefølge | Fair rundgang: én forespørgsel pr. sag pr. runde. Den løbende overvågning (aktuelt år og måned) bruger højst halvdelen af budgettet, resten går til historik |

Køen ligger i checkpointet (tabellerne `parlament_at_tasks`, `parlament_at_pending`, `parlament_at_item_cache`, `parlament_at_alias`) og skrives **i samme SQLite-transaktion som de fakta, den har givet** (`Store.apply(batch, hook=…)`). Checkpointet publiceres i samme PostgreSQL-transaktion som data. En afbrudt kørsel efterlader derfor hverken halve fakta eller en kø, der er længere end data. Importen publicerer køens status til den nye tabel `monitor.collection_queue`, og **Kildestatus** viser »Afsluttet inden for søgegrundlaget« først, når ingen søgning eller dokumentside er åben.

**Fejl fundet under accepttesten.** Den første accept-kørsel viste, at 40 af 64 sessionssøgninger aldrig blev afsluttet. WFP_031 tæller alle rækker, også Østrigs egne mødereferater (type EUSV, ikke rådsdokumenter), som adapteren springer over, og samme dokument kan stå ved to sessioner i måneden. Fuldstændigheden kontrolleres nu mod antallet af læste rækker, som gemmes pr. søgning (ny kolonne `rows_read`, tilføjes ældre checkpoints). Efter rettelsen var alle fem sagers historik afsluttet efter første kørsel.

Testene dækker meget små budgetter (3–4 forespørgsler) med to sager, afbrudt kørsel uden commit, fejl på side 2 af en søgning, ufuldstændig paginering (kilden angiver flere poster end siderne giver), en sagsside med to sager, ændret søgerække, dagsorden, sessionssøgning og tilbageholdte rækker. Testen med små budgetter kontrollerer efter hver kørsel, at ingen afsluttet søgning har åbne rækker.

## 3. Udvidet søgning i EU-databasen

**Søgegrundlag.** Ud over sagsnummer, COM-henvisning og den karakteristiske titelfrase søges nu også den officielle korttitel i parentes (fx »Data Act«, »Public Procurement Act«). Søgeord fra sagens konfiguration bruges som hidtil. Der er ingen sagsspecifik kode.

**Sessioner (WFP_031).** Formularen er verificeret 2. december: organkode (`EUST`), måned (`JAMO`) og `TOPLUS` giver alle dokumenter til et organs møder i måneden med mødedatoen i kolonnen `Datum`. Når en bekræftet eller sandsynlig sagsside angiver en session, søges organets måned. Rækker fra sessioner, hvor sagen ikke vides behandlet, holdes tilbage (`held`) og genåbnes, hvis et senere sagsdokument nævner sessionen. Coreper og ministerråd søges ikke måned for måned (de har mange sager pr. møde). WFP_032 (emnekode og organ) blev afprøvet, men bruges ikke: den giver ikke mødedato, og emnekoder er for brede til at afgrænse en sag.

**Henvisninger.** Fra bekræftede og sandsynlige sagssider følges `agenda` (små dagsordener med højst fem henvisninger), `reference`, `referenced`, `council`, `proposal` og (fra bekræftede sider) `samesession`, med højst dybde 2, højst 40 nye links pr. side og én kø-post pr. sag og side (deduplikering og cyklusbeskyttelse). `samemat` giver som hidtil versioner og sprog.

**Sagstilknytning.** En fælles arbejdsgruppe, emnekode, dokumenthenvisning eller dato er aldrig alene nok til en bekræftet relation:

| Niveau | Belæg |
|---|---|
| Bekræftet | Sagsnummer under »Interinstitutionelle Dossiers«, sagsnummer i titlen, eksakt version kendt fra anden kilde, eller en officiel dagsorden (CM), der lister et dokument, som er bekræftet for sagen |
| Sandsynlig | Den karakteristiske titelfrase eller første søgeord i titlen, eller siden angiver et bekræftet sagsdokument som sit Kommissionsforslag (`proposal`) |
| Mulig | Andet søgeord i titlen, eller siden henviser til et bekræftet sagsdokument (ikke blot til en dagsorden) |

Begrundelsen gemmes i belægget og vises i dokumentdetaljerne.

**Rettet efter præcisionsgennemgangen.** Den manuelle gennemgang af den første fulde accept-kørsel (afsnit 11) fandt tre fejl i reglerne for links:

1. En side regnedes for sagens, når en *anden* version i dens versionsliste var bekræftet. WK 283/2026 REV 5 (en oversigt over sektorlovgivning med udbudsregler) er med rette bekræftet via CELLAR og Law Tracker, men siden for januar-versionen blev derefter fulgt til arbejdsgruppens møder i januar og marts. Nu gemmes resultatet for sidens *egen* version, og kun det bruges til kendte versioner, sessionssøgninger og videre links.
2. Links peger på grunddokumenter, så tidligere versioner fra før forslaget arvede relationen. En side dateret før sagens Kommissionsforslag knyttes nu aldrig til sagen alene gennem links. Eksakte belæg (sagsnummer, eksakt version) påvirkes ikke.
3. Reglerne »fordelt til en session, hvor sagen blev behandlet« og »henvist til fra et sagsdokument« gav 75 mulige relationer (70 og 5), hvoraf udsnittet hovedsageligt var andre punkter fra samme arbejdsgruppe: WCO-holdninger i toldgruppen, digitale partnerskaber og BEREC i telekomgruppen, formandskabsprogrammer i udbudsgruppen. Reglerne er fjernet; i alt faldt de mulige relationer fra 92 til 12, mens bekræftede (630) og sandsynlige (365 → 364) var uændrede. Links følges stadig, men en fulgt side bliver kun sagens på eget belæg. En henvisning til en dagsorden (CM) tæller ikke længere som en henvisning til et sagsdokument.

**Møder fra sessioner.** En officiel dagsorden, der lister et bekræftet sagsdokument, bekræfter sagens behandling på den session. Et bekræftet eller sandsynligt sagsdokument, som kilden har tilknyttet en session, gør behandlingen sandsynlig; selve dokument-session-tilknytningen er eksplicit i kilden og registreres som bekræftet. En dokumentdato opretter aldrig et møde. Dette ændrer fase 6D's mere forsigtige regel (mødedatoer kun som metadata) i overensstemmelse med opgavens afsnit 10.

## 4. WK-lister

Rådets offentlige noter »List of working papers (WK) distributed in …« opdages automatisk i CELLAR (én SPARQL-forespørgsel, 278 lister 2017–2025), i det bevarede RSS-arkiv, blandt allerede indsamlede fakta og (når den er slået til) i Østrigs EU-database. LIMITE-mærkede lister registreres, men hentes aldrig. Offentlige lister læses fra `data.consilium.europa.eu` i hukommelsen; kun rækkerne gemmes. Lister for sagernes egne arbejdsgrupper (navne fra EU Law Tracker og sagens bekræftede møder) fra sagens eget år læses først, derefter lister fra sagernes periode, nyeste først. I accept-indsamlingen opdagede CELLAR 278 lister og Østrigs database yderligere 771 (i alt 1.049, heraf 24 LIMITE-mærkede). [Modul](../scripts/monitor/sources/wk_lists.py) · [Tests](../tests/test_wk_lists.py)

**Fejl fundet under accepttesten.** Søgningen efter lister i Østrigs EU-database havde sit eget budget på 3 forespørgsler. Søgningen for 2021 har tre resultatsider, så budgettet sluttede på side 3 i hver kørsel; næste kørsel startede igen på side 1, og rækkerne fra side 1–2 blev ikke gemt. Told- og telekomlisterne (som CELLAR ikke har) blev derfor aldrig opdaget – præcis den risiko, opgaven beskrev for Østrig-adapteren. Søgningen fortsætter nu på næste side i næste kørsel (kolonnerne `next_page` og `rows_read` i `wk_at_searches`), og rækkerne fra hver læst side bruges med det samme. WK-resultatet angiver desuden, hvor mange ulæste lister der nævner en af sagernes arbejdsgrupper (`backlog`).

Samme kørsel viste, at rækkefølgen var forkert for udbudssagen. EU Law Tracker kalder arbejdsgruppen »Working Party on Competitiveness and Growth«, og prioriteringen fjernede parentesen. Dermed kom 35 lister for andre konfigurationer (Internal Market, Ecodesign, Attachés) først. Arbejdsgruppens udtryk tages nu fra Law Tracker og fra sagens bekræftede møder, og den hyppigste konfiguration bruges (»Public Procurement« 8 gange mod det generelle navn 1 gang; »Customs Union« uden parentes 41 gange). En liste regnes kun for sagens egen arbejdsgruppe fra sagens eget år. Det påvirker kun rækkefølgen af læsningen, aldrig en relation.

**Parseren.** Den tekstbaserede parser fra fase 6D antog, at nummerlinjen var første linje i cellen. Målingen viste tre layouts: top-, bund- og midterjusteret. I bundjusterede lister (ST 5530/23, 5635/23) står nummeret på cellens sidste linje; den gamle parser satte de foregående linjer på nabo-rækken, fx fik WK 15129/2022 REV 2 titlen »- Final version Data Act Regulation: correspondence table for the«. Den nye parser bruger ordkoordinater (`pdftotext -bbox`): inden for en celle er linjeafstanden konstant (11,5–13,4 pt), mellem celler større (cellepolstring, +0,5 til +4 pt). Hver gruppe med præcis én reference er en sikker celle. Grupper med flere referencer fordeles efter dokumentets eget layout, målt på dets sikre celler; en midterjusteret fordeling accepteres kun, når de rekonstruerede celler passer præcist. Ellers bruges kun nummerlinjen, og rækken mærkes tvetydig. Flersidede tabeller, sideskift i en celle og versionsbetegnelser som »ADD 1 REV 2« håndteres.

**Ombrudte referencer.** Accept-kørslen viste lister, hvor selve referencen brydes inden for referencekolonnen: »WK 17198« / »2023 INIT« (ST 12845/24), »WK 2072 2024« / »INIT« – også hen over et sideskift (ST 13642/24, digital euro) – og »WK 14268 2023 REV« / »1« (ST 6555/24, som fase 6D rapporterede som ufortolket). En reference, der er afskåret til venstre for datokolonnen, fuldendes nu med næste linjes ord i referencekolonnen. Den gamle parser gav desuden tre nabo-rækker i ST 6555/24 en løs linje fra den afskårne række (fx »… (WK 13799/23) 1 Regulation (ST 14464/23)«); det er rettet. En reference helt uden version (ST 9148/25: »WK 10910 2024 04/09/2024«) rapporteres som ufortolket og gættes ikke; den afgrænser stadig sin egen celle, så teksten ikke havner hos en nabo. Tabeller uden kolonneoverskrift og overskriften »Ref. No.« genkendes. På de syv øvrige tidligere kontrollerede lister giver den nye parser nøjagtig de samme rækker. Lister, der ikke gav rækker, læses igen, når parserversionen er nyere (ny kolonne `wk_lists.parser`).

| Liste | Layout | Rækker | Sikre celler | Ufortolkede | Rækker der nævner AI-forordningen, før / nu |
|---|---|---:|---:|---:|---:|
| ST 7921/21 | midte | 308 | 308 | 0 | 0 / 0 |
| ST 11378/21 | midte | 646 | 646 | 0 | – / 8 |
| ST 6172/22 | top | 264 | 264 | 0 | 42 / 43 |
| ST 5530/23 | bund | 659 | 659 | 0 | 23 / 46 |
| ST 5635/23 | bund | 756 | 756 | 0 | 23 / 65 |
| ST 5446/24 | top | 489 | 489 | 0 | 2 / 2 |
| ST 6555/24 | top | 511 | 509 (+2 fordelt efter layout) | 0 (før 3) | 2 / 2 |
| ST 13642/24 (digital euro) | top | 39 | 39 | 0 (før: 0 rækker) | – |
| ST 12845/24 (legetøj) | top | 10 | 10 | 0 (før: 0 rækker) | – |
| ST 11462/23 (told) | top | 72 | 72 | 0 | – |

»Før« er fase 6D's kandidater (kun tekst på nummerlinjen). Det kontrollerede udvalg i testene genskaber geometrien for de tre layouts; et udvalg af reelle rækker i hvert layout er kontrolleret mod koordinatudskrifterne (fx WK 13640/2022, WK 8363/2021, WK 786/2021, WK 8930/2024 REV 1).

**Sagstilknytning fra lister.** Rækkens egen celle er belægget. Sagsnummer i cellen giver bekræftet; den karakteristiske titelfrase eller sagens første søgeord eller officielle korttitel giver sandsynlig; andre søgeord mulig. En liste, der er udarbejdet for ét forslag (titel »Proposal for … – list of working papers« med ét interinstitutionelt sagsnummer på forsiden), bekræfter sine rækker for den sag. Arbejdsgruppen alene giver aldrig en relation. Listerækker er belæg for, at WK-dokumentet findes, med dato og emne, også når indholdet ikke er offentligt.

## 5. Rådets RSS-feeds

Den udvidede indsamling fra fase 6C henter 43 dokumentfeeds (22 engelske, 21 danske) hver fjerde time i `document-rss.yml` (`47 */4 * * *`, tidsgrænse 12 minutter), kun når repository-variablen `MONITOR_RSS_ENABLED` er `true`. [Workflow](../.github/workflows/document-rss.yml) · [Indbakke](../scripts/backend/rss_inbox.py)

**Observeret i produktion.** Workflowen blev aktiv 1. december kl. 15.47 UTC. Den første planlagte kørsel startede først 2. december kl. 14.10 UTC (planlagt 12.47) og blev **sprunget over**: variablen er ikke sat til `true`. RSS-indsamlingen har derfor endnu ikke kørt i produktion. Planlagte GitHub-kørsler kom 1–19 timer forsinket eller slet ikke (afsnit 9).

**Opbevaring.** Fulde feedposter (`monitor.rss_appearance` med payload) slettes 365 dage efter, at posten forsvandt fra feedet. Fasen tilføjer `monitor.rss_document_index` (migration `20261202000500`): én kompakt række pr. dokumentversion, så en sag, der tilføjes senere, stadig kan matches mod dokumenter, hvis fulde post er udløbet. PostgreSQL-testen kontrollerer, at indekset overlever sletningen. Lokalt målt efter accepttesten: 20.639 indeksrækker (10 MB), payload 11 MB og forekomster 8 MB, i alt ca. 29 MB.

**Vurdering.** Feedvinduerne dækker 2–4 uger (LD 500 poster), så hver fjerde time er rigeligt til ikke at tabe poster; kadencen giver aktualitet og koster seks korte kørsler i døgnet. RSS alene kan ikke erstatte sagsnummersøgning: kun få poster nævner et sagsnummer. På 6C+6D-niveauet gav samme RSS-snapshot 101 match for udbud, 106 for told, 36 for ECF, 10 for AI og 0 for Data Act (afsluttet før feedvinduet).

## 6. Andre kilder

Alle prøveudlæsninger 2. december er dokumenteret i [kildeoversigten](data-sources.md).

| Kilde | Prøve | Beslutning |
|---|---|---|
| Europa-Parlamentets Open Data API | Procedure og begivenheder for 2023/0156 | Ingen rådsdokumentnumre. Ikke integreret. |
| Legislative Observatory | Sidens rådsdokumenter for de fem sager | Kun slutakter (PE-CONS) og Rådets holdning, som allerede findes via andre kilder. Bruges som uafhængig reference, ikke integreret. |
| Folketingets ODA | Søgning på sagsnummer og samlenotater | 0 dokumenter med sagsnummeret; samlenotater til rådsmøder er dansk berigelse uden rådsdokumenter. Ikke integreret (prioritet 2 i kravspecifikationen). |
| IPEX | Dokumentside for COM(2023) 258 | JavaScript-app uden data i svaret. Ikke integreret. |
| CELLAR | WK-lister | Integreret (afsnit 4). |
| EuroVoc | – | Ikke afprøvet; emnekoder giver ikke sagsafgrænsning (jf. WFP_032). |
| Rådets register | – | Forbliver deaktiveret (robots.txt og browserkontrol). |
| Rådets mødesider | `robots.txt` og mødesiden for 3. december, 2. december ca. kl. 15.20 UTC | HTTP 403 »Browser check«; tidligere målt `Disallow: /`. Ikke integreret; mødesidernes dagsordenslinks (fx CM 4853/2026) kan derfor ikke hentes. |

## 7. Offentlighedsstatus og fuldtekst

Fasen fandt, at LIMITE-mærkningen kun lå i søgeteksten og **ikke blev vist** i appen. En ny kolonne `monitor.version.markings` og feltet `markings` i `monitor_versions` viser nu mærkningen separat i dokumentlisten, versionsrækkerne og dokumentdetaljerne med forklaringen, at den ikke i sig selv angiver offentlighed. Importeren skriver kolonnen kun, når migrationen er installeret. Dokumentets eksistens (kildebelæg), mærkning, Rådets offentlighedsstatus (pr. version og sprog), visning hos andre (Østrigs »fil vist« som svag angivelse uden link) og tekniske downloadfejl (`download_error`/`extract_error`) holdes adskilt som hidtil; LIMITE sidestilles aldrig med ikke-offentlig.

Efterslæbet af offentlige filer behandles nu med bekræftede sagsdokumenter og nyeste år først (stadig fordelt mellem sager). Accept-kørslen viste, at CELLAR svarer HTTP 406 på `Accept: application/pdf` for PDF/A-filer (`application/pdf;type=pdfa2a`); fire offentlige filer fejlede derfor teknisk. Anmodningen accepterer nu også et lavt prioriteret jokertegn, og udtrækket kræver fortsat PDF-signaturen. I det frosne checkpoint afventede 51 offentlige DA/EN-filer (AI 28, told 15, udbud 8).

## 8. Mødekonsolidering

Se [mødeacceptrapporten](meeting-consolidation-acceptance.md). Kort: én blok pr. sag og dato, organer som underoplysninger, sikkerhedsgrad pr. relation, kilderegistreringer uændrede, procedurehændelser markeret, samme model i hele appen og i notifikationerne, 15 PostgreSQL-scenarietests.

## 9. Produktionsdrift

Kontrolleret 2. december uden privilegeret adgang (repositoriets GitHub-API og workflowlogs). Repository-variabler kan ikke læses med sessionens adgang; deres værdier er udledt af workflowenes adfærd.

| Punkt | Status | Belæg |
|---|---|---|
| `20261201000600_document_rss.sql`, `20261202000100_first_pages.sql` | Installeret i det permanente projekt | Workflowkørsel 46874195361, 2. december kl. 11.44 UTC, verifikation uden afvigelser |
| `20261202000400_meeting_blocks.sql`, `…000500_rss_document_index.sql`, `…000600_source_observation_relation.sql` | Ikke installeret (kræver godkendelse) | Nye i denne PR; alle additive. Webappen fra PR'en kræver dem |
| `MONITOR_RSS_ENABLED` | Ikke `true` | `document-rss.yml` blev sprunget over kl. 14.10 UTC |
| `MONITOR_AT_MODE` | Ikke aktiv i produktion | Produktionskørslerne 1.–2. december havde ingen Østrig-forespørgsler |
| Registeradapter | Deaktiveret | Ingen registervariabel i workflowen; Rådets `robots.txt` svarede 2. december HTTP 403 »Browser check« |
| Historiske budgetter | Standard 120 forespørgsler og 100 dokumentsider pr. kørsel for Østrig, 4 WK-lister pr. kørsel; højst halvdelen af Østrig-budgettet til løbende overvågning | [Vejledning, afsnit 9](production-setup.md) |
| Produktionens tidsgrænse | 40 minutter (`production.yml`) | Accept-kørslerne tog 1,7–2,7 minutter med cachede Østrig-svar. Med 120 Østrig-forespørgsler (mindst 4 s mellemrum, gennemsnitlig svartid 4,7 s i fase 6D) bliver en kørsel op til ca. 20 minutter |
| Planlagte kørsler | Upålidelige | Produktionens kørsler kom 18–19 timer forsinket, og den 2. december startede ingen i dagvinduet (pr. kl. 19.56 UTC). PR'en tilføjer reservetidspunkter kl. 09.47 og 14.47 UTC; de virker først efter merge |
| Supabase-lager | Lokalt målt med de fem sager: 225 MB i appens skemaer | Sidetekst 79 MB, 7 gemte checkpoints 57 MB (10 MB komprimeret hver), kildebelæg 40 MB, RSS 29 MB. Projektets plan og grænse er ikke dokumenteret i repoet; på Supabases gratisplan er grænsen så vidt vides 500 MB. Antallet af gemte checkpoints (`KEEP = 7`) er den nemmeste besparelse |
| GitHub Actions | Privat repo: minutter tæller | Denne PR brugte ca. 442 minutter på 16 push, før ældre kørsler blev annulleret ved nyt push (nu indført). En planlagt produktionskørsel med Østrig bruger op til ca. 20 minutter; RSS ca. 6 korte kørsler i døgnet |
| Artefakt-download | Kontoens grænse nået | Fase 5A fejlede kl. 15.05 UTC med »HTTP 503: Egress is over the account limit« ved hentning af fase 1B-artefaktet; workflowen afhænger af artefakter. Ingen kodefejl, men en driftsrisiko |
| Mail | Ikke aktiveret | Alle kørsler i fasen var dry-run |

**Eksisterende sager** får historikken suppleret automatisk: køen planlægger alle år for hver sag ved første kørsel med 6E-koden. Ingen sag skal slettes eller oprettes igen. Produktionslinjen, checkpointet og brugerdata ændres kun af den almindelige indsamling.

## 10. Store datamængder og ydelse

**Faste grænser.** Mødekomponentens grænser på 1.000 møder og 2.000 relationer er erstattet af paginering i sider af 400 rækker (PostgREST giver højst 1.000 pr. svar). Dokumentoversigten, mødeblokke, sprogudgaver og første sider hentes på samme måde. [Paginering](../web/lib/paging.ts)

**Syntetisk belastning** (sag 2099/0001(COD): 1.000 grunddokumenter, 3.000 versioner, 1.500 mødeposter på 600 datoer, 3.000 møde-dokumentrelationer). Brugerflade og database gav samme 1.000 grunddokumenter én gang hver og samme 1.050 blokke, også efter første side. Dokumentfanen indlæste på 2,2–2,7 s og mødefanen med alle blokke udfoldet på 3,5–4,7 s (lokalt og i CI). To views tog 26–31 s, før de blev omskrevet (nu 11 og 20 ms). [Fixture](../tests/phase3/load_fixture.sql) · [Mødeacceptrapporten](meeting-consolidation-acceptance.md#store-datamængder)

**De fem kontrolsager efter 6E** (lokal Supabase, som `authenticated` gennem RLS, median af 7). [Data](data/phase-6e-ui-consistency.json)

| Forespørgsel | Median |
|---|---:|
| Fuldtekstsøgning (`monitor_search`, ca. 11.000 sider) | 175 ms |
| Søgefiltrets mødeblokke | 120 ms |
| Næste møder (oversigt) | 57 ms |
| Mødeblokke for toldsagen (80) | 31 ms |
| Mine sager, alle nøgletal | 18 ms |
| Alle øvrige | under 10 ms |

Dokumentfanen indlæste på 0,3–0,4 s for hver af de fem sager.

**Fejl fundet med accepttestens data.** »Mine sager« overskred den autentificerede rolles grænse på 8 s for en bruger med fem sager: kildeoversigten skannede hele `monitor.source_observation` (50.700 rækker) én gang pr. relation, fordi den genererede kolonne `relation_id` ikke havde et indeks. Forespørgslen tog 18,1 s; med indekset (migration `20261202000600`) tager den 3 ms. Fejlen havde ramt produktionen, så snart Østrig-indsamlingen blev slået til.

**Navigation** (fase 6A-måling i CI på commit `4ede600`, samme data før og efter, median for første besøg). Feedback ved menuskift er uændret (1,3–1,4 ms), og gentagne besøg er uændrede. »Klar« ved første besøg er steget 18 ms i scenariet med 2 ms netværksforsinkelse (78,5 → 96,7 ms) og 26 ms med 76 ms forsinkelse (217,2 → 243,1 ms). Mødefanen er den største stigning (+30–52 ms) på grund af blokberegningen. Sagssiden og dokumentfanen bruger 10 i stedet for 16 Supabase-kald.

## 11. Verifikation

**Kommandoer og resultater** (2. december 2026)

| Test | Resultat |
|---|---|
| `python -m unittest discover -s tests` | 146 tests, OK |
| `node --test tests/web/present.test.mjs` (Node 22 lokalt med `--experimental-strip-types`, Node 24 i CI) | 4 tests, OK |
| `python -m unittest discover -s tests/postgres` mod lokal Supabase | 60 tests: 56 OK, 2 sprunget over, 2 fejl fordi Supabases lokale `postgres`-rolle ikke må `SET ROLE monitor_collector`. De samme tests kører grønt i CI's PostgreSQL (fase 2 og 4) |
| `python tests/phase3/browser.py` mod accept-dataene | Alle 7 grupper bestået: afvisning af anonyme kald; gruppering, eksakte revisioner, paginering, detaljer og dokumenter uden møde; startside; fuldtekst DA/EN, historisk revision, filtre og ugyldig søgning; ingen privat side i cache efter logud; følg sag, kø og indstillinger; login, oversigt, kildestatus, møder, mobil og isolation |
| `python tests/phase3/consistency.py` for de fem sager | Bestået: hvert grunddokument én gang, samme antal i database og brugerflade, samme mødeblokke, korrekt næste møde |
| `python -m scripts.monitor.acceptance meetings/compare/classify/review` | Resultaterne i [`docs/data`](data/) |
| CI | Fase 1B, 2, 3, 4 og 6A grønne på `6f8aaba`; fase 5A fejlede samme sted på grund af kontoens grænse for artefakt-download (afsnit 9) |

**Fejl fundet og rettet under accepttesten** (alle med en test, der fejler på den gamle kode):

1. Et sessionslink til en version, der ikke var registreret, fik publiceringen til at fejle (fremmednøgle). Sessioner knyttes nu kun til sidens egen, registrerede version, og relationer til ukendte endepunkter fjernes med en fejlregistrering.
2. 40 af 64 sessionssøgninger blev aldrig afsluttet: WFP_031 tæller også Østrigs mødereferater. Fuldstændighed kontrolleres nu mod læste rækker.
3. Søgningen efter WK-lister i Østrigs database startede forfra på side 1 i hver kørsel og tabte de læste rækker. Den fortsætter nu på næste side.
4. CELLAR svarede 406 på PDF/A-filer. Accept-headeren har nu et lavt prioriteret jokertegn; PDF-signaturen kræves stadig.
5. Udbudssagens arbejdsgruppe matchede 35 lister for andre konfigurationer. Prioriteringen bruger nu sagens konfiguration og sagens eget år.
6. Referencer brudt over to linjer, tabeller uden overskrift og en nabo-række med en løs linje i WK-listerne. Syv tidligere kontrollerede lister giver uændrede rækker.
7. Links fra en side blev fulgt, når en *anden* version i dens versionsliste var bekræftet.
8. Tidligere versioner fra før Kommissionens forslag arvede relationer via links.
9. Sessionsreglerne gav 80 »mulige« relationer, som overvejende var andre punkter på arbejdsgruppens dagsorden. Reglerne er fjernet.
10. Oversigten »Mine sager« overskred tidsgrænsen (manglende indeks).
11. Afsender og emne manglede for WK-dokumenter, hvis forside har et indrykket overskriftsfelt.

## 12. Acceptmatrix

| Acceptkrav | Målsætning | Klassifikation | Begrundelse |
|---|---|---|---|
| Referencegenfinding af grunddokumenter | 100 % | **DELVIST BESTÅET** | AI 175/175, Data Act 126/126, told 2/2, udbud 18/20. Mangler kun CM 4853/2026 (ekstern begrænsning). ECF har intet referencegrundlag (ikke verificerbart) |
| Referencegenfinding af eksakte versioner | 100 % | **DELVIST BESTÅET** | AI 164/164, Data Act 125/125, told 1/1, udbud 12/13 (CM 4853/2026 REV 1) |
| Tidligere registerfund | Alle genfundet eller forklaret | **BESTÅET** | Alle registerfund fra 29. november genfundet; CM 4853/2026 (fra mødesiden) er forklaret |
| Præcision for bekræftede relationer | Ingen påviste fejl | **BESTÅET** | 116 i udsnittet: 115 relevante, 1 usikker (kilden knytter Horisont Europa til ECF-pakken), 0 forkerte. Gælder udsnittet, ikke alle 462 nye bekræftede |
| Historisk indsamling | Ingen opgaver tabes | **BESTÅET** | Kø-tests med små budgetter, afbrud og fejl; alle fem historikker afsluttet uden åbne opgaver; listesøgningen genoptages pr. side |
| Nye lovgivningssager | Uden sagsspecifik kode | **BESTÅET** | ECF og Data Act tilføjet via brugerfladens funktion og indsamlet uden sagsspecifik kode |
| Ikke-offentlige dokumenter | Kildebelagte metadata bevares | **BESTÅET** | 309 LIMITE-mærkede versioner med titel, dato, mærkning og kilde; LIMITE-lister registreres uden at blive hentet |
| Versionsgruppering | Ingen dubletter eller manglende kendte versioner | **BESTÅET** | Konsistenstesten: hvert grunddokument én gang i fem sager; udfoldede versioner svarer til databasen |
| Dokumenter uden møde | Alle synlige | **BESTÅET** | Database og brugerflade har samme antal uden møde i alle fem sager (fx 192 i AI) |
| Mødedubletter | Én blok pr. sag og dato | **BESTÅET** | 0 gentagne datoblokke i database og brugerflade, fem sager og syntetisk sag |
| Møderelationer | Intet mistes | **BESTÅET** | Relationer og versioner før = efter i alle fem sager |
| Mødekilder | Kildebelæg bevares | **BESTÅET** | Kildebelæg før = efter (fx 161/161 i ECF) |
| Næste møde | Korrekt og konsistent | **DELVIST BESTÅET** | Sagssiden er kontrolleret mod databasen for fem sager; oversigten bruger samme view, men er ikke sammenlignet automatisk |
| Database og dokumentoversigt | Fuld overensstemmelse | **BESTÅET** | Fem sager og den syntetiske sag, også efter første side |
| Offentlighedsstatus | Ingen sammenblanding | **BESTÅET** | Mærkning, adgang pr. version og sprog og tekniske fejl er adskilt i data og brugerflade; tests for hver |
| Dansk og engelsk fuldtekst | Alle filer behandlet eller fejlrapporteret | **DELVIST BESTÅET** | 207 offentlige filer har tekst; 169 venter (told 68, ECF 99, udbud 2) og behandles med 24 pr. kørsel; 4 tekniske fejl registreret |
| Store datamængder | Ingen skjult afkortning | **BESTÅET** | Faste grænser fjernet; syntetisk sag fuldt vist |
| Performance | Ingen væsentlig regression | **DELVIST BESTÅET** | Feedback uændret; første besøg +18–26 ms i median, mødefanen +30–52 ms; timeout i »Mine sager« rettet (18 s → 3 ms) |
| Automatisk opdatering | Ingen permanent oversprungne opgaver | **BESTÅET** | Mislykkede søgninger, sider og lister prøves igen; afsluttede genbesøges; ny parser læser tomme lister igen |
| Manuel vedligeholdelse | Ikke nødvendig | **DELVIST BESTÅET** | Indsamlingen kræver ingen; GitHubs planlagte kørsler er observeret 1,4–19 timer forsinkede eller udeblevne. Reservetidspunkter virker efter merge |
| Sikkerhed | Eksisterende krav bevaret | **BESTÅET** | RLS og rettigheder uændrede for eksisterende objekter; nye views er `security_invoker`; ingen hemmeligheder, ingen PDF gemt, robots-regler og browserkontrol respekteret; mail ikke aktiveret |

**Dokumentoversigten (opgavens afsnit 13)**

| Kontrol | Status |
|---|---|
| Alle grunddokumenter vises, hver én gang; alle versioner kan udfoldes | Bestået (konsistenstest, fem sager og syntetisk sag) |
| Revisioner, tillæg og rettelser placeres korrekt | Bestået (browsertest og konsistenstest) |
| Ikke-offentlige, uafklarede og dokumenter uden møde vises | Bestået |
| Dokumenter i flere sager | Bestået i PostgreSQL-scenarie 9; ikke kontrolleret særskilt i browseren |
| Sandsynlige og mulige relationer markeret | Ikke kontrolleret automatisk i denne fase (uændret visning fra fase 7) |
| Filtre og sortering skjuler ikke dokumenter | Filtre (type, offentliggjort tekst, emner) bestået i CI's fase 4-browsertest; sortering ikke kontrolleret automatisk |
| Korte titler meningsfulde, originaltitel bevaret | Ikke kontrolleret automatisk i denne fase |
| Afsender, modtager og emne fra første side | Fejl fundet og rettet: WK-dokumenter manglede felterne. Nu 95 af 95 emner og 75 afsendere på accept-dataenes forsider; ny test |
| Udledte metadata markeret som udledte | Bestået (fx »Afsender udledt af titlen«) |
| Fuldtekstsøgning: dokument, version, sprog og side | Bestået (browsertest, dansk og engelsk) |
| Kilder og proveniens | Bestået (dokumentdetaljer i browsertesten) |
| Mødedatoer = mødeblokke | Bestået (konsistenstest) |
| Dokument- og versionstal = database | Bestået |
| Sagens næste møde | Bestået på sagssiden |
| »Mine lovgivningssager« | Bestået efter indeksrettelsen (før: timeout) |
| Startsidevalg | Bestået (browsertest) |
| Historik ikke afsluttet ved åbne opgaver | Bestået (4 nye PostgreSQL-tests) |

**Eksterne kildebegrænsninger** (ikke fejl i koden): Rådets register er utilgængeligt på tilladte vilkår (robots og browserkontrol); Rådets mødesider og `robots.txt` svarede 2. december HTTP 403 »Browser check«; LIMITE-mærkede WK-lister er ikke offentlige; Østrigs EU-database fik før oktober 2025 kun et udvalg af WK-dokumenter; Legislative Observatory og CELLAR har ingen rådsdokumenter for ECF; CELLAR har ikke told- og telekomgruppernes WK-lister.

## 13. Endelig konklusion

1. **Finder vi alle dokumenter i det uafhængigt verificerede referencegrundlag?** Næsten. 6E finder 321 af 323 referenceposter (AI 175/175, Data Act 126/126, told 2/2, udbud 18/20). De to manglende er CM 4853/2026 og dens REV 1, Konkurrenceevnerådets dagsorden for 3. december, som kun er linket fra en mødeside, robots-reglerne udelukker. Referencegrundlaget er stort for AI og Data Act, men overvejende Rådets WK-lister, som 6E nu selv læser; fra andre kilder er det 32 af 34. For ECF findes der intet uafhængigt grundlag.
2. **Finder vi alle kendte revisioner, tillæg og rettelser?** For de verificerede versioner ja, bortset fra CM 4853/2026 REV 1: 302 af 303 eksakte versioner. Parseren håndterer nu også versionsbetegnelser, der brydes over linjer (fx »WK 14268 2023 REV« / »1«). Versioner, som ingen tilgængelig kilde kender, kan vi ikke finde.
3. **Finder vi relevante ikke-offentlige dokumenters metadata?** Ja, når en tilladt kilde nævner dem: 309 LIMITE-mærkede versioner med titel, dato, mærkning og kilde, heriblandt alle regressionsdokumenterne undtagen CM 4853/2026. Indhold af ikke-offentlige dokumenter hentes aldrig.
4. **Er historikken tilstrækkelig for nyere og ældre sager?** For AI (2021–2024) og Data Act (2022–2023) er den nu omfattende: 258 og 186 grunddokumenter, mod 21 og 0 i produktionen, og alle WK-listernes rækker om akterne. For told findes ingen offentlige WK-lister efter forslaget (LIMITE), og for udbud og ECF er historikken kort. Østrigs historiske kø er afsluttet for alle fem sager.
5. **Fungerer indsamlingen generelt for nye sager?** Ja. ECF og Data Act blev tilføjet gennem brugerfladen og indsamlet uden sagsspecifik kode, søgeord eller dokumentnumre; Data Act gav 186 grunddokumenter og ECF 195. En sag uden sagsnummer i Rådets offentlige kilder og uden en kendt korttitel får færre fund.
6. **Hvilke konkrete dokumenter mangler fortsat?** CM 4853/2026 og REV 1; WK 17255/2026 (formandskabets flash fra udbudsgruppens møde 11. november); WK 6130/2021 (præsentation af AI-konsekvensanalysen); WK-dokumenter på LIMITE-mærkede lister (24 lister, bl.a. toldgruppens for 2024–2025); dokumenter, som kun Rådets register kender. Desuden mangler tekst for 169 offentlige filer (PDF-efterslæb, behandles i de næste kørsler). [Mangellister](document-coverage-acceptance.md#7-mangellister-pr-sag)
7. **Hvilke mangler skyldes koden, og hvilke eksterne kilder?** Eksterne: registeret, mødesiderne (robots og browserkontrol), LIMITE-lister og Østrigs ufuldstændige WK-historik før oktober 2025. Kode og bevidste regler: WK 17255/2026 og WK 6130/2021 overses, fordi reglerne ikke godtager sessions- eller emnebelæg alene; det er et valg til fordel for præcision. De elleve fejl, accepttesten fandt i koden, er rettet.
8. **Er mødedubletter fjernet fra brugerfladen?** Ja. Nul gentagne datoblokke i alle fem sager og den syntetiske sag, både i databasen og i brugerfladen; »Mulig dublet« findes ikke længere.
9. **Er alle møderelationer og dokumentversioner bevaret ved konsolideringen?** Ja. Relationer, mødetilknyttede versioner og kildebelæg er de samme før og efter i alle fem sager (fx ECF 285, 164 og 161).
10. **Er der fuld overensstemmelse mellem database, dokumentoversigt og mødeoversigt?** Ja for de målte punkter: grunddokumenter (én gang hver), versioner, dokumenter uden møde, mødeblokke og sagens næste møde, i fem sager og den syntetiske sag. Oversigtens kort er ikke sammenlignet automatisk.
11. **Er yderligere tekniske forbedringer realistiske med de tilgængelige kilder?** Kun begrænset. De tilgængelige offentlige kilder er nu udnyttet (CELLAR, Law Tracker, RSS, Østrigs EU-database, Rådets offentlige WK-lister). Det største uudnyttede bidrag er Rådets register og mødesider, som kræver adgang på tilladte vilkår, fx en aftale med Rådets sekretariat. Inden for de tilgængelige kilder er det realistisk at forbedre mødetilknytningen af WK-dokumenter og at lade brugeren tilføje søgeord pr. sag.
12. **Er systemet klar til at være brugerens primære værktøj?** **Ikke endnu som eneste kilde, men tæt på som primært overblik.** For de fem sager giver appen nu et væsentligt mere fuldstændigt og korrekt billede end produktionen: AI 258 mod 21 grunddokumenter, ingen påviste forkerte bekræftede relationer og ingen mødedubletter. Tre forhold står i vejen: (1) intet af fasen kører i produktion endnu; migrationerne, `MONITOR_AT_MODE` og `MONITOR_RSS_ENABLED` kræver godkendelse; (2) GitHubs planlagte kørsler har vist sig upålidelige, og kontoens artefaktgrænse er nået; (3) dokumenter, som kun Rådets register eller mødesider kender, mangler stadig, så brugeren bør fortsat slå op i registeret ved vigtige beslutninger.

**Vurdering.** Fasen er i mål for mødekonsolidering, sammenhæng mellem database og brugerflade, robust historisk indsamling og nye sager. Den er delvis i mål for dokumentdækning: dækningen er høj målt mod de uafhængige referencer, men kan ikke påvises at være fuldstændig, og de største resterende huller skyldes kilder, vi ikke har adgang til på tilladte vilkår. Næste skridt er idriftsættelse efter vejledningen og en uges overvågning af kørsler, kø og lager, før appen gøres til det primære værktøj.
