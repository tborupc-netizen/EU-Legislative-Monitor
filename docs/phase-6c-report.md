# Fase 6C – dokumentdækning fra Rådets RSS-feeds

I målingen 1. december 2026 kl. 15.25 UTC indeholdt Rådets 43 katalogiserede danske og engelske dokumentfeeds 20.639 poster. Sammenlignet med det arkiverede produktionscheckpoint fra kl. 11.28 fandt vi **26 nye versionskandidater** for de tre kontrolsager. Én har sagsnummeret direkte i feedet, 24 har sandsynlig tilknytning og én har mulig tilknytning. Gentagelser på tværs af feeds og sprog tæller én gang pr. version og sag. [Maskinlæsbar måling med kildelinks](data/phase-6c-feed-audit.json) · [Kørsel på isoleret PostgreSQL 16](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46678704138) · [Fase 6B-baseline](phase-6b-report.md)

## Hvad får kontrolsagerne ud af indsamlingen?

| Sag | Grunddokumenter / versioner i 6B | Matchende RSS-versioner | Heraf nye ST / WK / CM | Nye bekræftede / sandsynlige / mulige | Kendte versioner med anden adgangsoplysning |
|---|---:|---:|---:|---:|---:|
| Udbud 2026/0265(COD) | 25 / 32 | 33 | 4 / 5 / 3 | 1 / 10 / 1 | 15 |
| AI 2021/0106(COD) | 21 / 33 | 5 | 2 / 0 / 0 | 0 / 2 / 0 | 3 |
| Told 2023/0156(COD) | 74 / 103 | 47 | 12 / 0 / 0 | 0 / 12 / 0 | 33 |

**Fire af syv tidligere registereksklusive grunddokumenter blev genfundet.** CM 4828/2026 INIT indeholder udbudssagens nummer. ST 15211 og ST 15694 indeholder originaltitlen. WK 16163 matcher titelord. De tre resterende er WK 15018, WK 15445 og WK 18045. For sidstnævnte savnes også de historisk lukkede INIT og ADD 1. CM 4835/2026 REV 1 blev genfundet, mens WK 16561/2026 REV 1 stadig savnes. Dagsordenen CM 4853/2026 forekom i INIT og REV 1. Begge kan bevares til senere sagsafstemning, selv om matcheren savnede belæg for at tilknytte dem.

**Adgang.** 6B havde ingen eksplicit ikke-offentlige versioner i de tre sager. Feedet gav en sådan oplysning for den allerede kendte ST 15648/2026 REV 1 i udbudssagen. De øvrige afvigelser var offentlige links på 14 kendte udbudsversioner, 3 AI-versioner og 33 toldversioner. Dette måler forbedret viden om adgang. Vi har ingen verificeret dato for, at Rådet har åbnet eller trukket netop disse filer tilbage. Faktiske skift på en GUID registreres fremover ved ændring af dens metadata.

**Hvorfor nul relevante RSS-versioner i 6B?** De tre automatiske observationer brugte to korte engelske vinduer. Den tidligere matcher krævede nøjagtig kendt version, et sagsnummer i beskrivelsen eller konfigurerede ord. En ny revision af et kendt grunddokument kunne dermed falde udenfor. Ikke-tilknyttede poster blev kun gemt som kompakte vinduesmedlemmer. I den nye måling havde eksempelvis kun 37 af THMCOMs 500 engelske versioner overlap med engelsk LD. På tværs af dansk og engelsk LD var der nul fælles GUID'er, men 44 fælles versioner. De to sprog bidrager hver med selvstændige observationer.

## Katalog og historisk rækkevidde

