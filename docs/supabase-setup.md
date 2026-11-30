# Supabase og PostgreSQL

Fase 2 bruger PostgreSQL 15 eller nyere. Den lokale Supabase-konfiguration bruger PostgreSQL 17, Supabase Auth og PostgREST. Python kræver 3.11 eller nyere. Til indsamling og PDF-tekst skal Popplers `pdftotext` være på PATH. En ren import kræver kun Python-afhængighederne.

## Start en lokal database

Installér Docker og Supabase CLI. CI-kontrollen er afprøvet med CLI 2.75.0. Kør fra repoets rod. Projektets SQL-migrationer ligger i Supabases normale migrationsmappe og indlæses ved første start.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-postgres.txt
supabase start
supabase migration list --local
```

For en allerede startet udviklingsdatabase anvendes nye migrationer med `supabase migration up --local`. Lokal Auth kræver, at en administrator opretter testbrugerne. Indstillingen er i den lokale CLI-konfiguration.

Indlæs de lokalt genererede forbindelsesoplysninger i den aktuelle Bash-session. Undgå shell tracing under dette trin. En eventuel `.env` er udeladt fra Git. `.env.example` viser de tre variabelnavne.

```sh
set +x
eval "$(supabase status -o env)"
export MONITOR_DATABASE_URL="$DB_URL"
export NEXT_PUBLIC_SUPABASE_URL="$API_URL"
export NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY="${PUBLISHABLE_KEY:-$ANON_KEY}"
```

Python bruger kun `MONITOR_DATABASE_URL`. Webklienten får projektets offentlige URL, publishable key og brugerens session. Databaseadgangskode, service role, secret key og JWT-signering hører til på serveren. Lad kun `public` være eksponeret i Data API for denne applikation. Tabellen med brugernes overvågning bruger `auth.uid()`.

## Hent og importér et faktisk checkpoint

GitHub CLI skal have læseadgang til repositoriets Actions-artifacts. Vælg en privat, tom mappe uden for repoet. Kommandoen finder seneste betroede checkpoint fra den eksisterende måling på `main`, inklusive genkørsler. Ved første measurement uden tidligere artifact oprettes ingen fil.

```sh
state_dir="$(mktemp -d)"
GITHUB_REPOSITORY=tborupc-netizen/EU-Legislative-Monitor DEFAULT_BRANCH=main \
  python scripts/checkpoint.py "$state_dir"
python -m scripts.backend import-sqlite "$state_dir/monitor.sqlite"
python -m scripts.backend import-sqlite "$state_dir/monitor.sqlite"
python -m scripts.backend verify-sqlite "$state_dir/monitor.sqlite"
```

En egen kumulativ SQLite-fil kan gives direkte til begge kommandoer. Første import skriver en SHA-256-kvittering og optælling. Gentagelsen giver `already_imported: true`. Verifikationen sammenholder antal og ordreuafhængige SHA-256-aftryk med en konsistent, skrivebeskyttet kopi af kilden. Forvent `equal: true` på et rent migrationsmål. En afvigelse giver afslutningskode 2 og navnet på det pågældende datasæt. En efterfølgende manuel tilbagetrækning eller en ny relationsevaluering i PostgreSQL kan give en tilsigtet forskel. Kør den oprindelige migreringskontrol før sådanne ændringer.

Én målbase følger én kumulativ indsamlingshistorik. Fortsæt med samme private SQLite-fil, når den kopieres til en ny maskine. Importen afviser et forkert forløb eller en afkortet serie ved at sammenligne kørslers id og observationstid. To uafhængigt startede historikker kræver hver sin prøvedatabase. Samtidige udgivelser serialiseres i PostgreSQL. Fejler importen, rulles transaktionen tilbage, og samme checkpoint kan genindlæses.

## Konfigurér og indsaml sager

Operatøren vælger aktiv overvågning pr. sag i `monitor.collection_config`. Personlige indstillinger i `public.monitor_watches` er adskilt fra indsamlingen. Eksemplerne bruger kun officielle identiteter og oplyste organer. Gentag `--keyword` eller `--body` for hvert element. Angivne lister erstatter den tidligere liste. Udeladte felter bevares.

```sh
python -m scripts.backend configure '2023/0156(COD)' --com 'COM(2023) 258 final' --celex 52023PC0258 \
  --body 'Working Party on Customs Union' --body 'Coreper II' --body 'Economic and Financial Affairs Council'
