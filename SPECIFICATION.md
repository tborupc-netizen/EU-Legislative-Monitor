# EU Legislative Monitor – kravspecifikation v0.1

## Formål og afgrænsning
Et privat, dansk arbejdsredskab til at følge selvvalgte EU-lovgivningssager, primært behandlingen i Rådet for Den Europæiske Union. Prioritér enkelt, struktureret og troværdigt overblik, lave driftsudgifter og vedligeholdelse. Første test: Public Procurement Act / udbudsforordningen (arbejdsidentifikatorer 2026/0265(COD), COM(2026) 590, CELEX 52026PC0590; validér mod officielle kilder før brug). Ingen påstand om komplet dækning før validering.

## MVP – funktionelle krav
- Opret/arkivér lovgivningssager via EUR-Lex-link, CELEX-, COM- eller interinstitutionelt sagsnummer; vis titel, status, identifikatorer, relevante rådsorganer og kildelinks. Redigér visningsnavn og supplerende søgeord.
- Importér og overvåg dokumentmetadata med sagsnummer, titel, alternative betegnelser, dokumenthenvisninger og supplerende emnekoder. Medtag også dokumenter uden sagsnummer, når relevans kan dokumenteres; markér mulige matches, tillad manuel tilknytning/fravalg og bevar fravalg ved næste synkronisering.
- Medtag alle fundne relevante registerposter uanset adgangsstatus, også WK-dokumenter uden offentlig PDF. Vis nummer, original titel, dato, type, eventuelle emnekoder, afsender/modtager og sagsrelation, hvor kilden faktisk leverer dem. Vis offentlig, delvis offentlig, ikke offentlig eller uafklaret; LIMITE separat. Vis intet PDF-link uden grundlag; fejl ved download er ikke ensbetydende med ikke-offentlighed.
- Én række pr. grunddokument (institution, serie, nummer, år); udfold INIT, REV, ADD, COR og sammensatte versionsbetegnelser. Nyeste hovedrevision som standard; tillæg/rettelser bevares separat under deres respektive version. Sprogversioner under samme version. Vis adgang pr. version/sprog, og synliggør tidligere tilgængelige versioner hvis den seneste ikke er offentlig. COM og Rådets ST-kopi kan forbindes, men ikke uden videre slås sammen til én identitet.
- Dansk dokumentleksikon med forklaring af ST, WK, CM, COM, SWD, JOIN, C, SEC og revisionskoder; verificér betegnelser og adskil institutioner. Forklar funktionelle kategorier (kompromistekst, dagsorden, bemærkninger mv.) og markér udledte kategorier.
- Kommende og afholdte møder i arbejdsgrupper, udvalg, Coreper I/II og ministerråd. Vis organ, møde-id, dato, status, dagsordenspunkter, kilde og dokumentreferencer. Skeln mellem bekræftet behandling og relevant arbejdsgruppe med uafklaret dagsorden. Bevar ændrede datoer og aflysninger.
- Dokumenter kan tilhøre flere sager og ingen, ét eller flere møder. Møder kan vedrøre flere sager. Dokumenter uden mødetilknytning skal altid være synlige i den samlede oversigt og i en særskilt filtervisning. Bevar konkret dokumentversion ved møderelation, når kilden angiver den. Brug aldrig dokumentdato alene som bevis for mødetilknytning.
- Søg pr. sag i metadata og tilgængelig dansk/engelsk fuldtekst, inkl. tidligere versioner, med ord, eksakte fraser, AND/OR/NOT, tekstuddrag og sidetal. Saml søgeresultater pr. grunddokument, men vis matchende version og sprog. Filtre: type, dato, adgangsstatus, møde/uden møde, nye ændringer, sprog. Andre sprog kan vises som kildelinks, men indekseres ikke.
- Daglig automatisk synkronisering; foreslået morgenkørsel ca. kl. 06 dansk tid (håndtér UTC/sommertid, ikke garanteret minutpræcision). Manuel opdatering via kontrolleret kø/job. Vis seneste vellykkede kørsel, kildestatus og evt. fejl.
- Én samlet mail pr. bruger pr. dag ved ændringer: nye dokumenter inkl. ikke-offentlige, nye revisioner/tillæg/rettelser, offentliggørelser, nye relevante møder, ændrede dagsordener, flytninger/aflysninger. Gruppér efter sag, link til portal og kilder. Ingen mail uden ændringer; første import etablerer baseline. Ved fejl genoptag uden dubletter og uden tab af hændelser; adskil ukendt kildestatus fra reelle ændringer. Mailindstillinger pr. sag, modtager og mulighed for pause.
- Privat login, ingen offentligt tilgængelige brugerindstillinger, ingen hemmelige nøgler i klient eller GitHub.

