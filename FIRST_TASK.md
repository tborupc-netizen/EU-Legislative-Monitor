# Første Codex-opgave: valider datakilder (fase 1)

Læs SPECIFICATION.md og AGENTS.md. Undersøg også den eksisterende offline-prototype i poc/. Implementér en lille, reproducerbar Python proof of concept – ikke den færdige webapp. Brug udbudsforordningen som testsag, efter at identifikatorerne i kravspecifikationen er bekræftet mod EUR-Lex eller anden officiel kilde. Hvis den konkrete sag ikke findes eller data afviger, rapportér det og brug en dokumenteret testcase uden at skjule forskellen.

1. Afprøv Rådets dokumentregister, herunder URL-baseret nummeropslag samt faktisk sagsnummer- og titelsøgning med ikke-offentlige poster. Undersøg pagination, filtrering, adgangsstatus og versioner. Brug HTML/HTTP før Playwright, når muligt. Tidligere fundet eksempel: https://www.consilium.europa.eu/en/documents/public-register/public-register-search/?AllLanguagesSearch=false&DocumentLanguage=EN&DocumentNumber=12969%2F26&OnlyPublicDocuments=false . Parametre ud over det kendte eksempel skal verificeres.
2. Afprøv dokument-RSS og møde-RSS fra kravspecifikationen: XML-format, felter, antal poster, tidsvindue og om daglig kørsel er nok. Sammenhold med registeret; foreslå overlap/backfill ved huller. RSS alene kan ikke bevise fuld dækning.
3. Undersøg EU Law Trackers faktiske netværkskald og integrationen i aborruso/opencli; prøv live-opslag på sagen. Dokumentér, hvilke konkrete møde-, dokument- og begivenhedsrelationer der faktisk returneres. Afprøv CELLAR som supplerende kilde med begrænset antal forespørgsler.
4. Afprøv Rådets mødekalender og mødesider; udtræk møde-id, organ, dato, dagsorden, sags-/dokumentreferencer. Skeln bekræftet behandling fra muligt relevant møde. Bevar dokumenter uden møde.
5. Implementér en lokal CLI og separate adapters for de kilder, der faktisk virker. Normalisér dokumentidentitet, revision/tillæg/rettelse, sprog og adgang. Eksportér et lille JSON-udvalg med kilder og møderelationer; skriv ikke hele dokumentarkivet til Git. Test midlertidigt tekstudtræk af mindst én faktisk offentlig DA- og EN-PDF, hvis begge findes; gem kun tekstuddrag/sidetal til testen. Rapportér faktisk lagerestimat. Adskil manglende sprog, ikke-offentlighed, fetchfejl og manglende tekst.
6. Test gentagen import, ændringshændelser, forskellige sprog af samme version, ny revision, flere møder, dokument uden møde, delvist offentlig/ikke-offentlig og kildefejl. Sammenhold automatisk import med manuelle opslag fra registeret (antal, manglende poster, falske matches, versioner). Markér eventuelt ufuldstændige tests som blokerede, ikke beståede.

Leverancer i en reviewbar branch/PR:
- `docs/data-sources.md` med kilde-matrix (endpoint, metode, felter, status, vilkår, begrænsninger, fallback), konkrete testresultater, evidens og dækningsanalyse.
- Reproducerbar CLI i `scripts/` med afhængigheder, lille normaliseret prøveeksport, tests i `tests/` samt præcis kørselsvejledning.
- `docs/phase-1-report.md` med beslutning pr. kilde (go/conditional/no-go), mangler, anbefalet daglig synkroniseringsstrategi og næste udviklingsskridt.
- PR-beskrivelse med faktisk kørte kommandoer/testresultater og åbne blockers. Ingen fuld webapp, deployment, nye cloudkonti eller mailudsendelse.

Hvis netværksadgangen i Codex-miljøet er begrænset, bed om adgang til de nødvendige officielle domæner eller beskriv en lokal reproducerbar test. Omgå ikke adgangsbegrænsninger. Stop ved afgrænset fase 1, så resultaterne kan gennemgås før næste fase.
