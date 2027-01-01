# Opsætning af TrackEU

## Lokalt med Supabase

Brug Node.js 24, npm og Docker. Start Supabase i repoets rod, indlæs SQL-migrationerne og importér et faktisk, kumulativt checkpoint. Kommandoerne i databasevejledningen viser både import og uafhængig verifikation. Brug samme SQLite-historik ved senere importer. [Database og checkpoint](supabase-setup.md)

1. Kør `supabase start`. På en eksisterende lokal instans køres også `supabase migration up --local`. Efter ændringer i Auth-konfigurationen genstartes den lokale stack.
2. Kør `supabase status` i en privat terminal. Opret `web/.env.local` med `NEXT_PUBLIC_SUPABASE_URL` og `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` fra den lokale instans. Brug publishable key eller den tilsvarende anon-nøgle. Indsæt aldrig en service role-nøgle eller en databaseforbindelse i webprojektet.
3. Åbn lokal Supabase Studio via URL’en fra CLI’en. Vælg Authentication → Users → Add user → Create new user. Angiv en e-mail og adgangskode, og markér kontoen som bekræftet. Opret bruger direkte for at teste uden udsendelse af invitationer. Offentlig registrering er slået fra i repoets Supabase-konfiguration.
4. Kør kommandoerne nedenfor. Åbn den lokale Next.js-adresse, log ind, og vælg **Tilføj sag**. En ny brugers oversigt starter tomt, også når databasen indeholder mange sager.

```sh
cd web
npm ci
npm run lint
npm run typecheck
npm run dev
```