python -m scripts.backend configure '2021/0106(COD)' --celex 52021PC0206 --keyword 'Artificial Intelligence Act'
python -m scripts.backend configure '2026/0265(COD)' --celex 52026PC0590 --keyword 'Public Procurement Act'
python -m scripts.backend collect --state "$state_dir/monitor.sqlite" --output "$state_dir/result" --pdf-limit 8
python -m scripts.backend configure '2021/0106(COD)' --inactive
```

`collect` er beregnet til udvikling og prøvedatabaser. En database med produktionshistorik afviser kommandoen og bruges med `production-run`, som gendanner checkpointet fra PostgreSQL. [Produktionsopsætning](production-setup.md)

En ny PG-indsamling kan begynde med en ny privat SQLite-fil mod en tom database. Hvis databasen allerede er importeret, bruges samme historik som ovenfor. Den fælles indsamler genbruger dokumenterede kildeankre, observationstider, filkontrol og batchgrænser. Et netværksbrud kan give en delvis måling. Læs `measurement.json` og `monitor_source_coverage`. En afbrudt publicering kan gentages med `import-sqlite` på det færdige lokale checkpoint. Fase 1B's plan er fortsat en selvstændig, SQLite-baseret GitHub Actions-kørsel.

Operatører kan journalføre en manuel vurdering af et eksisterende `relation_id` fra `monitor_relations`:

```sh
python -m scripts.backend review "$relation_id" approved --reviewer "$operator" --reason "$evidence"
```

`rejected` fjerner relationen fra de almindelige læseviews. `reset` genåbner den automatiske vurdering. Tidligere vurderinger og det oprindelige belæg kan stadig revideres.

## Dataadgang til Next.js

Brug den autentificerede brugers Supabase-klient med genererede TypeScript-typer. Ved et senere frontendprojekt genereres typerne med `supabase gen types typescript --local --schema public`. Alle navne i tabellen ligger i `public`.

| Behov | View eller funktion og valg af rækker |
|---|---|
| Mine sager og indstillinger | `monitor_my_cases`. Læs og skriv egne `monitor_watches` med sag, sprog, hændelsestyper og aktiv status. Ejer-id udfyldes af Auth. |
| En sag og tidslinje | `monitor_cases` filtreret på `case_id` viser identifikatorer, registrerede møder, dokumentantal og seneste kildeopdatering. `monitor_procedure_events` har dato, hændelsestype og belagte versioner. |
| Ændringer og dokumenter | `monitor_recent_changes` sorteret på `observed` og `source_row` faldende. `monitor_documents` grupperer pr. sag og grunddokument. `monitor_versions` filtreres på `base_id` og `case_id`, `monitor_editions` på `version_id`. |
| Møder og løse dokumenter | `monitor_meetings` med `timing` og `confidence`. `monitor_meeting_documents` med både sags- og møde-id. `monitor_unlinked_versions` giver versioner uden registreret mødeforbindelse i den pågældende sag. |
| Belæg og kvalitet | `monitor_relations` har automatisk og gældende sikkerhed, afgørelse og accept. `monitor_evidence` har kilde, locator, tidspunkt og begrundelse. `monitor_access_history` viser samtidige eller modstridende adgangspåstande. `monitor_source_coverage` indeholder observationstal, forsøg, fejl og seneste succes pr. kilde. `monitor_run_quality` har fuldstændighed og dækningshuller. |
| Søgning | RPC `monitor_search`. En række pr. grunddokument, med `hit_count` og en rangordnet `hits`-liste. Hvert sidetræf identificerer version, sprog, filkomponent, fysisk side, uddrag og kilde-URL. |

Eksempel med en logget ind klient:

```ts
const { data, error } = await supabase.rpc("monitor_search", {
  p_query: '"customs authorities" AND (data OR declaration) NOT railway',
  p_case: "2023/0156(COD)",
  p_language: "en",
  p_limit: 20,
  p_hits_per_document: 5,
})
```

Udelad `p_case` for søgning på tværs. Yderligere filtre er `p_document_type` (serie eller registerkategori), `p_date_from` og `p_date_to` (inklusiv kildeoplyst dokumentdato), `p_access` og `p_meeting`. `p_offset` bladrer i grunddokumenterne. Grænserne er 100 grupper og 100 viste træf pr. gruppe. Brug det returnerede `base_id` som `p_base_id` og øg `p_hit_offset` for at læse de næste træf inden for samme grunddokument. Antallet af træf dækker alle match i gruppen. `match` er `metadata` eller `page`, og `url_kind` angiver officiel fil eller kildepost. Metadata uden oplyst sprog har `language = null`. `access` gælder træffet, og `version_access` gælder dokumentversionen. Uddrag er almindelig tekst med markørerne `[[` og `]]`. Render dem som tekstnoder.

Vis de fire adgangsværdier `public`, `partial`, `not_public` og `unknown` særskilt. Vis filens `index_status` ved siden af offentlighedsstatus, også efter en HTTP-fejl. Møder kan være `confirmed`, `probable` eller `possible`. Manglende historiske observationer betyder ukendt dækning.

## Kontrol og senere hosted opsætning

```sh
python -m unittest discover -s tests -v
MONITOR_TEST_DATABASE_URL="$MONITOR_DATABASE_URL" python -m unittest discover -s tests/postgres -v
python tests/postgres/benchmark.py
SUPABASE_TEST_ADMIN_KEY="$SERVICE_ROLE_KEY" python tests/postgres/supabase_smoke.py
```

PostgreSQL-tests kræver en **lokal testserver** med ret til at oprette en midlertidig database og roller. Testen opretter og fjerner sin egen database. Benchmarken læser de tre kendte sager. HTTP-testen kræver en lokal Supabase-instans med et importeret checkpoint med søgbar dansk eller engelsk sidetekst. Den opretter og fjerner to lokale testkonti. Vanilla PostgreSQL får kun et minimalt Auth-testskema i engangsdatabasen. Supabase leverer selv Auth-skemaet.

Når et hosted projekt er godkendt og oprettet af ejeren, log ind med Supabase CLI, vælg det tiltænkte projekt, tag backup og gennemse ændringerne:

```sh
supabase login
supabase link --project-ref "$PROJECT_REF"
supabase db push --dry-run
supabase db push
```

Brug en privat direkte PostgreSQL-forbindelse eller session-pooler med TLS til importen. Den skal kunne skrive i `monitor`, tage en transaktionslås og oprette midlertidige tabeller. Brug aldrig testens Auth-fixture på et hosted projekt. Konfigurér projektets Auth-udbyder og godkendte redirect-URL'er til den kommende klient. Migrationshistorik, eksport af PostgreSQL og det oprindelige SQLite-checkpoint skal kunne gendannes hver for sig. Den eksisterende Actions-workflow behøver ingen databasehemmeligheder. [SQL-migrationer](../supabase/migrations) · [Kontrollerede resultater](phase-2-report.md)
