# Rådets dokumentregister som primær kilde

Rådets offentlige dokumentregister er den primære kilde til Rådets dokumenter, versioner og offentlighedsstatus. EU Law Tracker, CELLAR, EUR-Lex og Rådets RSS-feeds er supplerende kilder og bruges til kvalitetssikring. Denne side beskriver kildeundersøgelsen fra 1. december 2026, registeradapteren og vejen til en forsvarlig aktivering. Den målte datakvalitet står i [fase 6B-rapporten](phase-6b-report.md).

**Status:** Registeradapteren er implementeret og testet med syntetiske sider. I produktion er den **deaktiveret**. Den kan kun aktiveres, når adgangsvilkårene er afklaret, og ejeren eksplicit har godkendt aktiveringen.

## 1. Kildeundersøgelse

### Officielle API'er og maskinlæsbare udtræk

| Kanal | Observation 1. december 2026 (UTC) | Vurdering |
|---|---|---|
| [Datasættet »Metadata of the Council's public register«](https://data.europa.eu/data/datasets/metadata-council-public-register) i EU's dataportal | Dataportalens søge-API gav HTTP 200. Titlen er »[DISCONTINUED] Metadata of the Council's public register«. Udgivet 25. april 2016, sidst ændret 10. marts 2025. Distributioner: SPARQL-endpoint, fuldt ZIP-udtræk og ontologi. Licens: Kommissionens genbrugsbeslutning 2011/833/EU. | Officielt nedlagt. |
| `https://data.consilium.europa.eu/sparql`, `/dump/PublicRegister.zip`, `/dump/codi.ttl`, `/def/codi` | HTTP 404 kl. 14.00.36 (HEAD-forespørgsler). | Endpoints og udtræk findes ikke længere. |
| [»[DISCONTINUED] Metadata of the database on requests for public access to Council documents«](https://data.europa.eu/data/datasets/public-access-requests) | Samme status og ændringsdato. Udtrækket `DocumentRequests.zip` lå på samme server. | Ikke relevant for dokumentdækning. |
| Efterfølger til det åbne datasæt | Hverken dataportalen, CELLAR eller søgninger på Rådets sider viste et nyt API eller udtræk for registeret. | Ingen dokumenteret efterfølger. |
| [Dokument-RSS LD](https://www.consilium.europa.eu/en/register/rss/LD.xml) og [LPD](https://www.consilium.europa.eu/en/register/rss/LPD.xml) | HTTP 200, `text/xml`, 500 poster hver (LD 322.876 byte kl. 14.01.00, LPD 220.511 byte kl. 14.01.03). | Den eneste maskinlæsbare registerkanal, som Rådet udbyder og beskriver til automatisk læsning. Indeholder kun de seneste poster. |
| Rådets dokumentserver `data.consilium.europa.eu/doc/document/…/pdf` | HTTP 200, `application/pdf` for en offentlig fil, der allerede var belagt i fase 1B. `robots.txt` på denne vært gav HTTP 404. | Filer hentes kun ud fra et kildebelagt link. Filen blev behandlet i hukommelsen og slettet. |
| CELLAR SPARQL | I daglig brug, HTTP 200 (fase 1–5). | Rådsdokumenter med versioner og sprog, men ikke registerets adgangsmeddelelser eller WK-dækning. |

### Søgeformular, parametre, pagination og metadataformat

Gennemgangen bygger på de daterede opslag fra 29. november 2026 i [opslagsmanifestet](../examples/council-lookups.json), på parseren og på testmaterialet. Der er ikke foretaget nye opslag i registerets HTML.

| Element | Observeret form |
|---|---|
| Søgeside | `GET https://www.consilium.europa.eu/en/documents/public-register/public-register-search/`, servergenereret HTML uden behov for JavaScript |
| Parametre | `InterinstitutionalFiles` (fx `2026/0265(COD)`), `WordsInSubject` (titelord og COM-henvisning som `COM(2023) 258`), `DocumentNumber` (fx `12969/26`), `DocumentLanguage=EN`, `OnlyPublicDocuments=false`, `page=2` … |
| Ikke verificeret | Et formularfelt til emnekoder, dokumentserie og datointerval. Emnekoder læses derfor kun af resultatrækkerne. |
| Pagination | 20 poster pr. side. Antal træffere står i `span.results`. Næste side er et link i `nav[aria-label="Select a page"]` med teksten »Go to the next page«. |
| Resultatrække | `li.gsc-public-register__result-item`. Overskriften `ST 78 2026 REV 1 - NOTE` giver serie, nummer, år, versionskode og kategori. Datoen står som `dd/mm/yyyy`. |
| Felter | Tabelrækker med etiket og værdi. »Interinstitutional file« og »Date of meeting« er observeret. Emnekoder, afsender og modtager står i fase 1-beskrivelsen. De præcise etiketter for disse tre er ikke verificeret, så parseren accepterer flere stavemåder og gemmer altid de rå felter. |
| Adgang | Direkte PDF-links pr. sprog til `data.consilium.europa.eu`. »The content of this document is not accessible« for lukkede dokumenter. Delvis adgang angives via en EXT-udgave eller teksten »partially accessible«. Mærkningen LIMITE vises særskilt. |
| Fundet i fase 1 | Sagsnummersøgningen for udbudsforordningen gav 28 versioner på 2 sider. Titelsøgningen gav 43. AI-forordningen gav 70 træffere på sagsnummeret, hvoraf kun første side blev læst. |

### Vilkår, robots.txt og ophavsret

- **robots.txt på www.consilium.europa.eu.** Den 29. november angav filen `User-agent: *` og `Disallow: /`. Den 1. december kl. 13.59.20 UTC svarede samme adresse **HTTP 403** med `cf-mitigated: challenge` og en side med titlen »Browser check – Consilium«. Det gjaldt projektets transparente User-Agent. Reglerne kunne altså ikke engang læses automatisk. Begge dele er en klar teknisk og politisk grænse. Projektet omgår ikke browserkontrollen og læser ikke registerets HTML automatisk.
- **RSS.** De to dokumentfeeds svarede HTTP 200 samme eftermiddag. Feedkataloget beskriver automatisk indlæsning. Feeds forbliver den automatiske kanal.
- **Genbrug.** Rådet tillader gengivelse med kildeangivelse, bevaret mening og tydelig markering af ændringer. Tredjepartsmateriale kan have særlige vilkår. Det nedlagte datasæt var udgivet under Kommissionens genbrugsbeslutning 2011/833/EU. [Ophavsret](https://www.consilium.europa.eu/en/about-site/copyright/)
- **Metadata og indhold.** Forordning (EF) nr. 1049/2001, artikel 11, pålægger Rådet at føre et elektronisk register med henvisninger til dokumenterne. Registerets metadata er derfor offentlige, også når selve dokumentet ikke er det. Adgang til indholdet følger undtagelserne i artikel 4. Systemet gemmer metadata for ikke-offentlige dokumenter, men forsøger aldrig at hente lukket indhold. Kun offentligt linkede DA/EN-filer behandles midlertidigt.

### Behov for tilladelse

Med den nuværende robots.txt og browserkontrollen kræver automatiseret registerlæsning, at Rådets generalsekretariat giver tilladelse. Det kan ske på en af tre måder:

1. Rådet udbyder et maskinlæsbart register-API eller et udtræk igen.
2. robots.txt tillader udtrykkeligt brugeragenten `EU-Legislative-Monitor` for søgestien, og browserkontrollen undtager den.
3. Rådet giver skriftlig tilladelse til en bestemt, begrænset forespørgselsmængde, og den tekniske adgang åbnes for den.

Indtil da kan registeret kun bruges via **daterede, manuelle opslag**, som ejeren selv foretager og gemmer i en browser. Det er samme metode som i fase 1.

## 2. Registeradapteren

[Adapter](../scripts/monitor/sources/council_register.py) · [Parser og normalisering](../scripts/monitor/sources/register.py) · [Tests](../tests/test_register.py)

Adapteren er adskilt fra normalisering, lagring og præsentation. Den skriver de samme fakta som de øvrige kilder: version, sprog, relation og adgangspåstand med kildebelæg. Derfor gælder den eksisterende dokumentidentitet, versionsgruppering og proveniens uændret.

| Krav | Løsning |
|---|---|
| Sagsnummer | `InterinstitutionalFiles` med fuld pagination |
| COM/KOM-henvisning | `WordsInSubject` med `COM(åååå) nnn`. En række uden sagsnummer og med den præcise henvisning i titlen er en *sandsynlig* sagsrelation. En række med et andet sagsnummer udelades. |
| Dokumentnummer | `DocumentNumber` med `nnnnn/åå`. En præcis version, der er kendt fra en anden kilde, er bekræftet. Andre versioner af samme grunddokument er sandsynlige. |
| Titelord og emnekoder | Titelord via `WordsInSubject`. Første sagsterm giver sandsynlig, øvrige mulig relation. Emnekoder gemmes struktureret fra rækkerne. Søgning på emnekode afventer et verificeret formularfelt. |
| Pagination | Alle sider til der ikke er flere. Resultatet er kun komplet, hvis antallet af læste poster svarer til det oplyste antal. Kontrol af cykler og af, at næste side bevarer forespørgslen. Loft over antal sider. |
| Serier og versioner | ST, WK, CM, PE-CONS, SN, PE, DS samt INIT, REV, ADD, COR, EXT, AMD og kombinationer via den fælles identifikatormodel |
| Adgang | Offentlig, delvis, ikke offentlig eller uafklaret pr. version og sprog. LIMITE gemmes som mærkning. Registerets adgangspåstand er stærk og har højeste prioritet. |
| Ændret offentlighed | Adgangshistorikken registrerer `access_changed` og `language_access_changed`. Ændrede titler, datoer, felter og sproglinks noteres i kørselsloggen som `updated_metadata`. |
| Metadata | Dokumentdato, originaltitel, kategori, afsender, modtager, emnekoder, sagsnumre og mødedato gemmes struktureret, og de rå felter bevares |
| Sprog | Kun faktisk viste DA/EN-links giver en sprogudgave med fil |
| Møder | Registerets mødedato er beskrivende metadata. Den opretter aldrig en møderelation. |
| Flere sager | Hver sag i rækkens sagsfelt får en bekræftet relation |

### Historisk og løbende indsamling

- **Historisk.** Når en sag tilføjes, kører adapteren en komplet sagsnummersøgning, COM-søgning og titelsøgning og slår rådsdokumenter op, som kendes fra andre kilder, men mangler i registeret. Sagsnummersøgningen giver hele sagens forløb fra Kommissionens forslag uafhængigt af Law Tracker og CELLAR.
- **Løbende.** Hver kørsel læser første side af sagsnummersøgningen. Er antallet og første side uændret siden sidste komplette gennemløb, stopper søgningen der. Ellers pagineres hele resultatet. En fuld genopfriskning sker efter et konfigurerbart antal dage (standard 7) og fanger ændringer på ældre sider, fx ændret offentlighed. Dokumenter fra sagen, der dukker op i de aktuelle RSS-vinduer, udløser et målrettet nummeropslag. Tilstanden ligger i indsamlerens checkpoint i tabellen `register_queries`.
- **Budget.** Alle sager deler ét budget pr. kørsel (standard 40 forespørgsler). Sagerne behandles på skift, så hver sag får sin første side før dybere pagination. En ufærdig søgning genoptages ved næste kørsel.

### Ansvarlig adgang

| Regel | Implementering |
|---|---|
| Standard | `MONITOR_REGISTER_MODE=off`. Hver kørsel registrerer status »deaktiveret« uden at kontakte registeret. |
| Kun offentlige oplysninger | Registerets offentlige metadata og offentligt linkede filer. Ingen login, cookies eller lukkede filer. |
| Transparent User-Agent | `EU-Legislative-Monitor/0.1 (+https://github.com/tborupc-netizen/EU-Legislative-Monitor)` |
| Frekvens | Højst én forespørgsel ad gangen og mindst 5 sekunder imellem (standard 6) |
| robots.txt | Læses før første registeropslag i live-tilstand. Kan filen ikke læses, kræver den en browserkontrol eller forbyder den stien, sendes ingen søgning. |
| Stop | HTTP 401, 403, 407 eller 429, `Retry-After` eller en browser- eller CAPTCHA-side stopper registeret for resten af kørslen |
| Backoff | Den fælles klient forsøger én gang igen ved 502, 503 og 504 uden `Retry-After`. En ufærdig søgning genoptages næste dag. |
| Caching | Samme URL hentes én gang pr. kørsel. Antal og første side gemmes, så historiske sider ikke hentes dagligt. |
| Godkendelse | `live` kræver `MONITOR_REGISTER_APPROVAL` med en henvisning til ejerens godkendelse. Uden den sendes intet. |

### Konfiguration

| Variabel | Standard | Betydning |
|---|---|---|
| `MONITOR_REGISTER_MODE` | `off` | `off`, `captures` eller `live` |
| `MONITOR_REGISTER_CAPTURES` | – | Manifest over daterede, gemte opslag i samme format som [opslagsmanifestet](../examples/council-lookups.json) |
| `MONITOR_REGISTER_APPROVAL` | – | Kort henvisning til ejerens godkendelse. Kræves for `live`. |
| `MONITOR_REGISTER_INTERVAL` | 6 | Sekunder mellem forespørgsler, mindst 5 |
| `MONITOR_REGISTER_MAX_REQUESTS` | 40 | Forespørgsler pr. kørsel, højst 200 |
| `MONITOR_REGISTER_MAX_PAGES` | 25 | Sider pr. søgning, højst 50 |
| `MONITOR_REGISTER_REFRESH_DAYS` | 7 | Dage mellem fulde genopfriskninger |
| `MONITOR_REGISTER_NUMBER_LOOKUPS` | 10 | Nummeropslag pr. sag og kørsel for dokumenter, der mangler i registeret |

Fase 1B-målingen sender ingen registerindstillinger og er uændret. Produktionsforløbet læser indstillingerne fra miljøet. Uden variabler er registeret slået fra.

## 3. RSS hyppigere end dagligt

Indsamlerens checkpoint har fire aflæsninger af de to dokumentfeeds. De tre første kom fra den automatiske indsamling. Den sidste blev foretaget den 1. december kl. 14.01 UTC til denne undersøgelse.

| Interval | LD overlap / nye | LPD overlap / nye |
|---|---:|---:|
| 29.11. 22.43 → 30.11. 19.07 (20,4 t, søndag-mandag) | 484 / 16 | 489 / 11 |
| 30.11. 19.07 → 1.12. 11.29 (16,4 t) | 294 / 206 | 450 / 50 |
| 1.12. 11.29 → 1.12. 14.01 (2,5 t) | 497 / 3 | 497 / 3 |

LD havde i alle vinduer omkring 250 poster pr. arbejdsdag efter kildens dato: 26. november 244, 27. november 250–262 og 30. november 204. Vinduet på 500 poster rækker altså cirka to arbejdsdage. En daglig kørsel har normalt en margin på omkring en faktor to. Den forsvinder, hvis en kørsel fejler, GitHub Actions forsinker den betydeligt, eller Rådet udgiver mere end 500 poster mellem to kørsler, fx i ugerne før et rådsmøde. LPD (kun offentlige) udskiftes langsommere, med omkring 50–100 poster pr. arbejdsdag.

**Anbefaling.** En let feedkørsel hver 4. time på hverdage mellem kl. 07 og 21 dansk tid (fire ekstra kørsler) vil gøre et tab af LD-poster usandsynligt. Den behøver kun to GET-kald og omkring 0,5 MB pr. gang. Den bør kun gemme GUID-vinduet og sagsrelevante poster og ikke køre den fulde indsamling. Det kræver en særskilt workflow med egen lås og en lille tabel til feedvinduer i PostgreSQL. Det er ikke implementeret i denne fase, fordi produktionsworkflowen og databasen ikke skulle ændres. Datagrundlaget er to arbejdsdage, så forslaget bør efterprøves med flere ugers vinduer.

## 4. Aktivering trin for trin

1. **Afklar vilkårene.** Kontakt Rådets generalsekretariat (åbenhed og aktindsigt). Spørg, om der findes eller planlægges et maskinlæsbart registeradgangspunkt. Ellers spørg om tilladelse til højst 40 serielle forespørgsler pr. dag med den transparente User-Agent. Gem svaret.
2. **Indtil svaret foreligger: daterede kontrolopslag.** Ejeren kan søge på sagsnummeret i en almindelig browser, gemme resultatsiderne som HTML og angive URL og tidspunkt i et manifest. `python -m scripts.monitor --db kopi.sqlite register --captures manifest.json --historical` indlæser dem i en kopi af et checkpoint uden netværk, og `register-quality` sammenligner bagefter. Det giver det verificerede sammenligningsgrundlag, som datakvalitetsrapporten mangler.
3. **Teknisk kontrol.** Kontroller, at robots.txt kan læses uden browserkontrol og tillader `EU-Legislative-Monitor` på søgestien.
4. **Aktivering.** Først efter skriftlig godkendelse fra ejeren: Sæt `MONITOR_REGISTER_MODE=live` og `MONITOR_REGISTER_APPROVAL=<henvisning>` som variabler i produktionsmiljøet. Start med `MONITOR_REGISTER_MAX_REQUESTS=10` i en uge. Følg kildestatus på datakildesiden og kørselsloggen.
5. **Udvidelse.** Hæv budgettet, når de første kørsler er stabile. Ved blokering stopper adapteren selv, og en driftsadvarsel oprettes.