For at afprøve produktionsbygget lokalt køres `npm run build` og derefter `npm start`. Den låste pakkeversion og `components.json` hører til i `web/`. Komponenterne i `components/ui` er hentet fra shadcn/ui’s officielle New York-register og tilpasset danske skærmlæsertekster og mobilnavigation. [shadcn/ui](https://ui.shadcn.com/)

## App-skifteren

Øverst i sidebjælken skifter du mellem HvemSigerEU, NextEU, TrackEU og EUtemplate i samme fane.

| Applikation | Valgfri miljøvariabel | Standardadresse |
|---|---|---|
| HvemSigerEU | `NEXT_PUBLIC_HVEMSIGEREU_URL` | `https://hvemsigereu.vercel.app/` |
| NextEU | `NEXT_PUBLIC_NEXTEU_URL` | `https://nexteu.vercel.app/` |
| TrackEU | `NEXT_PUBLIC_TRACKEU_URL` | `https://trackeu.vercel.app/` |
| EUtemplate | `NEXT_PUBLIC_EUTEMPLATE_URL` | `https://eu-template.vercel.app/` |

Adresserne indlæses ved build. Standardadressen for TrackEU er `https://trackeu.vercel.app/`.

## Fælles konto

Se [I4–I5 og produktionsvejledningen](shared-account.md) for invitation, nulstilling og login i søsterapps.

## Sager og operatøradgang

En indsamlet sag kan følges med sagsnummer, `COD/…`, COM, KOM, CELEX eller et link fra EUR-Lex eller EU Law Tracker. Databasen normaliserer input. Ukendte identifikatorer lægges i en fælles kø med én post pr. kanonisk identifikator. Der er plads til 20 åbne anmodninger pr. bruger. Den daglige produktionskørsel verificerer identiteten i Law Tracker og CELLAR, konfigurerer indsamlingen og henter sagen historisk. Når publiceringen har kildebelæg for sagen, afslutter databasen anmodningen og opretter overvågningen i samme transaktion. Siden **Tilføj sag** viser status og fremdrift. En bruger kan annullere en afventende anmodning og genforsøge en afsluttet anmodning højst én gang i timen. [Produktionsopsætning](production-setup.md)

En bruger, der følger en sag, kan lukke den med **Luk sag** i sagshovedet efter at have skrevet sagsnummeret. Følger ingen andre sagen, slettes dens egne data ved næste daglige kørsel. **Indstillinger → Lagerplads** viser forbruget. `MONITOR_STORAGE_LIMIT_MB` (serverside, valgfri, standard 500) angiver databasens grænse i MB. [Luk sag og lagerplads](production-setup.md#luk-sag-og-lagerplads-4-december-2026)

Manuel godkendelse eller afvisning i dokumentpanelet kræver en autentificeret operatør på tilladelseslisten. En betroet administrator kan tilføje Auth-brugerens UUID med parameterbundet SQL i en privat databaseforbindelse:

```sql
insert into monitor.web_reviewers(user_id) values ($1) on conflict do nothing;
```

RPC’en kontrollerer operatørrettigheden igen ved hver skrivning. Relationens identitet, beslutning, bruger-id, observationstid og begrundelse bevares. Fjern operatørens række for at tilbagekalde adgangen.

## Senere opsætning af hosted Supabase og Vercel

1. Når ejeren godkender et miljø, vælg det korrekte Supabase-projekt. Tag backup, gennemgå `supabase db push --dry-run`, og anvend alle migrationer som beskrevet i databasevejledningen. Importér checkpointet med serveradgang, og kør `verify-sqlite`.
2. I hosted Authentication-indstillinger slås **Allow new users to sign up** fra. Denne projektindstilling konfigureres separat fra lokale `config.toml`. Kontrollér, at e-mail/adgangskode er aktiveret, og opret de tilladte brugere. Begræns Data API til `public` for applikationen.
3. Ved en senere godkendt Vercel-opsætning importeres repoet med **Root Directory** `web`, **Framework Preset** Next.js, Node.js 24, installation `npm ci` og build `npm run build`. Brug standardoutput for Next.js.
4. Angiv projektets to `NEXT_PUBLIC_SUPABASE_*`-værdier i det tiltænkte miljø før build. Brug et separat Supabase-testprojekt til previews med testdata. Tilføj det konkrete HTTPS-domæne som Site URL i Supabase Auth og eventuelle nødvendige, præcise redirect-URL’er. Genbyg når de offentlige buildvariabler skifter.
5. Test anonym direkte adgang til en sag, login, søgning, brugeradskillelse og logout på domænet. Behold databaseforbindelsen i den separate serversideindsamler. Webapplikationen bruger udelukkende brugerens Supabase-session.

## Browserkontrol

Workflowen starter en midlertidig Supabase-instans, gendanner standardbranchens checkpoint og bygger Next.js. Playwright læser testankre fra de faktiske importerede dokumenter. To midlertidige brugere oprettes med Supabases lokale Admin API og fjernes efter testen. Chromium kører mod produktionsserveren med desktop- og mobilviewport. Workflowens enkelte kommandoer kan gentages lokalt. Den privilegerede testnøgle skal kun gives til testprocessen på loopback. [Workflow](../.github/workflows/phase-3.yml) · [Browserprøver](../tests/phase3/browser.py)

## Cache af indsamlede data

Sager, dokumenter, møder og hændelser er ens for alle indloggede brugere og læses gennem en fælles servercache (`web/lib/corpus.ts`). Den skifter ved hver ny indsamling, ved datoskift, ved ny udgivelse af appen, ved operatørens vurderinger og senest efter 6 timer. Fulgte sager, indstillinger, anmodninger og mails læses altid direkte for den enkelte bruger og må ikke lægges i cachen. Rettes data direkte i databasen uden en ny indsamling, kan den tidligere visning ses i op til 6 timer på serveren og yderligere 5 minutter i en åben browserfane. [Måling og begrundelse](phase-6a-2-report.md)

## Opbygning (fase 7)

Appen er bygget op om de fulgte lovgivningssager.

- **Mine sager** viser ét kort pr. sag med status, fase, næste bekræftede møde og de tre nyeste grunddokumenter. »Ny« markerer et dokument, hvor dokumentet eller en af dets versioner er set første gang inden for de seneste 14 dage. Hver sag har sin egen side med fanerne **Dokumenter** og **Møder**. Fanerne viser antal grunddokumenter og bekræftede mødedatoer. **Kildestatus** er et link nederst på sagssiden. Sagens seneste opdatering står i øverste højre hjørne af topbjælken.
- **Gør til startside** (knappenålsikonet) på en sag får appen til at åbne direkte på den sag. Valget gemmes i en cookie i den aktuelle browser og kan fjernes med samme knap. **Mine sager** viser altid alle sager.
- **Fasen** (Fremsat, Arbejdsgruppe, Coreper/Rådet, Trilog, Vedtaget) udledes kun af kildedata i `web/lib/phase.ts`:
  - procedurehændelser fra EU Law Tracker/CELLAR, fx `DELIB_WP_byCONSIL` → Arbejdsgruppe, `NGT_INST_byEP_CONSIL_COM` → Trilog og `APR_R1_byCONSIL` → Vedtaget
  - afholdte, bekræftede mødeblokke (arbejdsgruppe → Arbejdsgruppe, Coreper eller ministerråd → Coreper/Rådet)
  - CELLAR-status »Vedtaget«
  - en hændelse med fremtidig dato tæller som planlagt og ikke som nået
  - en verserende sag uden dokumenteret behandling i Rådet står på »Fremsat«
  - uden nogen kilde vises ingen fase
  - Trilog vises kun, når en procedurehændelse dokumenterer den
- **Dokumenter** er et tidslinje-feed grupperet efter mødeblok, nyeste møde først:
  - Et dokument vises under hvert møde, som en af dets versioner er knyttet til. Versioner uden møde placeres efter deres egen dokumentdato mellem møderne, og hvert løb af dokumenter mellem to møder får sin egen overskrift »Uden mødetilknytning« med datospænd. Datoen bestemmer kun placeringen; der udledes ingen mødetilknytning af den (`web/lib/feed.ts`). Et dokument, der står under et bekræftet møde, gentages ikke under et sandsynligt eller muligt møde: dets øvrige versioner vises under det bekræftede møde, og den svagere tilknytning står stadig på fanen Møder og i dokumentets detaljer.
  - Optællingen og filtrene gælder grunddokumenter. Sidedelingen er 50 indslag pr. side. En mødegruppe, der fortsætter på næste side, markeres »(fortsat)«.
  - Hver række viser:
    - farvet typemærke (ST, WK, CM, Kommissionen m.fl.) med en forklaring af dokumenttypen ved mouseover
    - det udledte emne med fed foran en læsbar titel, fx »Bemærkninger: Member states' General Comments«
    - nummer, dato og antal versioner
    - direkte link til den offentliggjorte PDF: kun »DA«, når der findes en dansk udgave, ellers »EN«. Er dokumentet offentligt ifølge Østrigs parlaments EU-database uden en officiel fil, linker »EN · AT« direkte til den engelske PDF dér (`monitor_source_files`). Hvis der kun er en tysk kopi, linker »Offentlig · AT« til dokumentets side dér. Hverken appen eller indsamleren henter filen. Ellers »Ikke offentliggjort« eller »Ikke offentlig«
    - en kopiknap, der kopierer en Outlook-søgning efter mails med dokumentet vedhæftet, fx `vedhæftetfil:"st15648" harvedhæftedefiler:ja`
  - Der er ingen søgefelt, filtermenuer eller »Ny«-mærker på sagssiden. Højrekolonnen viser næste bekræftede møde, dokumentserier, tekst (offentliggjort eller ej) og emner. Serier, tekst og emner virker som filtre.
  - Under ca. 1100 px ligger højrekolonnen over feedet. Under ca. 760 px viser fasen kun den aktuelle fase og »x af 5«.
- **Læsbare titler**: EU Law Tracker navngiver nogle dokumenter med filnavn, fx »ST_15727_2026_REV_1 (Provisional agenda)«. Her vises emnet i parentesen. Et filnavn uden emne vises ikke som titel.
- **Den korte titel** fjerner den lange forslagstitel, som Rådets titler gentager, og viser den del, der beskriver dokumentet. En afsluttende referenceblok som »[ref. … - 12969/26 + ADD 1-5]« ignoreres. Står det beskrivende først (»Consultation of the European Economic and Social Committee by the Council on a Proposal for …«), bruges delen før forslagstitlen. Kommissionens arbejdsdokumenter navngives efter deres egen del før »Ledsagedokument til«/»Accompanying the document«, fx »Resumé af rapporten om konsekvensanalysen«; titler med lutter versaler vises med almindelig skrivemåde. Den fulde originaltitel vises ved mouseover og i detaljepanelet.
- **Afsender, modtager og emne** læses fra den offentliggjorte PDF's første side (»From«, »To«, »Subject«, på dansk »fra«, »til«, »Vedr.«). Hvis siden mangler, udledes afsender af titlen, fx »Comments by Poland«, og vises som udledt.
- **Møder** vises på samme tidslinje med dato, organtype (arbejdsgruppe, Coreper eller ministerråd), forum og sagens dokumenter fra mødet. Tyske organnavne fra Østrigs parlaments EU-database vises på engelsk (`web/lib/body-names.ts`). Rækkefølgen er: en engelsk registrering af samme organ; det engelske navn på samme arbejdsgruppe fra en af sagens dagsordener (samme østrigske gruppekode, fx `WWBIN`); en oversættelse, når alle dele af navnet er kendte. Ukendte navne vises uændret, og kildens navn står ved mouseover i registreringerne. Navne med lutter versaler vises med almindelig skrivemåde, og »ATT.« bliver til »(attachés)«. Titler på mødeindkaldelser (CM med »Date: … Time: … Venue: …«) vises som organ og sag uden dato, tid og sted. Sandsynlige og mulige møder kan vises med ét klik.

Migrationen `20261202000100_first_pages.sql` tilføjer læse-viewet `monitor_first_pages`. Viewet indeholder første side af hver offentliggjort fil, og de eksisterende RLS-regler gælder. Installér migrationen i hosted Supabase med **Fase 5A** (dry-run, derefter apply). Indtil da viser appen dokumentlisten uden PDF-sidens afsender, modtager og emne.

Migrationen `20261203000100_source_file_links.sql` tilføjer læse-viewet `monitor_source_files`. Viewet indeholder adressen på offentlige engelske PDF'er i Østrigs parlaments EU-database. Kolonnen `file_link` udfyldes for eksisterende rækker, når migrationen anvendes. Det omskriver `monitor.source_observation` én gang. Installér migrationen med **Fase 5A** (dry-run, derefter apply). Indtil da linker appen som før til emnesiden (»Offentlig · AT«). Links til kopier, som indsamleren observerede før denne ændring, kommer først efter den næste østrigske kørsel.

Migrationen `20261207000100_multilingual_source_files.sql` udvider viewet `monitor_source_files` med offentlige flersprogede PDF'er (»mehrsprachig«, fx Rådets oversendelse af et nationalt parlaments udtalelse). Sagssiden viser dem som »PDF · AT« med direkte link til PDF'en. Har versionen også en engelsk kopi, vises »EN · AT«. Migrationen omskriver også `monitor.source_observation` én gang, og den kræver midlertidigt plads svarende til tabellens størrelse. Installér den med **Fase 5A** (dry-run, derefter apply). Indtil da linker appen som før til emnesiden. Flersprogede emner, som indsamleren har cachet før ændringen, læses én gang igen ved næste østrigske kørsel. [Undersøgelse og begrænsninger](data-sources.md#flersprogede-dokumenter-i-østrigs-eu-database-7-december-2026)
