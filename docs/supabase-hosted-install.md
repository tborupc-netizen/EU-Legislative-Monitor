# Installation af migrationer i hosted Supabase (fase 5A)

Vejledningen installerer repoets SQL-migrationer i det permanente Supabase-projekt `vikqbxptsmgxwbpgbrzp` (`https://vikqbxptsmgxwbpgbrzp.supabase.co`). Installationen sker med workflowen [supabase-setup.yml](../.github/workflows/supabase-setup.yml), som kun kan startes manuelt fra `main`. Standard er dry-run. Administratorforbindelsen gives kun midlertidigt og slettes igen bagefter. [Produktionsopsætning](production-setup.md) · [Lokal Supabase](supabase-setup.md)

## Hvad workflowen gør og ikke gør

| Trin | Indhold |
|---|---|
| Kontrol af forbindelsesstreng | Kræver `sslmode=require`, `verify-ca` eller `verify-full`, databasen `postgres` og enten session pooler (`*.pooler.supabase.com:5432` med brugeren `postgres.vikqbxptsmgxwbpgbrzp`) eller direkte forbindelse (`db.vikqbxptsmgxwbpgbrzp.supabase.co:5432`). Port 6543 (transaction pooler) og andre værter afvises, før der oprettes forbindelse. |
| Forbindelse | Kræver, at forbindelsen faktisk er krypteret, at brugeren er `postgres`, at Supabase Auth findes og at PostgreSQL er 15 eller nyere. |
| Historik | Læser `supabase_migrations.schema_migrations`. Afviser installationen, hvis databasen har migrationer, som ikke findes i repoet, hvis en ventende migration er ældre end den nyeste anvendte, eller hvis der findes monitor-objekter uden migrationshistorik. |
| Dry-run | `supabase db push --dry-run` viser de migrationer, der ville blive anvendt. Intet skrives. |
| Installation | Kun med `mode=apply` og `confirm_project=vikqbxptsmgxwbpgbrzp`. `supabase db push --yes` anvender de manglende migrationer i rækkefølge og registrerer hver i Supabases migrationshistorik. |
| Verifikation | Sammenligner historikken med filerne i `supabase/migrations` og databasens tabeller, views, RPC-funktioner, typer, triggere, rollen `monitor_collector`, RLS, politikker og rettigheder for `anon`, `authenticated`, `monitor_collector` og `PUBLIC` med [supabase/expected-schema.json](../supabase/expected-schema.json). Efter en installation skal den bestå. |

Workflowen bruger aldrig `db reset`, `migration repair`, `db pull`, `link`, `--include-all`, `--include-seed` eller `--include-roles`. Den eneste skrivende kommando er `supabase db push` uden ekstra flag. En offline test fejler, hvis en af de forbudte kommandoer kommer ind i workflowen.

GitHub-rettighederne er `contents: read`. Workflow-tokenet bruges kun til at hente Supabase CLI 2.75.0 fra den offentlige release, og filens SHA-256 kontrolleres. Forbindelsesstrengen læses fra miljøvariablen og vises aldrig: GitHub maskerer secret-værdien, værktøjet maskerer også passwordet separat og fjerner alle forbindelsesstrenge fra CLI-output, og rapporterne indeholder kun projektreference, migrationsnumre, antal objekter og eventuelle afvigelser.

### Deaktiverede automatiske API-grants og automatisk RLS

Migrationerne tildeler og fjerner selv alle rettigheder for `anon` og `authenticated` og slår RLS til på alle tabeller i `public`. De afhænger derfor ikke af Supabases automatiske grants. Med automatisk RLS kan Supabase også slå RLS til på tabeller i skemaet `monitor`. Den sidste migration giver indsamlerrollen en politik på alle tabeller med RLS, og ejeren `postgres` er ikke omfattet af RLS. Verifikationen accepterer derfor RLS på flere monitor-tabeller end forventet og viser dem under `rls_enabled_beyond_expected`. Ekstra rettigheder til `anon` eller `authenticated` accepteres aldrig.

Kompatibiliteten er afprøvet i CI med en simulering, der fjerner standardrettighederne i `public` og slår RLS til på alle nye tabeller i alle skemaer, også midlertidige importtabeller. Simuleringen er strengere end Supabases indstilling. Hele PostgreSQL-testsuiten, herunder brugeradskillelse og indsamleren med mindst mulige rettigheder, kører både med og uden simuleringen. [Simulering](../tests/supabase/hosted_defaults.sql) · [Workflow](../.github/workflows/phase-5a.yml)

## 1. Opret miljøet `supabase-setup`

1. Gå til **Settings → Environments → New environment** i repoet, og navngiv miljøet `supabase-setup`.
2. Under **Deployment branches and tags** vælges **Selected branches and tags**. Tilføj reglen `main`.
3. Under **Required reviewers** tilføjes ejeren. Slå **Prevent self-review** fra, hvis du selv både starter og godkender. Hver kørsel venter så på godkendelse, før den får adgang til secret.
4. Gem miljøet. Det skal ikke have andre secrets eller variabler.

## 2. Find forbindelsesstrengen

1. Åbn projektet i Supabase, og vælg **Connect**.
2. Vælg **Session pooler** og formatet **URI**. Strengen har formen `postgresql://postgres.vikqbxptsmgxwbpgbrzp:[YOUR-PASSWORD]@aws-<n>-<region>.pooler.supabase.com:5432/postgres`. Brug ikke **Transaction pooler** på port 6543.
3. Indsæt databasens password. Kender du det ikke, vælges **Project Settings → Database → Reset database password**. Brug et genereret password med bogstaver og tal. Specialtegn skal ellers percent-encodes, fordi Supabase CLI kræver en percent-encoded URL.
4. Tilføj `?sslmode=require` til sidst.

