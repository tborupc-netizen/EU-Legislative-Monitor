# Datakilder i fase 1

Målingerne er fra 29. november 2026. Primærsagen er Public Procurement Act, 2026/0265(COD). Kontrolsagen er AI-forordningen, 2021/0106(COD). Hvert importeret belæg har kilde, URL, post eller hændelsesanker, tidspunkt og tilknytningsgrundlag. Den tidligere kontrol af et netværksmiljø med blokerede EU-domæner er bevaret særskilt. [Tidligere miljøprøve](preflight-2026-11-29.md) · [Kommandoer](../README.md)

| Kilde | Adgang og observerede svar | Anvendelse og begrænsning |
|---|---|---|
| [Registerets søgeformular](https://www.consilium.europa.eu/en/documents/public-register/public-register-search/) | GET, HTTP 200, servergenereret HTML. Formularfelterne hedder `InterinstitutionalFiles`, `WordsInSubject`, `DocumentNumber` og `DocumentLanguage`. | Registerpostens nummer, type, originaltitel, dato, sagsnumre, emnekoder, afsender, modtager, mødedato, adgangsmeddelelse og faktiske sproglinks. En registerdato for et møde identificerer ikke mødet entydigt. |
| [Rådets feedkatalog](https://www.consilium.europa.eu/about-site/rss/) | GET, HTTP 200. De seks testede feeds gav RSS 2.0 med Atom-felter. | Maskinlæsbare vinduer for dokumenter, organer og presse. Feedkataloget beskriver udtrykkeligt automatisk indlæsning. Historik suppleres fra sagskilder og registret. |
| [EU Law Tracker](https://law-tracker.europa.eu/procedure/2026_265?lang=en) | Offentlig webklient, læsende POST til søgning og GET til JSON-tidslinje, HTTP 200. XML-eksport gav HTTP 200. | Identitet, ansvarlige institutioner, stadier, hændelser og dokumentlinks. Internt web-API med observeret format. Et hændelsesanker er ikke et mødenummer. |
| [Mødekalender](https://www.consilium.europa.eu/en/meetings/calendar/) og mødesider | GET, HTTP 200. Kalenderens datogrupper og alle seks valgte mødesider kunne læses i HTML. | Organ, dato, mødenummer hvor oplyst, emneoverskrifter, PDF-links og nummerbaserede registerhenvisninger. Besøgsudvalg og gemte HTML-opslag har samme adgangsbegrænsning som registeret. |
| [EUR-Lex, primær sag](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52026PC0590) og [kontrolsag](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52021PC0206) | GET gav både HTTP 200 med læsbar titel og sagsnummer og HTTP 202 med tomt HTML i forskellige forsøg. | Et tomt svar registreres som kildefejl. CELLAR kan bekræfte identiteten selvstændigt. |
| [CELLAR SPARQL](https://publications.europa.eu/webapi/rdf/sparql) | GET med `query` og `format=application/sparql-results+json`, HTTP 200. | Eksakt procedurealias, initierende forslag, rådsdokumenter, sproglige udtryk, hændelser og ændringsforslag til gældende retsakter. Et sprogligt udtryk kan være en oversat metadataregistrering. Offentlig PDF-adgang kræver yderligere belæg. |

## Register og HTML-adgang

De konkrete, brugerinitierede opslag blev læst over HTTPS. `OnlyPublicDocuments=false` og `DocumentLanguage=EN` var med i søgningen. Resultatsidens fortløbende links gav 20 poster på en fuld side. En særskilt aflæsning af resultatoverskrifter, dokumentnumre og adgangsmeddelelser blev sammenholdt med parserens optælling på samtlige sider for primærsagen. De lokale HTML-kopier var grundlag for gentagelserne. Hvert opslag har præcis URL og aflæsningstid i manifestet. [Opslagsmanifest](../examples/council-lookups.json)

| Primær søgning | Vist i registret | Læst pr. side | Ikke-offentlige blandt alle træffere | Medtaget efter match |
|---|---:|---|---:|---:|
| Sagsnummer 2026/0265(COD) | 28 | 20 + 8 | 9 | 28 |
| Titelord Public Procurement Act | 43 | 20 + 20 + 3 | 11 | 29 |
| Supplerende ord public contracts and concessions | 32 | 20 + 12 | 6 | 23 |
| Nummer 12969/26 | 9 | 9 | 3 | 6 |
| Nummer 4835/26 | 4 | 4 | 1 | 3 |

Sagsopslagets 28 versioner fordelte sig på 13 grunddokumenter. De 19 offentlige versioner havde direkte engelsk PDF-link. Tre havde desuden et dansk link. Titelsøgningen og sagsopslaget havde 24 versioner til fælles. Fire sagsregistrerede versioner manglede i titelsøgningen, nemlig WK 16561 INIT og REV 1, WK 15255 INIT og WK 17660 INIT, alle fra 2026. Titelsøgningen fandt til gengæld WK 18045/2026 INIT og ADD 1 med eksplicit adgangsbegrænsning. Den gav også træffere fra tidligere år og andre sager. Nummeropslaget 12969/26 indeholdt seks relevante ST-versioner og tre uvedkommende WK-versioner. [Sagsopslag](https://www.consilium.europa.eu/en/documents/public-register/public-register-search/?InterinstitutionalFiles=2026%2F0265%28COD%29&DocumentLanguage=EN&OnlyPublicDocuments=false) · [Titelsøgning](https://www.consilium.europa.eu/en/documents/public-register/public-register-search/?WordsInSubject=Public+Procurement+Act&DocumentLanguage=EN&OnlyPublicDocuments=false)

Rådets `robots.txt` angav `User-agent: *` og `Disallow: /`. Prototypens uovervågede HTML-læser respekterer dette, også for efterfølgende resultatsider. De officielt udbudte feeds kan anvendes direkte. Den interaktive kontrol behøvede ingen JavaScript-gengivelse af registeret. Rådet tillader generelt gengivelse med kildeangivelse, bevaret mening og tydelig angivelse af ændringer. Tredjepartsmateriale kan have særlige vilkår. Prøveudvalget indeholder normaliserede metadata og korte tekstuddrag. © Den Europæiske Union, 2026. [Crawlerregler](https://www.consilium.europa.eu/robots.txt) · [Ophavsret](https://www.consilium.europa.eu/en/about-site/copyright/)

## RSS-vinduer

| Feed med konkret GET-URL | Poster | Tidligste og seneste dato i Atom-feltet updated |
|---|---:|---|
| [LD, seneste dokumenter](https://www.consilium.europa.eu/en/register/rss/LD.xml) | 500 | 26. november – 24. december 2026 |
| [LPD, seneste offentlige dokumenter](https://www.consilium.europa.eu/en/register/rss/LPD.xml) | 500 | 18. november – 24. december 2026 |
| [Konkurrenceevnearbejdsgrupper](https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=wp-compet) | 50 | 30. november 2026 – 22. januar 2027 |
| [Coreper](https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=coreper) | 50 | 2. december 2026 – 7. april 2027 |
| [Konkurrenceevnerådet](https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=compet) | 50 | 24. februar 2022 – 21. maj 2027 |
| [Pressemeddelelser](https://www.consilium.europa.eu/en/rss/pressreleases.ashx) | 20 | 23. – 27. november 2026 |

LD indeholdt 500 forskellige GUID'er, 159 PDF-links og 341 poster med en eksplicit meddelelse om utilgængeligt indhold. LPD havde 500 forskellige GUID'er og 500 PDF-links. LD havde 244 poster dateret 26. november, 250 dateret 27. november, fem dateret 28. november og én dateret 24. december. Den fremtidige dato blev bevaret som kildeværdi. Felterne omfattede GUID, titel, beskrivelse, opdateringsdato samt link eller adgangsmeddelelse. Pressefeedet gav også emnekategorier.

De seks responsers SHA-256 stemte overens mellem de indledende opslag og målingen omkring kl. 22.31 dansk tid. Ingen af de seks oplyste en TTL. Disse aflæsninger samme aften fastslår ikke publiceringsfrekvensen. Mødefeedenes datoer svarer til mødedatoer i den afprøvede stikprøve. Risikoen ved daglig dokumentimport stiger, hvis flere end 500 poster kommer til mellem to kørsler, eller en kørsel svigter. Bevar GUID-overlap og afstem pr. sag ved manglende overlap.

## Law Tracker og CELLAR

Den faktiske webklient foretog først `POST /search?lang=en` med referenceår `2026` og referencenummer `265`. Den hentede derefter `GET /notice/timeline?reference=2026_265&version=null&lang=en`. Begge kald gav 200. Webklientens JavaScript og OpenCLI peger på samme tidslinje. I browserkontrollen blev offentlige læsekald til Law Tracker formidlet via miljøets TLS-verificerende HTTP-klient. CLI'en læser tidslinjen direkte. [Primær tidslinje](https://law-tracker.europa.eu/notice/timeline?reference=2026_265&version=null&lang=en) · [Kontrolsagens tidslinje](https://law-tracker.europa.eu/notice/timeline?reference=2021_106&version=null&lang=en) · [OpenCLI](https://github.com/aborruso/opencli/tree/main/sitemaps/law-tracker)

Primærsagens JSON havde 12 hændelser. Arbejdsgruppehændelserne 17. og 18. september henviste begge til CM 4104/2026 INIT. Den 19. november havde tidslinjen en arbejdsgruppehændelse uden dokumentlinks. Den viste mødedato 3. december for en rådshændelse med 20. november i ankeret. Identifikator og vist dato bevares hver for sig. Ved ét kontrolopslag havde AI-sagens header den rigtige reference, men 21 af 26 hændelser havde ankre for 2025_235. Sådanne hændelser frasorteres og markeres i kørselsloggen. Et andet opslag gav 13 hændelser med korrekt reference. [JSON-svar](https://law-tracker.europa.eu/notice/timeline?reference=2021_106&version=null&lang=en)

CELLAR-opslagene starter ved det eksakte procedurealias og følger `dossier_initiated_by_act_preparatory`, `work_part_of_dossier`, `event_legal_part_of_dossier` og `event_legal_document_reference`. For udbudsforordningen bar det initierende værk både CELEX 52026PC0590 og COM_2026_0590_FIN. Der var 17 eksplicitte relationer fra forslaget til retsakter, som foreslås ændret. De allerede gældende retsakter tælles særskilt fra sagens dokumenter. Forespørgslerne henter højst 600 rækker plus en kontrolrække pr. delprøve. `checks` viser den komplette URL med den anvendte SPARQL. [Forespørgsler](../scripts/monitor/sources/cellar.py) · [Initierende værk](https://publications.europa.eu/resource/cellar/93796e70-ac61-11f1-b9e5-01aa75ed71a1)

| Identifikatortype | Direkte tilknytning til udbudssagens dossier | Særskilt kontrol |
|---|---:|---|
| consil | 27 forskellige URI'er | ST, WK og CM med versioner. XML-træet har også URI'er for udtryk og manifestationer. |
| procedure | 1 | `2026_265` for primærsagen og `2021_106` for kontrolsagen. |
| procedure-event | 12 | CELLAR gav 36 forskellige hændelsesaliaser for kontrolsagen. |
| intconsil | 0 | Intet eksempel i primærsagens XML-træ eller i de to afgrænsede dossieropslag. Dækningen er uafklaret. |
| intproc | 0 | Ét forskelligt alias i det indlejrede XML-træ. Eksakt omvendt sameAs-opslag gav nul rækker. Direkte HTTPS med Accept application/rdf+xml gav 404. |
| intproc-event | 0 | Ét forskelligt indlejret alias. Samme SPARQL-prøve gav nul rækker og direkte HTTPS gav 404. |

XML-eksporten var 1.824.561 byte og indeholdt også andre dossierer. Indlejrede aliaser tildeles derfor ikke automatisk primærsagen. En bred, indledende SPARQL-søgning efter de tre interne typer ramte klientens 30-sekundersfrist. Prototypen bruger de afgrænsede forespørgsler. [Officielt XML-træ](https://law-tracker.europa.eu/notice/export?reference=2026_265&lang=en) · [EUR-Lex' juridiske meddelelse](https://eur-lex.europa.eu/content/legal-notice/legal-notice.html)

## Møder og PDF

Konkurrenceevnerådets møde nr. 4217 den 3. december havde overskriften »Public Procurement Act« på dagsordenen og et direkte link til ST 12969/2026 INIT. Et særskilt link pegede på dagsordenen CM 4853/2026 REV 1. RSS-id'et var 147833. Den 9. december viste arbejdsgruppens møde nr. 371848 organ og dato uden et eksplicit punkt om sagen. De to Coreper-møder den 2. december havde numrene 363109 (I) og 363108 (II). [Møde 4217](https://www.consilium.europa.eu/en/meetings/compet/2026/12/03/) · [Alle seks mødesider](../examples/council-lookups.json)

De afholdte møder nr. 371157 og 363090 havde lister med nummerbaserede registerlinks. Numrene gav ikke i sig selv en bestemt revision. Sammenfald mellem en sådan dagsordensreference, mødedatoen og den versionerede dagsorden i Law Tracker giver en sandsynlig møderelation. Den præcise version kommer fra tidslinjen og henvisningen til begge kilder bevares. [Arbejdsgruppen den 20. november](https://www.consilium.europa.eu/en/meetings/mpo/2026/11/wp-on-competitiveness-growth-public-procurment-(371157)/) · [Coreper I den 18. november](https://www.consilium.europa.eu/en/meetings/mpo/2026/11/coreper-i-(363090)/)

De fire testede officielle PDF-links, deres checksums og korte sideuddrag findes i prøveeksporten. Rådet viste kun engelsk PDF-link for de afprøvede CM-revisioner i nummeropslaget. Et manglende link, en teknisk hentefejl, en side uden udtrækkelig tekst og en eksplicit adgangsbegrænsning registreres forskelligt. [PDF-resultater](phase-1-report.md) · [Prøveeksport](../examples/phase-1.json)

## Fase 1B, undersøgelser den 29. november 2026

Alle tre sager blev undersøgt automatisk i tre lokale kørsler fra kl. 23.21 til 23.29 dansk tid. De præcise ankre, kilder, observationer, fejl og filkomponenter fremgår af målingens JSON og SQLite. Forsøgets komprimerede sammenligning findes i repoet. Den særskilte manuelle registerkontrol genbrugte gemte filer med deres oprindelige observationstid. [Rapport](phase-1b-report.md) · [Sammenligning](../examples/phase-1b-measurement.json)

| Kilde | Verificeret adgang og afgrænsning |
|---|---|
| [Toldreform, Law Tracker JSON](https://law-tracker.europa.eu/notice/timeline?reference=2023_156&version=null&lang=en) | HTTP 200, 69 sagsankre. Samme sekvens med [page=1](https://law-tracker.europa.eu/notice/timeline?reference=2023_156&version=null&lang=en&page=1&size=1) og [page=2](https://law-tracker.europa.eu/notice/timeline?reference=2023_156&version=null&lang=en&page=2&size=1). |
| [Toldreform, XML](https://law-tracker.europa.eu/notice/export?reference=2023_156&lang=en) | HTTP 200, komplet eksport på 38.123.987 byte, 78 direkte dossierhændelser. Interne identifikatorer forekommer også i indlejrede dossierer. Klientgrænse 64 MiB for dette valgfrie opslag. |
| [CELLAR SPARQL](https://publications.europa.eu/webapi/rdf/sparql) | HTTP 200. Præcis dossier-URI og omvendte CDM-relationer. Alle søgninger har projektion, stabil sortering og sidegrænse. PDF-opslaget følger arbejde → DA/EN-udtryk → PDF-manifestation → faktisk publiceret item. De fulde, URL-kodede forespørgsler med LIMIT/OFFSET findes i kørselsloggen. [Adapter](../scripts/monitor/sources/cellar.py) |
| [Eksempel på publiceret dansk PDF-item](https://publications.europa.eu/resource/cellar/4c520e5a-f8ad-11ed-a05c-01aa75ed71a1.0002.02/DOC_1) | HTTP 200, ST 9596/2023 ADD 4. Andre katalogførte PDF-items gav HTTP 406 ved almindelig download. Der blev ikke gættet alternative filadresser. |
| [ST 10461/2025 INIT, engelsk](https://data.consilium.europa.eu/doc/document/ST-10461-2025-INIT/en/pdf) | HTTP 200, application/pdf, 169.629 byte. Side 2 blev læst med Poppler fra hukommelsen. Den supplerende, daterede URL i måleren bruges kun ved en selvstændigt dokumenteret sagsrelation til præcis denne version. |
| [EUR-Lex-procedure](https://eur-lex.europa.eu/procedure/EN/2023_156) og [CELEX](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52023PC0258) | HTTP 202 med tomt HTML-svar i prøven. Identiteten blev verificeret med dossierets initierende værk i CELLAR. |
| [ECOFIN](https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=ecofin) og [økonomi- og finansarbejdsgrupper](https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=wp-ecofin) | To supplerende feeds fra Rådets publicerede RSS-liste. Begge gav HTTP 200 og 50 poster. Sammen med de seks tidligere dokumenterede feeds var der otte GET-kald pr. måling. Den generelle HTML-blokering respekteres også ved redirects. |
| [Politisk tidslinje fra Rådet](https://www.consilium.europa.eu/da/policies/modernising-the-eu-customs-union/timeline-modernising-the-customs-union/) | Konkret reference givet i opgaven. Ingen automatisk hentning, og ingen datoer eller møder kopieret derfra. |

Reproduktion fra repoets rod, med en tom lokal mappe og en kopi af databasen mellem første og anden måling:

```sh
python -m scripts.monitor --db baseline.sqlite measure --output first --history --pdf-limit 48
cp baseline.sqlite restored.sqlite
python -m scripts.monitor --db restored.sqlite measure --output second --pdf-limit 32
python -m scripts.monitor --db restored.sqlite measure --output third --pdf-limit 8
python -m scripts.monitor --db restored.sqlite search --case '2023/0156(COD)' 'toldmyndighederne'
python -m scripts.monitor --db restored.sqlite search --case '2023/0156(COD)' '"customs authorities"'
```

Kilderne er løbende opdaterede. Gentagne kald på andre tidspunkter kan derfor returnere andre tal.

## Fase 2, kontrol af filmanifestationer og dynamisk sag

Den 29. november 2026 kl. 23.50 dansk tid blev tre af de 16 tekniske downloadfejl på den automatiske fase 1B-kopi undersøgt igen. For hver attesteret rådsalias og det præcise sprog gav CELLAR SPARQL HTTP 200 og én PDF-manifestation med ét item. En bredere forespørgsel om de 16 versioner nåede klientens tidsgrænse. Tabellen angiver de tre faktiske item-GET med samme almindelige PDF-klient og Accept-header som i målingen.

| Version og sprog | CELLAR-item | HTTP |
|---|---|---:|
| CM 3931/2026 INIT, DA | [DOC_1](https://publications.europa.eu/resource/cellar/60aceaa9-a5d8-11f1-b25c-01aa75ed71a1.0003.02/DOC_1) | 406 |
| ST 8115/2021 INIT, EN | [DOC_1](https://publications.europa.eu/resource/cellar/b32abb0c-a421-11eb-9585-01aa75ed71a1.0001.02/DOC_1) | 406 |
| ST 12969/2026 ADD 1, DA | [DOC_1](https://publications.europa.eu/resource/cellar/dfb89e9c-acf1-11f1-b9e5-01aa75ed71a1.0004.02/DOC_1) | 406 |

For at gentage katalogopslaget sendes denne forespørgsel som GET med parametrene `query` og `format=application/sparql-results+json`. De øvrige to aliaser er `CM_3931_2026_INIT` (DAN) og `ST_8115_2021_INIT` (ENG). [CELLAR SPARQL](https://publications.europa.eu/webapi/rdf/sparql)

```sparql
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?format ?item WHERE {
  ?work owl:sameAs <http://publications.europa.eu/resource/consil/ST_12969_2026_ADD_1> .
  ?e cdm:expression_belongs_to_work ?work ;
     cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/DAN> .
  ?m cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?format .
  ?item cdm:item_belongs_to_manifestation ?m .
} ORDER BY ?format ?item LIMIT 25
```

Den 30. november blev to danske filadresser fra tidligere daterede registeropslag hentet direkte fra Rådets dokumentserver. Kl. 10.50 dansk tid gav ST 12969/2026 ADD 1 HTTP 200, 865.167 byte og 76 fysiske sider. Kl. 10.26 gav ADD 4 HTTP 200, 438.886 byte og syv sider. Begge PDF’er blev behandlet i hukommelsen. Samme udgave af ADD 1 havde givet 406 hos CELLAR. Resultatet dokumenterer en officiel alternativ adresse for denne udgave. Årsagen til CELLARs HTTP 406 er fortsat uafklaret. De to links var allerede belagt i registerkopien. [Rådet, ADD 1 DA](https://data.consilium.europa.eu/doc/document/ST-12969-2026-ADD-1/da/pdf) · [Rådet, ADD 4 DA](https://data.consilium.europa.eu/doc/document/ST-12969-2026-ADD-4/da/pdf)

Den 30. november kl. 10.31 dansk tid blev Digital Services Act indsamlet via PostgreSQL-konfiguration. EU Law Tracker og CELLAR returnerede HTTP 200. Det eksakte dossier gav COM(2020) 825 final og CELEX 52020PC0825. Kildetjek og de URL-kodede SPARQL-forespørgsler ligger i kørselsloggen. Reproduktion sker med `scripts.backend configure` på `2020/0361(COD)` og `collect --pdf-limit 0` i vejledningen. [Law Tracker JSON](https://law-tracker.europa.eu/notice/timeline?reference=2020_361&version=null&lang=en) · [CELLAR](https://publications.europa.eu/webapi/rdf/sparql) · [Opsætning](supabase-setup.md)

## Fase 4, identifikation af nye sager

Identifikationen bruger kun faste endpoints. Brugerens input normaliseres først til et kanonisk token og indsættes derefter URL-kodet i Law Trackers tidslinje eller i en SPARQL-forespørgsel på et præcist CELLAR-alias. Input kan ikke vælge vært, sti eller forespørgselsform. EUR-Lex’ HTML bruges ikke, fordi siderne tidligere gav HTTP 202 med tomt indhold.

| Input | Opslag | Belæg |
|---|---|---|
| Sagsnummer, `COD/2023/0156`, `2023_156` og links fra Law Tracker eller EUR-Lex’ procedureside | `notice/timeline?reference=2023_156` | `noticeHeader.reference` skal være den samme procedure |
| CELEX | `?work owl:sameAs <…/celex/52023PC0258>` og enten `dossier_initiated_by_act_preparatory` eller `work_part_of_dossier` | Præcis én procedure. Et initierende forslag foretrækkes |
| COM og KOM | Samme forespørgsel på `…/comnat/COM_2023_0258_FIN` | Løbenummeret skal være nulpolstret til fire cifre |
| Alle | `?d owl:sameAs <…/procedure/2023_156>` med initierende værk og status | CELEX, COM og CELLAR-status. Afvigende procedure afvises |

Den 30. november 2026 kl. 22.37 dansk tid gav resolveren følgende svar fra udviklingsmiljøet. Alle kald gav HTTP 200 bortset fra den konstruerede procedure. `COD/2023/0156` gav 2023/0156(COD), CELEX 52023PC0258, COM 258/2023 FINAL og status PROP_ADOPTED. `KOM(2026) 590 endelig` gav 2026/0265(COD) og CELEX 52026PC0590. Et dansk EUR-Lex-link med `CELEX%3A52021PC0206` og den vedtagne retsakt `CELEX:32024R1689` gav begge 2021/0106(COD), sidstnævnte via `work_part_of_dossier`. `2020/0361(COD)` blev bekræftet i CELLAR med CELEX 52020PC0825. Law Tracker-linket `procedure/2026_265` gav 2026/0265(COD). Den konstruerede `2099/9999(COD)` gav HTTP 400 i Law Tracker og ingen rækker i CELLAR og blev afvist som uidentificeret. Det samme gjorde `COM(2099) 1`. Samme aften gav aliaset `COM_2023_258_FIN` nul rækker, mens `COM_2023_0258_FIN` gav 2023/0156/COD. [Law Tracker JSON](https://law-tracker.europa.eu/notice/timeline?reference=2023_156&version=null&lang=en) · [CELLAR SPARQL](https://publications.europa.eu/webapi/rdf/sparql)

En fuld produktionskørsel mod en lokal PostgreSQL 16 med fase 1B-checkpointet fra artifact `phase-1b-state-46491493494-1` (SHA-256 `b1add8b7e077e64d1b56b04724246dd3f75bbf8cea638a0397fb32b0d9e7980d`) hentede samme aften Law Tracker, CELLAR og de otte RSS-feeds med HTTP 200. Den indsamlede den nye sag 2020/0361(COD) og bagefter alle fire sager. Kørselslogs med URL’er og HTTP-status ligger i databasens `source_check`. Ingen PDF blev gemt.

## Fase 6B, registeret som primær kilde

Den 1. december 2026 blev Rådets registerkanaler undersøgt med projektets User-Agent. Der blev ikke sendt registersøgninger. Den fulde vurdering, konfiguration og aktivering står i [registerbeskrivelsen](council-register.md). [Datakvalitet](phase-6b-report.md)

| Tid (UTC) | Kald | Svar |
|---|---|---|
| 13.59.20 | `GET https://www.consilium.europa.eu/robots.txt` | HTTP 403, `cf-mitigated: challenge`, HTML med titlen »Browser check – Consilium« |
| 13.59.20 | `GET https://data.consilium.europa.eu/robots.txt` | HTTP 404 |
| ca. 13.59 og 14.01.00 | `GET https://www.consilium.europa.eu/en/register/rss/LD.xml` | HTTP 200, `text/xml`, 322.876 byte, 500 poster (225 ST, 196 WK, 78 CM, 1 PE), 327 med adgangsmeddelelse |
| 14.01.03 | `GET https://www.consilium.europa.eu/en/register/rss/LPD.xml` | HTTP 200, `text/xml`, 220.511 byte, 500 poster |
| ca. 13.59 | `GET https://data.consilium.europa.eu/doc/document/ST-10461-2025-INIT/en/pdf` | HTTP 200, `application/pdf`, 169.629 byte. Behandlet midlertidigt og slettet. |
| 14.00.36 | `HEAD` på `data.consilium.europa.eu/sparql`, `/dump/PublicRegister.zip`, `/dump/codi.ttl` og `/def/codi` | HTTP 404 for alle fire |
| ca. 14.00 og 14.11 | `GET https://data.europa.eu/api/hub/search/…` for datasættene `metadata-council-public-register` og `public-access-requests` | HTTP 200. Begge titler begynder med »[DISCONTINUED]«, ændret 10. marts 2025. |

Kun 4 af LD's 500 poster nævnte et interinstitutionelt sagsnummer. RSS kan derfor ikke erstatte en sagsnummersøgning i registeret. Feedvinduernes udskiftning mellem de automatiske målinger og eftermiddagens aflæsning er beskrevet i registerbeskrivelsen.

## Udvidet dokument-RSS, 1. december 2026

Kl. 15.25 UTC hentede den isolerede målekørsel 22 EN- og 21 DA-endpoints med projektets sædvanlige User-Agent, ét serielt GET pr. kanal. Alle returnerede HTTP 200 og et RSS-channel. XML-parseren bevarer kildefelter og kildeoplyst dato separat fra modtagelsestid. Den besøger ingen links i posterne. Auditfilen angiver hver konkret adresse, UTC-tid, bytes, felter, serier, adgang, interval og overlap. Kontrolkommandoen var `python -m scripts.monitor.rss_audit --checkpoint <kopi-af-6b.sqlite> --measure-storage --output audit.json`. [Observationer](data/phase-6c-feed-audit.json) · [Kørsel](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46678704138) · [Konklusioner og øvrige kilder](phase-6c-report.md)

## Fase 6D, Østrigs parlaments EU-database, 1. december 2026

Alle kald blev sendt serielt fra 21.05 til 21.39 UTC med en gennemsigtig User-Agent. Der var ingen cookies, login eller formularer. Svarene blev kun gemt i sessionens private mappe, ikke i repoet. [Rapport og måling](phase-6d-report.md) · [Måledata](data/phase-6d-at-audit.json)

| Kald | Svar |
|---|---|
| `GET https://www.parlament.gv.at/robots.txt` | HTTP 200, `text/plain`. `User-agent: *` forbyder bl.a. `/eu-internationales/eu-datenbank/dokumentennummer`, `/suche` og enkelte sager fra XXV. GP, men hverken `/Filter/` eller `/gegenstand/XXVIII/EU/…`. |
| `GET …/eu-internationales/eu-datenbank`, `…/leitfaden`, `…/recherchieren/open-data`, `…/daten-und-lizenz/index.html`, `…/services/hilfe/nutzungsbedingungen/index.html` | HTTP 200. Vejledning, open data-katalog (25 CC BY 4.0-datasæt uden EU-dokumentdatabasen) og generelle brugsvilkår (privat, ikke-kommerciel brug). |
| `POST /Filter/api/json/post?jsMode=FIELDS&FBEZ=WFP_030` (samt `WFP_031`, `WFP_032`, `WFP_034`) | HTTP 200, `application/json`, formularfeltdefinitioner |
| `POST /Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030&pageNumber=N&pagesize=100`, krop fx `{"R_07JM":["JM"],"JAMO":["2026"],"R_AEO":["A"],"R_TYP":["KRZL"],"EU":["true"],"SUCH":["public contracts and concessions"]}` | 67 kald, alle HTTP 200. Svartid 0,5–9,8 sekunder (gennemsnit 4,7). Op til 80.778 byte. |
| `GET /gegenstand/{GP}/EU/{nr}?json=TRUE` | 376 kald: HTTP 200 (`application/json`) eller HTTP 303 til grunddokumentets side for versioner. De første ni kald fulgte omdirigeringen til HTML, og klienten blev rettet til ikke at følge den. |
| CELLAR SPARQL, `bif:contains '"List of working papers"'` på rådsdokumenters titler | HTTP 200, 278 træffere fra 2017–2025, ingen fra arbejdsgrupperne for told, telekom eller udbud. ST 11462/2023 findes ikke i CELLAR. |
| `GET https://data.consilium.europa.eu/doc/document/ST-11462-2023-INIT/en/pdf` og syv telekomlister | HTTP 200, `application/pdf`. Kun tekst, udtrukket i hukommelsen. 340.759 byte for ST 11462/2023. |

Begrænsninger: Den robots-forbudte dokumentnummersøgning er ikke kaldt. LIMITE-mærkede WK-lister er ikke forsøgt hentet. Parlamentets dokumentfiler er ikke hentet. Kolonnelayoutet i søgningen er observeret, ikke en garanteret kontrakt.

## Fase 6E, 2. december 2026

Alle kald blev sendt serielt med projektets User-Agent, uden cookies eller login. Rå svar fra Østrigs parlament blev kun gemt i sessionens private cache uden for repoet, så den samme snapshot kunne genbruges til sammenligningen af fase 6D og 6E. Ingen PDF blev gemt; WK-lister og offentlige PDF'er blev læst i hukommelsen. [Rapport](phase-6e-report.md) · [Dokumentdækning](document-coverage-acceptance.md) · [Møder](meeting-consolidation-acceptance.md)

| Tid (UTC) | Kald | Svar |
|---|---|---|
| 11.54 | `POST /Filter/api/json/post?jsMode=FIELDS&FBEZ=WFP_031` og `…WFP_032` | HTTP 200, JSON. WFP_031 (»Gremien«): `R_AKTJM` (AKT/JM), `TOPLUS` (»Auch Dokumente, die diese Sitzung betreffen«), `EUST` (92 organer, fx `WWVERG`, `R-1595` Zollunion, `R-1030` Telekom, `R-0010`/`R-0020` AStV, `AHMFEFW`), `SUCH`. WFP_032: `THEMA` (29), `SG` (216 rådsemnekoder), `AG` (131 organer), `ITYP` (23 typer), `SUCH`, `BASIS`. |
| 11.55 | `POST …jsMode=EVAL&FBEZ=WFP_031&pageNumber=1&pagesize=100`, krop `{"R_AKTJM":["JM"],"JAMO":["202610"],"EUST":["WWVERG"],"TOPLUS":["true"]}` | HTTP 200, 19 rækker. Kolonnerne er `gp, ityp, inr, zukz, datumsort, Datum, Art, Betreff, EU-Nr., Nr., Arbeitsgruppe, Betreff-Standard, RSS-Descr, link`; `Datum` er mødedatoen. Rækkerne omfattede bl.a. WK 16561/26 REV1 og WK 18045/26, som fase 1 kun kendte fra registeret. |
| 11.55 | `…FBEZ=WFP_032…` med `AG=WWVERG` og med `SG=MAP`, oktober 2026 | HTTP 200, 7 og 39 rækker; anden kolonneopstilling (`EU Nr.`, `RSS Title`). Bruges ikke i adapteren. |
| 11.56 | `GET /gegenstand/XXVIII/EU/93427?json=TRUE` (CM 4305/26) og `…/93901` (WK 14815/26), `…/95971` (WK 14963/26) | HTTP 200. Dagsordenen har feltet `agenda` (»Referenzierte Dokumente der Tagesordnung«) med `RAT: 12969/26`, `sessions` 2.10.2026 og `doktyp` `EUTO`. WK 14815/26 har ingen `interinst`, men `samesession` med dagsordenen. WK 14963/26 har `interinst` 2026/0265 COD, fire sessioner og `proposal` → ST 12969/26. |
| 12.18–13.00 og fra 13.30 | Opvarmning og accept-pipeline (WFP_030, WFP_031, sagssider) | Se tal for forespørgsler i [fase 6E-rapporten](phase-6e-report.md). |
| 12.24 | CELLAR SPARQL, `bif:contains '"list of working papers"'` (engelske udtryk, `consil`-aliaser) | HTTP 200 på 1,9 s, 278 træffere 2017–2025, bl.a. sagsspecifikke lister (digital euro, CMDI, EMIR) og kvartalslister (IP, tekniske harmonisering). |
| 12.25–12.40 | `GET https://data.consilium.europa.eu/doc/document/ST-{6172-2022, 5530-2023, 5635-2023, 5446-2024, 6555-2024, 11462-2023, 7921-2021, 11378-2021, 12132-2024, 8474-2024, 12118-2024-REV-1}-…/en/pdf` | HTTP 200, `application/pdf`, 271–1.098 kB. Ét kald gav »Truncated response« og lykkedes ved gentagelse. Ordkoordinater (`pdftotext -bbox`) blev udtrukket i hukommelsen. |
| 12.37 | 43 dokumentfeeds fra Rådets RSS-katalog (22 EN, 21 DA) | Alle HTTP 200, 8.625.092 byte i alt. Gemt privat som fast snapshot for både 6C- og 6E-matchning. |
| 12.32 | `GET https://data.europarl.europa.eu/api/v2/procedures/2023-0156` og `…/events` | HTTP 200 (25,7 og 9,5 kB). Begivenheder (fx 5 trilogmøder 2025–2026) men ingen rådsdokumentnumre. |
| 12.33–12.43 | `GET https://oeil.europarl.europa.eu/oeil/en/procedure-file?reference=…` for de fem sager | HTTP 200 (133–179 kB). Rådsdokumenter: PE-CONS 24/2024 (AI), PE-CONS 49/2023 (Data Act), PE-CONS 62/2026 og 08190/2/2026 (told), intet for udbud og ECF. |
| 12.32 | `GET https://oda.ft.dk/api/Dokument?$filter=substringof('2023/0156',titel)` og et samlenotat-filter | HTTP 200. 0 dokumenter med sagsnummeret; samlenotater til ministerrådsmøder findes. |
| 12.33 | `GET https://secure.ipex.eu/…/COM20230258.do` og `https://ipex.eu/IPEXL-WEB/document/COM-2023-0258` | HTTP 307 til http og en JavaScript-app-skal på 6,9 kB uden data; robots.txt gav HTTP 404. |

**Accept-indsamlingerne 2. december** (lokal database, produktionskoden, kl. 13.30–14.56 UTC):

| Kilde | Kald | Observation |
|---|---|---|
| Østrigs EU-database | 1.073 unikke svar (WFP_030, WFP_031, sagssider), alle hentet live med mindst 4 sekunders mellemrum og derefter genbrugt fra en privat cache | WFP_031's antal (`count`) omfatter Østrigs egne mødereferater (type EUSV, `ityp` EUBTG), som ikke er rådsdokumenter: 40 af 64 sessionslister havde flere rækker end dokumenter. Fritekstsøgningen »List of working papers« har tre sider for 2021 |
| CELLAR, PDF | Fire PDF/A-filer | HTTP 406 på `Accept: application/pdf,application/octet-stream`; HTTP 200 `application/pdf;type=pdfa2a` med et ekstra `*/*;q=0.1` |
| `data.consilium.europa.eu` | WK-lister (275 læst med den endelige parser) og offentlige PDF'er, i hukommelsen | Lister uden kolonneoverskrift (ST 9148/25), referencer brudt over to linjer (ST 12845/24, ST 13642/24, ST 6555/24) og referencer helt uden version (ST 9148/25) |
| `www.consilium.europa.eu/robots.txt` og mødesiden `…/meetings/compet/2026/12/03/` | Ét GET hver, ca. kl. 15.20 | HTTP 403, HTML-siden »Browser check - Consilium«. Ikke forsøgt omgået |
| GitHub Actions | API | `document-rss.yml`: første planlagte kørsel kl. 14.10 (planlagt 12.47) blev sprunget over (variablen ikke sat). Fase 5A fejlede kl. 15.05 med »HTTP 503: Egress is over the account limit« ved hentning af et artefakt. Ingen produktionskørsel i dagvinduet pr. kl. 19.56 |

Observationer af GitHub Actions (repositoriets API, 2. december kl. 11.50–12.30 UTC): `document-rss.yml` (aktiv siden 1. december 15.47) havde **ingen kørsler**. Den daglige produktion kørte manuelt 1. december 11.28; de planlagte kørsler kom 1. december 22.52 (springes over, allerede kørt) og 2. december 00.02 (springes over, før kl. 06 dansk tid). Ingen planlagt kørsel for 2. december var startet kl. 12.30. Repository-variabler kan ikke læses med sessionens adgang.

## Sagssiden og Østrigs EU-database, 3. december 2026

Manuelle opslag ved fejlsøgning af sagssiden. Fire anmodninger med mindst 3 sekunders mellemrum, user-agent `EU-Legislative-Monitor`, ingen filer hentet:

| Anmodning | Status | Observation |
|---|---|---|
| `GET https://www.parlament.gv.at/gegenstand/XXVIII/EU/105993?json=TRUE` (CM 5224/2026) | 200 | `classification` PUBLIC. Filen vises på siden (`/dokument/XXVIII/EU/105993/imfname_….pdf`). Gruppe `Gruppe "Wettbewerbsfähigkeit und Wachstum" – Binnenmarkt` med kode `EUST=WWBIN`. Titlen (dagsorden, `doktyp` EUTO) navngiver organet på engelsk: »ATT. WORKING PARTY ON COMPETITIVENESS AND GROWTH (Internal Market) - AFFORDABLE HOUSING ACT Date: …«. |
| `POST …/Filter/api/json/post?jsMode=EVAL&FBEZ=WFP_030` med `SUCH=15648/26`, `JAMO=2026` | 200 | 4 træf. ST 15648/26 INIT = `/gegenstand/XXVIII/EU/103696`. |
| `GET …/gegenstand/XXVIII/EU/103696?json=TRUE` (ST 15648/2026 INIT) | 200 | Gruppen er `Rat "Wettbewerbsfähigkeit (Binnenmarkt, Industrie, Forschung und Raumfahrt)", Ausschuss der Ständigen Vertreter (AStV) - 1. Teil` med kode `RWFKT`. Sessionerne er 18.11.2026, 03.12.2026 og **04.12.2026**. |
| `GET …/gegenstand/XXVIII/EU/103969?json=TRUE` (REV 1) | 303 | Videresendelse til basisemnet, som beskrevet i fase 6D. Ikke fulgt. |

Konsekvenser og begrænsninger:

- **4. december-mødet** for ST 15648/2026 stammer fra den østrigske sessionsliste. Adapteren registrerer sagens behandling på sessionen som *sandsynlig* (`record_sessions`). Gruppenavnet nævner både Rådet og Coreper. `monitor.body_family` tester Coreper (»1. Teil«) før Rådet, så sessionen klassificeres som Coreper I. Det er ikke ændret i databasen. Sagssiden gentager nu ikke et dokument under et sandsynligt eller muligt møde, når dokumentet allerede står under et bekræftet møde (`web/lib/feed.ts`). Den sammensatte gruppe vises som »Competitiveness Council (…) / Coreper I«.
- **Offentlig uden link**: Adapteren læser aldrig Parlamentets filer. Den registrerer PUBLIC med vist fil som en svag offentlighedsangivelse uden fil-URL. Appen linker til emnesiden (`/gegenstand/{GP}/EU/{nr}`) fra kildebeviset (`monitor_evidence`, kilde `parlament_at`). Det sker kun for offentlige versioner uden officiel fil.
- **Direkte link til engelske PDF'er** (tilføjet samme dag): Emnesidens JSON angiver filens adresse i `content.document.list.data.links[].documents[]` (`type` PDF, `link` `/dokument/{GP}/EU/{nr}/imfname_….pdf`). Det samme gælder hver kopi under `samemat`. For en kopi markeret PUBLIC med vist fil og sproget `englisch` gemmer adapteren adressen som `at_file_link` på sprogfaktummet (`{version}@en`). Den gemmes ikke som `url`, så indekseringen (`access.files`) henter eller indekserer den aldrig. Filen requestes ikke. Kun stier, der præcis matcher `/dokument/[A-Z]+/EU/\d+/[A-Za-z0-9_.-]+\.pdf` på `www.parlament.gv.at`, accepteres. Tyske kopier (`deutsch`, også »deutsch (orginalsprache englisch)«) får intet direkte link og beholder linket til emnesiden. Migrationen `20261203000100_source_file_links.sql` tilføjer den genererede kolonne `monitor.source_observation.file_link`. Kolonnen er kun udfyldt for offentlige engelske `parlament_at`-kopier med en gyldig adresse. Den tilføjer også visningen `public.monitor_source_files` (seneste observation pr. kopi), fordi `authenticated` ikke må læse `payload`. Appen validerer adressen igen (`austrianFileLink`) og viser »EN · AT«.
  - Cache: Emner, der blev cachet før denne ændring, og som har en offentlig fil, læses én gang igen ved næste kørsel. Det sker inden for det normale emne- og anmodningsbudget. Når budgettet er brugt, bruges den gamle cache uændret, og genlæsningen sker i en senere kørsel.
  - Begrænsning: Det målte checkpoint indeholder ingen `parlament_at`-data. Linket er derfor verificeret med enhedstests (`tests/test_parlament_at.py`, `tests/web/case-page.test.mjs`) og et lokalt, syntetisk browsertjek. Den syntetiske observation blev fjernet igen bagefter. Linket er ikke verificeret mod live-data. Ingen nye live-anmodninger er sendt for at udvikle ændringen. Adressen i eksemplet ovenfor (CM 5224/2026) blev observeret i det tidligere opslag.
  - **Rettelse samme dag (fejl i genlæsningen)**: Sagssiden linkede stadig til emnesiden for CM 5224/2026. Årsag: Et emne, der allerede var behandlet for sagen (`state` »processed«), kommer kun i køen igen efter emnernes genbesøgsinterval (`MONITOR_AT_ITEM_REVISIT_DAYS`, 90 dage) eller ved en ændret søgerække. Cachen blev derfor aldrig spurgt, og filadressen blev ikke gemt. `revisit_items` sætter nu et behandlet sagsdokument (bekræftet, sandsynligt eller muligt) tilbage i køen med oprindelsen `links`, når dets cachede emne mangler fillinks og viser en offentlig fil. Det læses inden for det normale budget; derefter ikke igen før genbesøgsintervallet. Test: `tests/test_parlament_at.py` (`test_processed_case_document_cached_before_file_links_is_read_again_in_the_next_run`, fejler uden rettelsen).
  - Live-kontrol 3. december 2026: én anmodning, `GET https://www.parlament.gv.at/gegenstand/XXVIII/EU/105993?json=TRUE`, HTTP 200, `application/json`. Emnet er `EU-V: Tagesordnung` (`doktyp` EUTO), `base` »RAT|CM 5224/26«, `classification` PUBLIC, `language` »englisch«. `content.document.list.data.links[0].documents[0]` er `{"link": "/dokument/XXVIII/EU/105993/imfname_11708943.pdf", "type": "PDF"}`. Parseren (`item`) giver dermed `file_link` for kopien. PDF'en blev ikke hentet. Om produktionen viser »EN · AT«, afhænger af, at migrationen `20261203000100_source_file_links.sql` er kørt, og at næste indsamling har læst emnet igen. Det er ikke verificeret her (ingen adgang til produktionsdatabasen).
- **Tyske gruppenavne**: Kun dagsordener (CM) navngiver organet på engelsk. Andre dokumenter har kun den tyske gruppe. Appen bruger det engelske navn fra en dagsorden med samme gruppekode i sagen. Ellers bruger den en oversættelse, når alle dele er kendte, og ellers vises det tyske navn uændret.

## Statusblad på eu.dk via Folketingets åbne data, 3. december 2026

Brugeren ønskede, at COM-nummeret i sagshovedet linker til forslagets statusblad på eu.dk. Brugeren oplyste adressen for udbudsforordningen: `https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm`.

- **eu.dk kan ikke læses automatisk.** `GET https://www.eu.dk/` og `/robots.txt` gav HTTP 403 med en Cloudflare-browserkontrol (»Just a moment...«). WebFetch fik HTTP 403 på tre eu.dk-sider. Det samme gjaldt `https://www.ft.dk/da/dokumenter/aabne_data` og PDF'en med Folketingets vilkår for åbne data. Kontrollen er ikke omgået, og eu.dk requestes aldrig af appen. Adressen linkes kun.
- **Samlingen kan ikke udledes af COM-nummeret.** Ifølge websøgning ligger materiale til KOM(2026) 0590 (dateret 9. september 2026) under samling `20261`, KOM(2026) 0011 og 0016 under `20252` og KOM(2025)-forslag under `20251`.
- **Folketingets åbne data (ODA)** angiver samlingen. Live-opslag den 3. december 2026 gav alle HTTP 200 `application/json; charset=utf-8`:
  - `GET https://oda.ft.dk/api/Sagstype?$format=json` viser, at type 7 er »Kommissionsforslag«.
  - `GET https://oda.ft.dk/api/Sag?$format=json&$filter=typeid eq 7 and nummer eq 'KOM (2026) 0590'&$expand=Periode&$select=id,nummer,Periode/kode` gav præcis én sag: `{"Periode":{"kode":"20261"},"id":105834,"nummer":"KOM (2026) 0590"}`. Adapteren dannede ud fra svaret præcis den adresse, brugeren oplyste.
  - Opslaget på KOM (2026) 0011 og KOM (2025) 0046 gav samlingerne `20261` og `20251`. KOM (2026) 0011 har altså én ODA-sag i `20261`, selv om et bilag på eu.dk ligger under `20252`. ODA angiver sagens nuværende samling. Statusbladets adresse for et sådant forslag er ikke kontrolleret, fordi eu.dk ikke kan læses.
  - 100 af 784 KOM (2025)-sager havde ingen dubletter af `nummer`.
  - `https://oda.ft.dk/robots.txt` gav HTTP 404.
- **Adapter** `scripts/monitor/sources/ft_oda.py`:
  - Den laver ét opslag pr. sag og kørsel med sagens COM-nummer. Nummeret tages fra CELLAR i kørslen, ellers fra den tidligere visning, ellers fra sagens studie.
  - Præcis én sag med en gyldig samling (`\d{4}[12]`) giver faktummet `eu_dk_status_url` (samt `ft_session` og `ft_case_number`) på sagen. Det havner i `monitor.legislative_case.details`.
  - Ingen sag, flere sager eller en ugyldig samling giver ingen adresse, kun et tjek (`not_found`, `ambiguous` eller `failed`). Der gættes aldrig.
  - JOIN-, SWD- og SEC-numre slås ikke op.
  - `MONITOR_FT_MODE=off` slår opslaget fra. Værten `oda.ft.dk` er føjet til `scripts/monitor/http.py`.
- **Web**: `euDkStatusLink` (`web/lib/document-labels.ts`) accepterer kun `https://www.eu.dk/samling/{samling}/kommissionsforslag/kom({år}){nnnn}/index.htm` uden forespørgsel. Ellers vises COM-nummeret uden link.
- **Vilkår**: Folketingets vilkår for åbne data kunne ikke læses (HTTP 403). ODA er udgivet som åbne data, og opslaget er på én forespørgsel pr. sag pr. dag. Vilkårene bør bekræftes af ejeren.

## Statusbladets titel fra ODA og populærtitler, 4. december 2026

Brugeren ønskede, at sagssidens overskrift er titlen fra statusbladet på eu.dk i stedet for hele den engelske titel, og at menuen viser en populærtitel, som brugeren selv angiver.

- **Hvorfor kun én sag havde en titel i menuen.** Menuen viste `short_title`, som kommer fra EU Law Trackers `noticeHeader.titleShort`. Live-opslag `GET https://law-tracker.europa.eu/notice/timeline?reference={år}_{nr}&version=null&lang=en` 4. december 2026 kl. ca. 08.15 UTC gav HTTP 200 for alle fire sager. Kun 2025/0358(COD) har `titleShort` (»European Business Wallet: digital identity, secure data exchange and legal notifications for simple, digital business«). For 2022/0155(COD), 2026/0013(COD) og 2026/0286(COD) er `titleShort` tom, så menuen faldt tilbage til sagsnummeret. Udbudsforordningen har et fast navn i `web/lib/format.ts`. Svarene gav COM-numrene COM/2025/838, COM/2022/209, COM/2026/16 og COM/2026/681.
- **ODA-feltet `titelkort`.** `GET https://oda.ft.dk/api/Sag?$format=json&$filter=typeid eq 7 and nummer eq '…'&$expand=Periode&$select=id,nummer,titelkort,Periode/kode` 4. december 2026 kl. 08.15–08.20 UTC, alle HTTP 200 `application/json; charset=utf-8`, præcis én sag hver:

  | Sag | ODA-nummer | ODA-id | Samling | `titelkort` (som modtaget) |
  |---|---|---|---|---|
  | 2026/0265(COD) | KOM (2026) 0590 | 105834 | 20261 | »Forslag til FORORDNING om offentlige udbud« |
  | 2025/0358(COD) | KOM (2025) 0838 | 103741 | 20251 | »Forslag til forordning om europæiske virksomhedstegnebøger« |
  | 2022/0155(COD) | KOM (2022) 0209 | 92290 | 20221 | »Forslag til forordning om bekæmpelse af seksuelt misbrug af børn (CSA-forordningen)\n\n« |
  | 2026/0013(COD) | KOM (2026) 0016 | 104397 | 20261 | »Forslag til FORORDNING om digitale net« |
  | 2026/0286(COD) | KOM (2026) 0681 | 105927 | 20261 | »Forslag til forordning EU KIDS ACT « |

  Feltet `titel` er den fulde danske titel (for KOM (2026) 0590 over 500 tegn). `titelkort` antages at være statusbladets overskrift. Det kunne ikke sammenholdes med eu.dk, fordi eu.dk svarer med en browserkontrol (se ovenfor).
- **Adapter**: `ft_oda` vælger nu også `titelkort` i samme ene forespørgsel og gemmer faktummet `ft_title` på sagen (i `monitor.legislative_case.details`), når ODA har præcis én sag. Mellemrum og linjeskift samles til ét mellemrum. Store og små bogstaver bevares som i ODA. Titlen afkortes ved 300 tegn som værn. Ingen ny forespørgsel og ingen ny vært.
- **Web**: Sagssidens overskrift (og kortet under »Mine sager«, når der ikke er en populærtitel) bruger `details.ft_title`. Uden ODA-titel bruges det hidtidige navn (fast navn, Law Trackers kortitel eller titlen). Den fulde titel vises stadig som værktøjstip på overskriften. De eksisterende sager får ODA-titlen ved den første daglige kørsel med den nye kode.
- **Populærtitel**: brugerens eget navn for en fulgt sag (`public.monitor_watches.label`), højst 22 tegn. Det vises i menuen, i topbjælken, på kortene under »Mine sager« og under Indstillinger. Grænsen er målt på brugerens skærmbillede (skalering 1,5): menupunktets tekstfelt er ca. 144 CSS-px, og »Affordable housing act« (22 tegn) fylder ca. 147 px. Længere tekst afkortes med »…« som værn. Navnet afvises (ikke afkortes), hvis det er for langt.

## Dokumenthoveder: måling af PDF-behandling, 4. december 2026

Formål: at måle forskellen mellem den tidligere behandling (alle sider) og dokumenthovedet (første side, højst 4.000 tegn) på de samme offentlige filer. [Lagerforbrug og dataindsamling](storage-optimization.md)

- **Udvalg.** De 16 PDF-filer, som produktionskørslen den 4. december 2026 havde læst (`measurement.json` i artefaktet `production-report-47300756320-1` fra Actions-kørsel 47300756320). Ingen andre filer.
- **Kommando.** `python tests/performance/pdf_headers.py --report measurement.json --state monitor.sqlite`. Hver fil blev hentet én gang med indsamlerens egen HTTP-klient (kun HTTPS og tilladte værter, højst 16 MiB) fra 13.56 UTC og konverteret med de samme værn som i drift (PDF-signatur, 25 s, 512 MiB hukommelse). PDF-bytes lå kun i hukommelsen og blev givet til Poppler på stdin; teksten passerede kun indsamlerens anonyme midlertidige fil, som slettes straks. Der blev ikke skrevet PDF-data eller tekst til log eller rapport; rapporten har kun størrelser, sidetal, tider og HTTP-status.
- **Svar.** Alle 16 forespørgsler gav HTTP 200 `application/pdf`, i alt 8.174.058 byte:

  | Fil | Byte | Sider | Emne fundet på side 1 |
  |---|---:|---:|---|
  | [COM 1100/2026 FINAL, da, DOC_1](https://publications.europa.eu/resource/cellar/ce41d25c-de86-11f1-ba80-01aa75ed71a1.0004.02/DOC_1) | 543.702 | 76 | nej |
  | [COM 1100/2026 FINAL, en, DOC_1](https://publications.europa.eu/resource/cellar/ce41d25c-de86-11f1-ba80-01aa75ed71a1.0001.02/DOC_1) | 544.453 | 72 | nej |
  | [CM 5187/2026 INIT, en](https://data.consilium.europa.eu/doc/document/CM-5187-2026-INIT/en/pdf) | 184.053 | 1 | ja |
  | [ST 15798/2026 ADD 1, da](https://data.consilium.europa.eu/doc/document/ST-15798-2026-ADD-1/da/pdf) | 345.085 | 12 | ja |
  | [ST 15798/2026 ADD 1, en](https://data.consilium.europa.eu/doc/document/ST-15798-2026-ADD-1/en/pdf) | 324.021 | 12 | ja |
  | [ST 15798/2026 INIT, da](https://data.consilium.europa.eu/doc/document/ST-15798-2026-INIT/da/pdf) | 886.351 | 77 | ja |
  | [COM 1100/2026 FINAL, da, DOC_2](https://publications.europa.eu/resource/cellar/ce41d25c-de86-11f1-ba80-01aa75ed71a1.0004.02/DOC_2) | 135.577 | 11 | nej |
  | [COM 1100/2026 FINAL, en, DOC_2](https://publications.europa.eu/resource/cellar/ce41d25c-de86-11f1-ba80-01aa75ed71a1.0001.02/DOC_2) | 133.427 | 11 | nej |
  | [ST 5673/2024 INIT, da](https://data.consilium.europa.eu/doc/document/ST-5673-2024-INIT/da/pdf) | 307.050 | 8 | nej |
  | [ST 13105/2026 INIT, en](https://data.consilium.europa.eu/doc/document/ST-13105-2026-INIT/en/pdf) | 332.218 | 10 | nej |
  | [ST 12888/2026 INIT, da](https://data.consilium.europa.eu/doc/document/ST-12888-2026-INIT/da/pdf) | 329.214 | 6 | ja |
  | [ST 10346/2026 ADD 1, da](https://data.consilium.europa.eu/doc/document/ST-10346-2026-ADD-1/da/pdf) | 313.967 | 2 | ja |
  | [ST 5600/2026 ADD 2, en (CELLAR)](https://publications.europa.eu/resource/cellar/fa79c42f-f77a-11f0-b9bc-01aa75ed71a1.0001.02/DOC_1) | 2.648.231 | 160 | ja |
  | [ST 10104/2026 ADD 1, en (CELLAR)](https://publications.europa.eu/resource/cellar/276c1e52-5ff1-11f1-9af0-01aa75ed71a1.0001.02/DOC_1) | 451.029 | 24 | ja |
  | [ST 12969/2026 ADD 4, en](https://data.consilium.europa.eu/doc/document/ST-12969-2026-ADD-4/en/pdf) | 439.279 | 6 | ja |
  | [ST 12967/2026 ADD 4, en (CELLAR)](https://publications.europa.eu/resource/cellar/82da6b3b-ad2a-11f1-b9e5-01aa75ed71a1.0001.02/DOC_1) | 256.401 | 4 | ja |

- **Resultat.** Alle sider: 492 sider, 1.741.703 byte tekst (UTF-8), 3,622 s, heraf 3,181 s CPU i Poppler. Første side: 16 sider, 27.301 byte, 0,578 s, heraf 0,378 s CPU. Samme bytes blev konverteret begge gange, så downloadmængden er den samme (8.174.058 byte).
- **Dansk udgave, der ikke ville være hentet.** I denne batch 1 fil (ST 15798/2026 ADD 1, da, 345.085 byte), fordi den engelske udgave af samme version og komponent gav et dokumenthoved med emnefelt. Tallet er et skøn for batchen: den nye rotation bruger den frigjorte plads til andre filer.
- **Begrænsninger.** Emnefeltet blev ikke fundet i Kommissionens dokumenter fra CELLAR (COM 1100/2026, begge sprog og komponenter), i ST 5673/2024 INIT (da) og i ST 13105/2026 INIT (en). Parseren (`header_subject`, samme regel som webappens `parseHeader`) genkender kun et emnefelt af typen »Subject:/Vedr.:«. For sådanne dokumenter hentes den danske udgave fortsat, som før. Måling af tid er fra én kørsel på én maskine.
- **Enkeltkontrol.** Før målingen gav `curl -sS -o /dev/null -w '%{http_code} %{content_type} %{size_download}'` på [CM 5187/2026 INIT, en](https://data.consilium.europa.eu/doc/document/CM-5187-2026-INIT/en/pdf) HTTP 200 `application/pdf`, 184.053 byte. Filen blev ikke gemt.

## Produktionskørsel 47788094253, 7. december 2026

[Kørslen](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/47788094253) (manuel, `main` c4f4167) publicerede, men GitHub afbrød jobbet ved tidsgrænsen på 40 minutter; den sekundære checkpointkopi blev ikke uploadet. Kilde: jobbets log og rapporten i kørslens summary.

- **Tidsforbrug.** Målingen tog 2.349,19 s mod 671,9 s i [kørsel 47656672753](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/47656672753) (6. december), som havde 0 fejl fra Østrigs EU-database.
- **Østrigs EU-database.** robots.txt blev læst, derefter gav alle forespørgsler fejl uden HTTP-svar. Rapportens 106 linjer er 54 forespørgsler: 52 i adapterens kø (hver med klientens linje og sagens linje) og 2 fra WK-listernes opslag i samme database. 1 forespørgsel fik `[Errno 104] Connection reset by peer`, resten `[Errno 101] Network is unreachable`. Forskellen på ca. 1.680 s mod kørslen 6. december svarer til ca. 31 s pr. forespørgsel, dvs. to forsøg med klientens 16 sekunders timeout. Det er en slutning ud fra tidsforbruget; de enkelte forsøgs varighed er ikke logget. Python 3.11+ rejser ved flere adresser kun den sidste fejl. Runneren prøver IPv4 før IPv6 og har ingen IPv6-rute, så »unreachable« er IPv6-forsøget, og IPv4-forsøget før det fejlede også ([diagnose](austrian-api-diagnostics.md)). Rapportens øvrige 137 problemlinjer: 86 `delayed_poll` fra RSS-indbakken (to pr. kanal, fra før grænsen blev hævet til 30 timer i #26), 40 RSS-titler (nedenfor) og 9 CELLAR/identitet.
- **RSS-poster uden fortolket dokumentnummer.** De 40 linjer var 4 titler i LD-feedet gentaget for hver af de 10 sager. En aflæsning af `https://www.consilium.europa.eu/en/register/rss/LD.xml` og `LPD.xml` samme dag (ca. kl. 10.10 UTC, 500 poster i hvert feed; kørslens vinduer havde 499 af 500 poster fælles med forrige observation) gav netop disse titler, alle i LD: `ST 16537 2026 ADD 1 DCL 1`, `ST 16537 2026 DCL 1`, `ST 16538 2026 DCL 1` og `WK 16138 2023 REV 2 DCL 1`. LPD havde ingen. Produktionens feedparser brugte den smalle grammatik uden `DCL` (afklassificeret version) og serierne AD/XT, som dokumentfeedarkivet allerede brugte. Hver DCL-udgave er sin egen version med samme grunddokument; den sammenlægges ikke med INIT, ADD eller REV.

## Flersprogede dokumenter i Østrigs EU-database, 7. december 2026

Brugeren bad om, at dokumenter fra Østrigs EU-database linker direkte til PDF'en. I dag linker de kun til emnesiden. Brugerens eksempel var sagen 2026/0268(COD) (COM(2026) 599), hvor ST 16880/2026 (»Opinion on the application of the Principles of Subsidiarity and Proportionality«, dateret 3. december 2026) linkede til emnesiden `https://www.parlament.gv.at/gegenstand/XXVIII/EU/107944` (»Offentlig · AT«). Emnesiden viser filen `https://www.parlament.gv.at/dokument/XXVIII/EU/107944/imfname_11714026.pdf`.

To manuelle anmodninger med 8 sekunders mellemrum, curls standard-user-agent (curl 8.5.0). Ingen filer blev hentet:

| Tid (UTC) | Anmodning | Status | Observation |
|---|---|---|---|
| 12.08.16 | `GET https://www.parlament.gv.at/robots.txt` | 200 `text/plain` | Tillader `/gegenstand/XXVIII/EU/107944` for alle user-agents. Spærrer stadig `/eu-internationales/eu-datenbank/dokumentennummer`. |
| 12.08.24 | `GET https://www.parlament.gv.at/gegenstand/XXVIII/EU/107944?json=TRUE` | 200 `application/json`, 7.251 byte | `pagetype` »eugeschichtsseite«, `type` »EU-V: U32 Offizielles Ratsdokument«, `doktyp` EUST, `base` »RAT\|16880/26«, `classification` PUBLIC, **`language` »mehrsprachig«**, `date` 03.12.2026, `arrival_date` 04.12.2026, `interinst` »2026/0268 COD«, `samemat` null. `content.document.list.data.links[0].documents[0]` er `{"link": "/dokument/XXVIII/EU/107944/imfname_11714026.pdf", "type": "PDF"}`. |

- **Årsag.** Adapteren gemte kun filadressen for en offentlig *engelsk* kopi (`at_file_link` på sprogfaktummet `{version}@en`). »mehrsprachig« giver intet enkelt sprog (`_language` er `None`). Kopien fik derfor hverken et sprogfaktum eller en filadresse, og appen faldt tilbage til emnesiden. Titlen tyder på en oversendelse fra Rådet af et nationalt parlaments udtalelse (følgebrev og udtalelse i én fil). Filens indhold er ikke undersøgt, fordi adapteren aldrig henter Parlamentets filer.
- **Ændring i adapteren.** `item` registrerer nu »mehrsprachig« (også »mehrsprachig (orginalsprache …)«) som `multilingual` på emnet og på hver kopi under `samemat`. For en kopi markeret PUBLIC, med vist fil og gyldig adresse, gemmes adressen som `at_file_link` med `at_file_language` »mul« (ISO 639-2 for flere sprog) på **versionsfaktummet** for kopien. Faktummets kildebelæg er fortsat emnesiden. Der oprettes intet sprogfaktum. Der opfindes altså intet sprog, og der opstår ingen sprogudgave, ingen hændelse »Ny offentlig sprogudgave« og intet at indeksere. Filen requestes aldrig. Tyske kopier får fortsat intet direkte link.
- **Cache.** Emner, der blev cachet før ændringen (`languages_checked` mangler), og som viser en offentlig fil på et sprog, adapteren ikke kender, læses én gang igen inden for det normale budget. Det samme mønster bruges for fillinks fra 3. december. Det koster én anmodning pr. berørt emne. Emner med kendte sprog og emner uden offentlig fil læses ikke igen.
- **Migration `20261207000100_multilingual_source_files.sql`.** Den genererede kolonne `monitor.source_observation.file_link` udfyldes nu også for en `parlament_at`-versionsobservation med `at_file_language` »mul« og `at_marking` PUBLIC. For begge typer kræver kolonnen nu også `at_file_shown = true` i samme observation. Indsamleren beholder nemlig tidligere værdier (adgang, adresse), når en senere observation udelader dem. Uden kravet ville en fil, der senere ikke længere vises, beholde sit link. Visningen `public.monitor_source_files` har samme navn, kolonner og rettigheder. Den giver `language` »en« (seneste observation pr. engelsk kopi, som før) eller »mul« (seneste observation pr. version og emneside). Kolonnens rettighed fjernes, før kolonnen slettes. PostgreSQL beholder ellers rettigheden på den slettede kolonne, og skemaverifikationen (`scripts/supabase_install.py verify`) melder den som uventet.
  - Migrationen omskriver `monitor.source_observation` én gang. Det kræver midlertidig ekstra plads svarende til tabellens størrelse. Lokalt på PostgreSQL 16 med 300.000 syntetiske observationer (173 MB) tog den 1,8 s, og tabellen fyldte 148 MB bagefter. Med samme data brugte appens opslag (`entity_key IN (…)`) primærnøglens indeks i begge dele af visningen: 0,17 ms.
- **Appen.** Sagssiden læser `{version}@en` og `{version}` fra visningen og foretrækker en engelsk kopi. En flersproget fil vises som »PDF · AT« med et direkte link til PDF'en. Den har dansk tilgængeligt navn »Åbn flersproget PDF – … – i Østrigs parlaments EU-database« og mouseover-teksten »Databasen angiver filen som flersproget«. »EN · AT« og fallback'en »Offentlig · AT« er uændrede. Adressen valideres igen i appen (`austrianFileLink`).
- **Begrænsninger.** Ændringen er ikke verificeret mod produktionsdatabasen, fordi der ikke er adgang til den herfra. Linket i produktionen kræver, at migrationen er installeret med **Fase 5A**, og at den næste østrigske kørsel har læst emnet igen. Indtil migrationen er installeret, viser appen som før »Offentlig · AT«. Kopier på andre sprog end engelsk og flere sprog (fx tysk eller fransk) får fortsat intet direkte link.
