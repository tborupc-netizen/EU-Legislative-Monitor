# Opsætning af webapplikationen

## Lokalt med Supabase

Brug Node.js 24, npm og Docker. Start Supabase i repoets rod, indlæs SQL-migrationerne og importér et faktisk, kumulativt checkpoint. Kommandoerne i databasevejledningen viser både import og uafhængig verifikation. Brug samme SQLite-historik ved senere importer. [Database og checkpoint](supabase-setup.md)

1. Kør `supabase start`. På en eksisterende lokal instans køres også `supabase migration up --local`. Efter ændringer i Auth-konfigurationen genstartes den lokale stack.
2. Kør `supabase status` i en privat terminal. Opret `web/.env.local` med `NEXT_PUBLIC_SUPABASE_URL` og `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` fra den lokale instans. Brug publishable key eller den tilsvarende anon-nøgle. Indsæt aldrig en service role-nøgle eller en databaseforbindelse i webprojektet.
3. Åbn lokal Supabase Studio via URL’en fra CLI’en. Vælg Authentication → Users → Add user → Create new user. Angiv en e-mail og adgangskode, og markér kontoen som bekræftet. Opret bruger direkte for at teste uden udsendelse af invitationer. Offentlig registrering er slået fra i repoets Supabase-konfiguration.
4. Kør kommandoerne nedenfor. Åbn den lokale Next.js-adresse, log ind, og vælg **Tilføj lovgivningssag**. En ny brugers overblik starter tomt, også når databasen indeholder mange sager.

```sh
cd web
npm ci
npm run lint
npm run typecheck
npm run dev
```

For at afprøve produktionsbygget lokalt køres `npm run build` og derefter `npm start`. Den låste pakkeversion og `components.json` hører til i `web/`. Komponenterne i `components/ui` er hentet fra shadcn/ui’s officielle New York-register og tilpasset danske skærmlæsertekster og mobilnavigation. [shadcn/ui](https://ui.shadcn.com/)

## Sager og operatøradgang

En indsamlet sag kan følges med sagsnummer, `COD/…`, COM, KOM, CELEX eller et link fra EUR-Lex eller EU Law Tracker. Databasen normaliserer input. Ukendte identifikatorer lægges i en fælles kø med én post pr. kanonisk identifikator. Der er plads til 20 åbne anmodninger pr. bruger. Den daglige produktionskørsel verificerer identiteten i Law Tracker og CELLAR, konfigurerer indsamlingen og henter sagen historisk. Når publiceringen har kildebelæg for sagen, afslutter databasen anmodningen og opretter overvågningen i samme transaktion. Siden **Tilføj lovgivningssag** viser status og fremdrift. En bruger kan annullere en afventende anmodning og genforsøge en afsluttet anmodning højst én gang i timen. [Produktionsopsætning](production-setup.md)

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
