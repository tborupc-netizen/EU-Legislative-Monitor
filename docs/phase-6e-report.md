# Fase 6E og 7A – dokumentdækning, mødekonsolidering og samlet accepttest

Fasen har rettet de kritiske fejl i indsamlingen fra Østrigs parlaments EU-database, udvidet søgningen med sessioner og dokumenthenvisninger, integreret Rådets offentlige WK-lister i den daglige indsamling, samlet møderne til én blok pr. sag og dato i hele appen og gennemført en accepttest med fem kontrolsager mod et uafhængigt, fastlåst referencegrundlag. [Dokumentdækning](document-coverage-acceptance.md) · [Mødekonsolidering](meeting-consolidation-acceptance.md) · [Kildeobservationer](data-sources.md) · [Idriftsættelse](production-setup.md) · [Fase 6D](phase-6d-report.md)

PENDING_SUMMARY

## 1. Udgangspunkt

Arbejdet bygger på `main` efter PR #13 (merge `d22bdd2`). Produktionsbaselinen er det frosne checkpoint fra workflowkørsel 46636730163 (1. december 2026 kl. 11.28 UTC, `monitor.sqlite` sha256 `884f0ba0…`), samme grundlag som fase 6B–6D. Begge migrationer fra fase 6C og 7 (`20261201000600_document_rss.sql`, `20261202000100_first_pages.sql`) blev installeret i det permanente projekt 2. december kl. 11.44 UTC af workflowkørsel 46874195361 (verifikation uden afvigelser). Østrig-adapteren, registeret og RSS-udvidelsen var slået fra eller ikke kørt i produktion; se afsnit 9.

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
3. Reglerne »fordelt til en session, hvor sagen blev behandlet« og »henvist til fra et sagsdokument« gav 70 mulige relationer, hvoraf udsnittet hovedsageligt var andre punkter fra samme arbejdsgruppe: WCO-holdninger i toldgruppen, digitale partnerskaber og BEREC i telekomgruppen, formandskabsprogrammer i udbudsgruppen. Reglerne er fjernet. Links følges stadig, men en fulgt side bliver kun sagens på eget belæg. En henvisning til en dagsorden (CM) tæller ikke længere som en henvisning til et sagsdokument.

**Møder fra sessioner.** En officiel dagsorden, der lister et bekræftet sagsdokument, bekræfter sagens behandling på den session. Et bekræftet eller sandsynligt sagsdokument, som kilden har tilknyttet en session, gør behandlingen sandsynlig; selve dokument-session-tilknytningen er eksplicit i kilden og registreres som bekræftet. En dokumentdato opretter aldrig et møde. Dette ændrer fase 6D's mere forsigtige regel (mødedatoer kun som metadata) i overensstemmelse med opgavens afsnit 10.

## 4. WK-lister

Rådets offentlige noter »List of working papers (WK) distributed in …« opdages automatisk i CELLAR (én SPARQL-forespørgsel, 278 lister 2017–2025), i det bevarede RSS-arkiv, blandt allerede indsamlede fakta og (når den er slået til) i Østrigs EU-database. LIMITE-mærkede lister registreres, men hentes aldrig. Offentlige lister læses fra `data.consilium.europa.eu` i hukommelsen; kun rækkerne gemmes. Lister for sagernes egne arbejdsgrupper (navne fra EU Law Tracker) læses først, ellers de nyeste. [Modul](../scripts/monitor/sources/wk_lists.py) · [Tests](../tests/test_wk_lists.py)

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

PENDING_RSS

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

## 7. Offentlighedsstatus og fuldtekst

Fasen fandt, at LIMITE-mærkningen kun lå i søgeteksten og **ikke blev vist** i appen. En ny kolonne `monitor.version.markings` og feltet `markings` i `monitor_versions` viser nu mærkningen separat i dokumentlisten, versionsrækkerne og dokumentdetaljerne med forklaringen, at den ikke i sig selv angiver offentlighed. Importeren skriver kolonnen kun, når migrationen er installeret. Dokumentets eksistens (kildebelæg), mærkning, Rådets offentlighedsstatus (pr. version og sprog), visning hos andre (Østrigs »fil vist« som svag angivelse uden link) og tekniske downloadfejl (`download_error`/`extract_error`) holdes adskilt som hidtil; LIMITE sidestilles aldrig med ikke-offentlig.

Efterslæbet af offentlige filer behandles nu med bekræftede sagsdokumenter og nyeste år først (stadig fordelt mellem sager). Accept-kørslen viste, at CELLAR svarer HTTP 406 på `Accept: application/pdf` for PDF/A-filer (`application/pdf;type=pdfa2a`); fire offentlige filer fejlede derfor teknisk. Anmodningen accepterer nu også et lavt prioriteret jokertegn, og udtrækket kræver fortsat PDF-signaturen. I det frosne checkpoint afventede 51 offentlige DA/EN-filer (AI 28, told 15, udbud 8).

## 8. Mødekonsolidering

Se [mødeacceptrapporten](meeting-consolidation-acceptance.md). Kort: én blok pr. sag og dato, organer som underoplysninger, sikkerhedsgrad pr. relation, kilderegistreringer uændrede, procedurehændelser markeret, samme model i hele appen og i notifikationerne, 15 PostgreSQL-scenarietests.

## 9. Produktionsdrift

PENDING_OPERATIONS

## 10. Store datamængder og ydelse

PENDING_PERFORMANCE

## 11. Verifikation

PENDING_VERIFICATION

## 12. Acceptmatrix

PENDING_MATRIX

## 13. Endelig konklusion

PENDING_CONCLUSION