Alle 43 eksplicit katalogiserede XML-adresser svarede HTTP 200. Kataloget har 22 engelske og 21 danske dokumentlinks. Dansk har LD på listen og intet særskilt LPD-link. Målingen omfattede hele dokumentdelen, herunder den ældre artikel 36-komité og oversigten over retsakter. Det daglige forløb læser også sine eksisterende møde- og pressefeeds. [Engelsk katalog](https://www.consilium.europa.eu/en/about-site/rss/) · [Dansk katalog](https://www.consilium.europa.eu/da/about-site/rss/)

| Feedkode | Poster EN / DA | Tidligste kildedato EN / DA | Fælles versioner med EN LD, EN / DA |
|---|---:|---|---:|
| LD | 500 / 500 | 2026-11-26 / 2026-11-10 | 500 / 44 |
| LPD | 500 / – | 2026-11-19 / – | 172 / – |
| AGNDCONS | 500 / 500 | 2024-03-11 / 2023-12-10 | 8 / 7 |
| AGNDCRP1 | 500 / 500 | 2023-03-31 / 2022-12-02 | 2 / 2 |
| AGNDCRP2 | 500 / 500 | 2024-04-12 / 2023-07-24 | 3 / 2 |
| AGNDCSA | 500 / 500 | 2015-06-24 / 2015-03-24 | 1 / 1 |
| AGNDCATS | 179 / 155 | 1999-05-12 / 1999-05-12 | 0 / 0 |
| AGNDTXCM | 500 / 500 | 2026-11-03 / 2025-09-10 | 63 / 13 |
| ACT | 416 / 389 | 1996-03-13 / 1996-03-13 | 0 / 0 |
| MINLA | 500 / 500 | 2015-07-06 / 2015-04-14 | 0 / 0 |
| MING | 500 / 500 | 2001-10-17 / 1998-12-01 | 2 / 0 |
| THMGA | 500 / 500 | 2004-03-22 / 2000-01-31 | 12 / 1 |
| THMER | 500 / 500 | 2001-11-05 / 1999-09-17 | 23 / 3 |
| THMEFA | 500 / 500 | 2009-07-01 / 2002-04-29 | 47 / 1 |
| THMJHA | 500 / 500 | 2004-03-22 / 2001-06-05 | 16 / 1 |
| THMESPHCA | 500 / 500 | 2019-07-05 / 2016-06-06 | 33 / 3 |
| THMCOM | 500 / 500 | 2002-06-04 / 2002-06-04 | 37 / 4 |
| THMTTE | 500 / 500 | 2014-06-20 / 2009-07-23 | 43 / 10 |
| THMAF | 500 / 500 | 1999-11-30 / 1999-11-30 | 17 / 3 |
| THMENV | 500 / 500 | 2016-07-15 / 2021-01-13 | 29 / 9 |
| THMEYC | 500 / 500 | 2016-07-15 / 2000-01-31 | 11 / 0 |
| THMENL | 500 / 500 | 2003-04-04 / 2001-06-05 | 4 / 0 |

Alle 11 engelske emnefeeds nåede længere tilbage end både LD (26. november) og LPD (19. november). THMCOM indeholdt eksempelvis en post dateret 4. juni 2002. Hvert emnefeed viste 500 poster. Årstallet på den ældste post fortæller dermed ikke, om mellemliggende år er dækket. AGNDCATS havde seneste kildedato i 2012. LD indeholdt datoer frem til 24. december 2026, efter observationen. Kildedatoen er derfor uegnet som markør for, hvornår systemet først så posten.

Felterne omfattede titel med dokumentidentitet, emnebeskrivelse, GUID, link, Atom-opdateringsdato og i LD også adgangsmeddelelse. EN LD havde 328 eksplicit ikke-offentlige poster, DA LD 200. EN LPD havde 500 offentlige. Feeds med udgaver mærket EXT omfattede delvise udgivelser. Kategorier, emnekoder og organer bruges kun, når kilden faktisk giver belæg. En udgivelse i en råds- eller Coreper-dagsordenskanal opretter ikke i sig selv en møderelation. [Alle kildeintervaller, serier, metadatafelter, adgangstal og GUID-/versionsoverlap pr. endpoint](data/phase-6c-feed-audit.json)

## Andre kilder og historiske referencer

- Europa-Parlamentets årsdata for vedtagne tekster forbinder TA-9-2024-0151 med den særskilte procedure-URI for 2023-0156 og emnekoderne UD og TDC. Det giver historisk identitetsbelæg fra 2024. Samlingen dækker Parlamentets vedtagne tekster. Parlamentets portal beskriver API v2 og RDF-udtræk. Vi kunne verificere datasætrækken, men ikke et læsbart API-svar for hver af de tre procedurer. De mulige API-svar indgår derfor ikke i de målte dokumenttal. [Historisk datasæt](https://data.europarl.europa.eu/en/datasets/texts-adopted-by-the-european-parliament-year2024/0020) · [Udgivelsesnoter for åbne data](https://data.europarl.europa.eu/release-notes)
- Parlamentets Legislative Observatory viser COM(2023)0258 og Rådets position 08190/2/2026 direkte på toldsagen. Observatoriet beskriver daglige opdateringer og RSS. Procedurens offentlige referencer supplerer slutstadierne. De oplyser ikke adgang til alle arbejdsgruppens WK-versioner. [Toldsagens nøglebegivenheder](https://oeil.europarl.europa.eu/oeil/en/procedure-file?reference=2023%2F0156%28COD%29) · [Observatoriets kilder og RSS](https://oeil.europarl.europa.eu/oeil/en/find-out-more)
- EU-dataportalen mærker både registerudtrækket og datasættet med Rådets afstemninger som nedlagt. En afstemning ved vedtagelsen kan underbygge en procedurehændelse, men giver hverken forhandlingshistorik eller en fuldstændig dokumentliste. [Afstemningsdatasættet](https://data.europa.eu/data/datasets/council-votes-on-legislative-acts) · [Kontrol af registerudtrækket](council-register.md)

## Drift, opbevaring og ressourceforbrug

Hver fjerde time henter workflowen højst 43 forskellige XML-adresser serielt med mindst ét sekund mellem kald. Klienten begrænser svartid, størrelse og genforsøg. En adgangsblokering stopper resten af runden. Hver vellykket kanal gemmes atomisk. Manglende overlap, tomt vindue, fejl og mere end otte timer siden sidste brugbare vindue registreres. Et fejlet eller tomt svar kan ikke slette sammenligningsgrundlaget. Feedkørslen læser ingen PDF, registerside, Law Tracker eller CELLAR og har ingen mailtrin.

PostgreSQL bevarer ét aktuelt GUID→indholdshash-vindue pr. kanal. Ens poster deler én metadatarepræsentation. Ind- og udtræden og ændringer får daterede intervaller, også når samme GUID vender tilbage til en tidligere tilstand. Sidste observation af et åbent interval er kanalens seneste brugbare observation. Måleloggen gemmes i 90 dage, lukkede intervaller i 365 dage fra sidste observation, og tilhørende metadata slettes først, når ingen intervalrækker henviser til dem. En stadig synlig post forbliver tilgængelig. Kun den daglige publicering med den eksisterende produktionslås ændrer sagsdata og checkpoint. RSS-skriveren tager sin egen PostgreSQL-lås; den daglige læser bruger et konsistent snapshot af de gemte poster og kan genanvende dem til nye sager. Tilknyttede fakta og kildebelæg følger den eksisterende sags- og checkpointopbevaring.

Første indlæsning overførte **8.631.928 byte** XML og brugte **22.437.888 byte (21,4 MiB)** til de fire tabeller inklusive indekser i en disponibel PostgreSQL 16. Ved seks lige store vinduer om dagen er estimatet 1,55 GB overført pr. 30 dage. Ved 2–3 afregnede runner-minutter pr. kørsel er budgettet 360–540 minutter pr. 30 dage. Begge dele er planlægningstal. En tilvækst på eksempelvis 250–500 *ændrede eller nye kanalposter* pr. dag à 1–2 KiB giver yderligere ca. 89–356 MiB for 365 dage, før plads til tabelvedligehold og backup. Den faktiske vækst afhænger af udskiftning og genbrug mellem kanaler. Databasens størrelse kan følges med følgende læseforespørgsel.

```sql
SELECT relname, pg_size_pretty(pg_total_relation_size(oid))
FROM pg_class WHERE relnamespace = 'monitor'::regnamespace
  AND relkind = 'r' AND relname IN ('rss_window','rss_poll','rss_payload','rss_appearance')
ORDER BY relname;
```

## Idriftsættelse

1. Gennemgå og merge PR'en. Lad repository-variablen `MONITOR_RSS_ENABLED` være tom eller `false`. Registerets valgte tilstand er `off`.
2. Brug den eksisterende **Fase 5A – installér migrationer i hosted Supabase** fra `main`. Kør først dry-run og kontrollér den ventende `20261201000600_document_rss.sql`. Efter ejerens godkendelse køres apply med projektbekræftelse og efterfølgende skemaverifikation. Den eksisterende indsamlerrolle får adgang til de fire private tabeller. Den eksisterende lineage og det seneste checkpoint er udgangspunktet. [Migrationsvejledning](supabase-hosted-install.md)
3. Når ejeren vil starte, sæt `MONITOR_RSS_ENABLED=true` under **Settings → Secrets and variables → Actions → Variables** på repository-niveau. Brug den eksisterende `MONITOR_DATABASE_URL` i miljøet `production`. Kør **Fase 6C – dokumentfeeds hver fjerde time** manuelt fra standardbranchen som første aflæsning. I den første runde er overlap med forrige observation tomt.
4. Se næste runde i Actions og kontrollér antal poster, overlap og eventuelle problemer i `monitor.rss_poll`. GitHubs tidsplan er ikke garanteret; i praksis er firetimersplanen kørt med 8–22 timers mellemrum. Først når der er gået mere end 30 timer siden forrige observation, registreres kørslen som `delayed_poll`, og hovedindsamlingen melder en kanal uden observation i 30 timer som `missing_recent_poll`. En forsinket kørsel vises i hovedindsamlingens rapport, men jobbet får status `delayed` og fejler ikke. Kun egentlige indsamlingsproblemer som `no_overlap`, `empty_window` og kildefejl giver status `partial` og exit code 1. Næste ordinære hovedindsamling bruger arkivet. Dens rapport registrerer `retained_document_history` og eventuelle manglende eller forældede kanaler. Den eksisterende hverdagsmåling har sin egen workflow og sit eget checkpoint.
5. For at standse udvidelsen sæt repository-variablen til `false`. Den daglige hovedindsamling fortsætter på sit hidtidige grundlag. Arkivet bevares, og næste aktiverede RSS-kørsel måler hullet siden sidste observation. Ved længere nedetid afhænger genfinding af, hvad kilden stadig viser.

## Verifikation

Den arkiverede 6B-reference stammer fra workflowkørsel 46636730163. De 43 kildeaflæsninger og PostgreSQL-forbruget ovenfor blev målt i et isoleret Actions-job. De automatiske regressionstests bruger syntetiske feedposter til bl.a. samtidige skrivere, gentaget indlæsning, A→B→A, manglende overlap, delvis adgang, tilbagetrækning, historiske serier og senere sagsmatch. Der er endnu ingen måleserie fra firetimersdrift i produktion. [Målejob](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/46678704138) · [CI og tests](https://github.com/tborupc-netizen/EU-Legislative-Monitor/pull/11/checks)

Målingen kan gentages med `python -m pip install -r requirements-postgres.txt` og `python -m scripts.monitor.rss_audit --checkpoint /sti/til/arkiveret.sqlite --output audit.json`. Den separate manuelle **Fase 6C – datakvalitetsmåling** bruger den seneste betroede fase 1B-reference og måler lager på en lokal PostgreSQL-service. Sammenligninger fra forskelligt daterede checkpoints skal læses med deres respektive proveniens.
