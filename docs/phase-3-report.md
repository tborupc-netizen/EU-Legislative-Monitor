# Fase 3 – webapplikationen

Webapplikationen er et privat, dansksproget arbejdsrum til overvågning af Rådets lovgivningsarbejde. Overblikket følger brugerens egne sager. Søgning og den fælles mødeoversigt kan også bruges på tværs af korpusset. [Opsætning](web-setup.md)

## Arkitektur

Next.js App Router læser PostgREST-views og søge-RPC’en med Supabase-sessionen. Serveren validerer brugeren før dataopslag og mutationer. Proxyen opdaterer sessionscookies. TypeScript-typer er genereret fra den migrerede database. Public signup er slået fra i den lokale Auth-konfiguration. Indsamling og PDF-behandling foregår fortsat i Python.

Dokumenttabellen bruger TanStack Table med shadcn/ui, én grundrække og udfoldelige versioner. Detaljer og kildebelæg hentes ved åbning af panelet. Filkomponenter med hvert sit fysiske sidetal bevares. Søgeuddrag renderes som tekstnoder. En tom mødeliste betyder, at kilderne ikke har dokumenteret en relation i det valgte udsnit. Kommende, afholdte og aflyste møder kan filtreres efter sikkerhed.

Sagsanmodninger er personlige og normaliseres i en afgrænset databasefunktion. En ny identifikator forbliver afventende, indtil der er importeret en sag med matchende belæg. Manuelle relationsvurderinger kræver en bruger på databaseadministratorens tilladelsesliste. Webserveren anvender en publishable key og brugerens session.

## Kontrolgrundlag og begrænsninger

Den lokale afprøvning bruger en midlertidig Supabase-instans med et faktisk fase 1B-checkpoint med **168 versioner og 5.851 tekstsider**. Typetjek og produktionsbuild er gennemført. PostgreSQL-suiten bestod 14 integrationstests, herunder afvisning af uautoriserede vurderinger, ejerafgrænsning og normalisering af officielle identifikatorer.

Dokumentstatus og det seneste indeksforsøg kan afvige. Historisk dækning begrænses af kildeobservationerne og af, hvilke filer der faktisk kunne hentes. Kortnavnene på de tre primære testsager bruges til navigation, mens den fulde officielle titel bevares på sagssiden. Automatisk behandling af nye indsamlingsanmodninger kræver fremtidig driftsopsætning. [Datakilder](data-sources.md) · [PostgreSQL og søgegrundlag](phase-2-report.md)

## Browserprøve med faktiske data

Chromium gennemførte det samlede Playwright-forløb mod Next.js-produktionsserveren og lokal Supabase Auth. Testen loggede ind med to midlertidige konti, fulgte alle tre primære sager med den første og kontrollerede, at den andens sagsliste begyndte tom. Den fulgte derefter en eksisterende sag via CELEX, anmodede om et konstrueret ukendt sagsnummer og kontrollerede de to brugeres sprogindstillinger direkte i PostgreSQL. Det konstruerede nummer tjente kun som prøve på køen.

Testen åbnede sagsfaner, en versionsgruppe, et fuldt indlæst dokumentpanel og et møde med tilknyttede versioner. Den fandt dokumenter uden mødetilknytning, sidetræf på dansk og engelsk og metadata for en historisk revision. Den bladrede mellem både dokumentgrupper og træf og afprøvede en ugyldig søgefrase. Direkte adgang til beskyttede sider efter logout førte til login. Anonyme RPC-kald blev afvist.

Skærmbillederne blev gennemgået visuelt. Mobilprøven ved 390 × 844 kontrollerede også, at overblikket passede til viewportens bredde. Desktopprøven brugte 1440 × 1000. Den første gennemgang fandt en fejl i afkodning af sagsnumre med skråstreg. Den blev rettet og efterprøvet for alle tre sager. TypeScript, ESLint og produktionsbygget gennemførte lokalt.

| Visning | Dokumentation |
|---|---|
| Dashboard | [Overblik](screenshots/phase-3/overblik.png) |
| Dokumenter | [Grupperet tabel](screenshots/phase-3/dokumentoversigt.png) · [Udfoldede revisioner](screenshots/phase-3/revisioner.png) · [Detaljepanel](screenshots/phase-3/dokumentdetaljer.png) |
| Møder og søgning | [Møde med dokumenter](screenshots/phase-3/moedeoversigt.png) · [Søgeresultater](screenshots/phase-3/soegeresultater.png) |
| Mobil | [Dashboard på mobil](screenshots/phase-3/mobil.png) |