Strengen indeholder databasens administratorpassword. Skriv den ikke i chat, issues, kode, terminalhistorik eller filer i repoet.

## 3. Opret den midlertidige secret

**I browseren:** **Settings → Environments → supabase-setup → Environment secrets → Add environment secret**. Navn: `SUPABASE_ADMIN_DB_URL`. Værdi: strengen fra trin 2.

**Eller med GitHub CLI:** kommandoen beder om værdien uden at gemme den i shell-historikken. Brug ikke `--body`.

```sh
gh secret set SUPABASE_ADMIN_DB_URL --env supabase-setup --repo tborupc-netizen/EU-Legislative-Monitor
```

## 4. Kør dry-run

1. **Actions → Fase 5A – installér migrationer i hosted Supabase → Run workflow**.
2. Vælg branch `main` og `mode` `dry-run`. Lad `confirm_project` være tom.
3. Godkend kørslen, hvis miljøet kræver godkendelse.
4. Forventet resultat på det nye projekt: trinnet med dry-run viser **Would push these migrations** med de fire filer `20261129000100_monitor.sql`, `20261129000200_read_api.sql`, `20261130000100_web.sql` og `20261201000100_production.sql`. Verifikationstrinnet skriver **Verifikation: ikke installeret endnu**, de fire manglende migrationer og de første 30 af de manglende objekter. Hele listen står i artifactet. Jobbet er grønt.

Verifikationen er informativ før installationen, men kun for en ufuldstændig installation. En afvisning, en databasefejl eller en manglende rapport får jobbet til at fejle, også ved dry-run:

| Exitkode | Betydning | Dry-run | Apply |
|---:|---|---|---|
| 0 | Alt er installeret og verificeret | Grøn | Grøn |
| 2 | Migrationer eller objekter mangler eller afviger | Grøn, informativ | Fejler |
| 3 | Afvist af en sikkerhedsregel, f.eks. forbindelse, projekt eller historik | Fejler | Fejler |
| 4 | Databasefejl, f.eks. manglende rettighed | Fejler | Fejler |
| 5 | Uventet fejl | Fejler | Fejler |

Rapporten skrives ved alle udfald. Fejlmeddelelser forkortes til første linje og renses for forbindelsesstrenge og password.

Afviser workflowen forbindelsen, står årsagen i jobresuméet og i artifactet `supabase-setup-dry-run-…`, f.eks. manglende `sslmode=require`, forkert projekt eller port 6543. Ret secret, og kør igen.

## 5. Installér

1. Kør workflowen igen fra `main` med `mode` `apply` og `confirm_project` `vikqbxptsmgxwbpgbrzp`.
2. Forventet resultat: fire linjer `Applying migration …`, derefter **Finished supabase db push** og **Verifikation: bestået** i resuméet. Ved afvigelser fejler jobbet og viser højst 30 problemer i resuméet.
3. Kør eventuelt en dry-run mere. Den skal vise **Remote database is up to date** og en bestået verifikation.

`supabase db push` anvender hver migration i sin egen transaktion. Stopper en migration med en fejl, bliver den ikke registreret, og de efterfølgende anvendes ikke. Ret årsagen i en ny migration via en pull request. Workflowen reparerer eller nulstiller aldrig databasen.

## 6. Slet den midlertidige secret og skift password

Gør dette straks efter en bestået installation, også selv om installationen fejlede.

1. **Settings → Environments → supabase-setup → SUPABASE_ADMIN_DB_URL → Remove**, eller:

```sh
gh secret delete SUPABASE_ADMIN_DB_URL --env supabase-setup --repo tborupc-netizen/EU-Legislative-Monitor
```

2. Kontrollér, at miljøet ikke længere har secrets: `gh secret list --env supabase-setup --repo tborupc-netizen/EU-Legislative-Monitor` skal være tom.
3. Skift databasens password i Supabase: **Project Settings → Database → Reset database password**. Det gamle password har været i GitHubs secret store og i runnerens hukommelse. Skiftet påvirker ikke API-nøglerne eller webapplikationen.
4. Miljøet `supabase-setup` kan beholdes uden secret til en senere migration eller slettes under **Settings → Environments**.

Ved en senere migration gentages trin 3–6 med et nyt password.

## Bagefter

Installationen opretter kun skemaet, inklusive rollen `monitor_collector` uden login. Den importerer ingen data, opretter ingen brugere og starter ingen indsamling. De næste trin står i [production-setup.md](production-setup.md): Auth-indstillinger, indsamlerens loginrolle, baseline fra fase 1B og GitHub-miljøet `production`. Produktionsmails og Vercel er fortsat slået fra.

## Kontrol uden det permanente projekt

[CI-workflowen for fase 5A](../.github/workflows/phase-5a.yml) kører ved hver pull request:

- Offline tests af forbindelsesregler, maskering, CLI-kald og workflowens sikkerhedsregler.
- PostgreSQL 16 med TLS og password på runneren. Workflowens egne trin i [supabase-setup.sh](../.github/scripts/supabase-setup.sh) køres i rækkefølgen: preflight, dry-run, selvstændig verifikation af den tomme database, afvist installation uden korrekt bekræftelse, installation, verifikation, ny dry-run uden ventende migrationer og idempotent genkørsel. Hverken log, jobresumé eller rapporter må indeholde passwordet eller en forbindelsesstreng.
- Verifikation af en helt tom database, også uden Supabase Auth. En databasefejl giver exitkode 4, og en manglende rapport får trinnet til at fejle.
- Hele PostgreSQL-testsuiten med og uden simulering af hosted-indstillingerne.
- Supabases eget Postgres-billede via `supabase start`, hvor verifikationen skal bestå med Supabases roller og standardrettigheder.
