# Fase 3 – webapplikationen

Webapplikationen er et privat, dansksproget arbejdsrum til overvågning af Rådets lovgivningsarbejde. Overblikket følger brugerens egne sager. Søgning og den fælles mødeoversigt kan også bruges på tværs af korpusset. [Opsætning](web-setup.md)

## Arkitektur

Next.js App Router læser PostgREST-views og søge-RPC’en med Supabase-sessionen. Serveren validerer brugeren før dataopslag og mutationer. Proxyen opdaterer sessionscookies. TypeScript-typer er genereret fra den migrerede database. Public signup er slået fra i den lokale Auth-konfiguration. Indsamling og PDF-behandling foregår fortsat i Python.

Dokumenttabellen bruger TanStack Table med shadcn/ui, én grundrække og udfoldelige versioner. Detaljer og kildebelæg hentes ved åbning af panelet. Filkomponenter med hvert sit fysiske sidetal bevares. Søgeuddrag renderes som tekstnoder. En tom mødeliste betyder, at kilderne ikke har dokumenteret en relation i det valgte udsnit. Kommende, afholdte og aflyste møder kan filtreres efter sikkerhed.

Sagsanmodninger er personlige og normaliseres i en afgrænset databasefunktion. En ny identifikator forbliver afventende, indtil der er importeret en sag med matchende belæg. Manuelle relationsvurderinger kræver en bruger på databaseadministratorens tilladelsesliste. Webserveren anvender en publishable key og brugerens session.

## Kontrolgrundlag og begrænsninger

Den lokale afprøvning bruger en midlertidig Supabase-instans med et faktisk fase 1B-checkpoint med **168 versioner og 5.851 tekstsider**. Typetjek og produktionsbuild er gennemført. PostgreSQL-suiten bestod 14 integrationstests, herunder afvisning af uautoriserede vurderinger, ejerafgrænsning og normalisering af officielle identifikatorer.

Dokumentstatus og det seneste indeksforsøg kan afvige. Historisk dækning begrænses af kildeobservationerne og af, hvilke filer der faktisk kunne hentes. Kortnavnene på de tre primære testsager bruges til navigation, mens den fulde officielle titel bevares på sagssiden. Automatisk behandling af nye indsamlingsanmodninger kræver fremtidig driftsopsætning. [Datakilder](data-sources.md) · [PostgreSQL og søgegrundlag](phase-2-report.md)