## UI / designsystem (krav)
Brug officiel shadcn/ui (https://ui.shadcn.com/), Next.js App Router, TypeScript, Tailwind CSS og Lucide. Brug officiel CLI og dokumentation; vælg én kompatibel komponentvariant ved init, lås afhængigheder og commit lockfile. Komponenter i `components/ui/`, domænekomponenter separat. Brug semantiske designtokens, lys neutral palet, afdæmpede farver, kompakt men læselig typografi, dansk brugergrænseflade og originale kildetitler. Responsiv, tastaturbetjent og med synlig fokusmarkering. Status må ikke kun kommunikeres med farve.

| Område | Komponenter |
|---|---|
| Navigation | Sidebar, Breadcrumb, Sheet til mobil |
| Dashboard | Card (få), Table, Button, Badge hvor status kræver det |
| Sagsvisning | Tabs: Overblik, Dokumenter, Møder; evt. Danmark senere |
| Dokumenter | Table/Data Table, TanStack Table ved behov, Input, Select, Dropdown Menu, Pagination, Collapsible/Accordion |
| Forklaringer | Tooltip/Popover med tastaturadgang |
| Opret sag og indstillinger | Dialog, Input, Field/Label, Switch, Checkbox |
| Kildestatus og fejl | Alert, Empty, Skeleton, Toast |

Overblik: næste bekræftede møde, kommende relevante møder, seneste aktivitet, dokumentantal, senest opdateret. Dokumenter: kompakt tabel, nyeste aktivitet først, en række pr. grunddokument, udfoldelige versioner og sproglinks, kilder og relationer. Møder: kronologisk liste med kommende først og tidligere møder, udfoldelige dokumenter, tydelig sektion/filter for dokumenter uden mødetilknytning. Indstillinger: sagsord, mail, overvågning, manuel opdatering. Vis tomme, delvise, fejl- og indlæsningstilstande; skeln klart mellem dem. Undgå dekorative grafer, store kort og overfyldt navigation.

## Datakilder og rækkefølge
Kilderne er identificeret i den tidligere research. Tilgængelighed, dækning, vilkår og faktisk respons skal testes; udokumenterede endpoints er ikke officielle kontrakter.

| Prioritet | Kilde | Funktion / status |
|---|---|---|
| 1 | https://www.consilium.europa.eu/en/documents/public-register/public-register-search/ | Primær dokumentmetadata, versioner, adgang; direkte nummeropslag tidligere fundet, automatisk sags- og titelsøgning ikke endeligt valideret |
| 1 | https://www.consilium.europa.eu/en/register/rss/LD.xml | RSS om nye offentlige/ikke-offentlige poster; officielt annonceret, feedets felter og vindue skal testes |
| 1 | https://www.consilium.europa.eu/en/documents/public-register/latest/ | Seneste registerposter; begrænset vindue, ikke fuldt historisk register |
| 1 | https://law-tracker.europa.eu/homepage?lang=en | Sagsstatus, begivenheder og mulige møde-/dokumentrelationer; uofficiel API beskrevet af tredjepart, ikke live-valideret |
| 1 | https://www.consilium.europa.eu/en/meetings/calendar/ | Mødekalender, mødesider og dokumenthenvisninger |
| 1 | https://www.consilium.europa.eu/about-site/rss/ | Officiel liste over feeds, bl.a. Coreper og arbejdsgrupper |
| 1 | https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=coreper | Coreper-feed; live-test nødvendig |
| 1 | https://www.consilium.europa.eu/en/rss/meetings.ashx?cat=wp-compet | Konkurrenceevnearbejdsgrupper; live-test nødvendig |
| 1 | https://www.consilium.europa.eu/en/council-eu/search-the-list-of-council-preparatory-bodies/ | Katalog over forberedende organer |
| 1 | https://eur-lex.europa.eu/ og https://publications.europa.eu/webapi/rdf/sparql | Officiel sagsidentitet og CELLAR-relationer; dækning af ST/WK/CM skal måles |
| 1 | https://www.consilium.europa.eu/en/rss/pressreleases.ashx | Supplerende formelle milepæle; efter kerneindsamling |
| 2 | https://oda.ft.dk/api/ | Valgfri senere berigelse, danske grundnotater og samlenotater; særskilt fra Rådets dokumenter |
| 2 | https://data.europarl.europa.eu/en/developer-corner/opendata-api og https://oeil.europarl.europa.eu/oeil/en/ | Formelle milepæle og eksterne dokumenter; begrænset import, Rådet først |
| 2 | https://data.europa.eu/data/datasets/eurovoc | Flersprogede emneord |
| 2 | https://video.consilium.europa.eu/ | Links til offentlige mødeoptagelser, ingen videoopbevaring |
| 2 | https://github.com/swp-berlin/ceu_votes | Offentlige afstemningsresultater som senere supplement |
| 2 | https://www.parlament.gv.at/eu-internationales/eu-datenbank | Fase 6D: Rådets metadata via det østrigske parlament (Delegates Portal), inkl. LIMITE og WK. Supplerende kilde, deaktiveret som standard, kun metadata, privat ikke-kommerciel brug efter parlamentets brugsvilkår. Se docs/phase-6d-report.md |

Teknisk inspiration: https://github.com/aborruso/opencli (Law Tracker, verificér aktuel sti/API), https://github.com/michalovadek/eurlex (CELLAR), https://github.com/parltrack/parltrack (ændringsregistrering). Tredjepartsklient https://github.com/Beresol-BV/brubru-EU-scraper-library kan afhænge af betalt API; ingen nødvendig kommerciel dataleverandør. Kontrollér licenser inden genbrug. Rådets tidligere SPARQL/ZIP-datasæt er ikke en forudsætning; tidligere undersøgelser pegede på nedlæggelse. data.europa.eu er primært katalog, ikke dokumentindeks.

## Arkitektur
- Privat GitHub-repo `eu-legislative-monitor`; GitHub Actions til Python-baserede kildeadapters, periodisk dataindsamling, normalisering, tekstudtræk og events/mail. Separate adapters med ens output, timeouts, begrænset antal forespørgsler, retries/backoff, tests og logning. Undgå at omgå adgangskontrol og respekter vilkår.
- Vercel til Next.js-frontend/serverendpoints; ikke langtidskørende PDF-job. Supabase PostgreSQL/Auth med migrations, row-level security og server-side privilegier. Resend til mail, nøgler via secret store, verificeret afsender før drift. Ingen betalte ressourcer før godkendelse; verificér abonnementernes aktuelle kvoter og vilkår.
- PDF hentes kun midlertidigt fra officiel, verificeret offentlig URL (DA/EN); validér format, begræns filstørrelse og tidsforbrug, udtræk pr. side og kassér PDF. Ingen PDF i Git, Actions-artifacts eller database. Gem tekst, sidetal, checksum, metadata og kildelink. Indeksér kun nye/ændrede versioner; detekter manglende tekst og markér OCR-behov, ingen OCR i første test. Respektér ændringer i offentlig adgang, herunder at tidligere indekseret tekst ikke vises, hvis den ikke længere må tilgås.
- PostgreSQL fuldtekstsøgning med dansk/engelsk konfiguration, passende GIN-indeks og særskilt eksakt frasematch efter behov. Mål faktisk pladsforbrug; ingen garanti om gratis drift. Ingen vektorindeks eller AI-API i MVP.

### Foreslået datamodel
`legislative_files`, `documents`, `document_versions`, `document_languages`, `document_pages`, `legislative_file_documents`, `council_bodies`, `meetings`, `meeting_agenda_items`, `legislative_file_meetings`, `meeting_documents`, `source_observations`, `subscriptions`, `document_events`/`change_events`, `notifications`, `sync_runs`. Unikke nøgler for dokumentidentitet, version, sprog og relation. Mange-til-mange relationer, møderelation valgfri. Bevar kilde-URL, kilde-id, tidspunkt, relationens grundlag, sikkerhedsgrad og oprindelig kildestatus. Prioritér Rådets register for dokumentadgang og version; officiel mødeside for dagsorden/dato; EUR-Lex/Law Tracker for sagsidentitet og proces. Konflikter registreres, ikke overskrives blindt. Indsamling skal være idempotent og fejltolerant; manglende poster i begrænset feed er ikke sletninger. Ved ændret offentlighed genkontrollér registeret; brug historisk sagsbaseret afstemning og overlap til at undgå huller mellem RSS-kørsler.

## Ikke i MVP
Aktindsigtsanmodninger, manuel upload, permanent PDF-arkiv, betalt AI, AI-chat, semantisk søgning, automatiseret sammenligning af kompromistekster, masseimport af alle EU-dokumenter. Dansk national behandling og øvrige sekundære kilder er valgfri senere berigelse, ikke krav før kerneflow virker.

## Udviklingsfaser og accept
1. Fase 1 (nu): live-validering af register, RSS, Law Tracker, mødekalender, CELLAR; normaliseret lokal testimport og dokumenteret dækning for testsag. Ingen cloudressourcer.
2. Fase 2: Next.js + shadcn/ui, Supabase-migrationer og autentifikation, udviklingsdata tydeligt mærket som fixtures, først derefter verificerede data.
3. Fase 3: daglig synkronisering, robuste ændringshændelser og Resend (test/dry-run først), dansk/engelsk søgning, UI med møder og versioner.
4. Fase 4: brugeraccept, sikkerhed, omkostningsmåling, deploy via Vercel. Tests for dubletter, ikke-offentlige dokumenter, tidligere revisioner, sprog, dokument uden møde, flere møder, aflyste møder, fejl og mail-idempotens.

Fase 1 er ikke bestået før faktiske kilder er afprøvet og resultater sammenholdt med manuelle opslag (inkl. alle resultatsider og kendte ikke-offentlige poster). Hvis en kilde ikke kan nås, beskriv præcist blocker og eventuel lovlig alternativ metode; antag aldrig fuldstændighed. Ændringer til scope dokumenteres i denne fil.
