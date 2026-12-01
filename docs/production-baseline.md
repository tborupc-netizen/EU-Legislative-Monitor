# Produktionsbaseline i hosted Supabase (fase 5C)

Vejledningen etablerer produktionens indsamlingshistorik i projektet `vikqbxptsmgxwbpgbrzp` ud fra det seneste betroede fase 1B-checkpoint. Det sker med workflowen [production-baseline.yml](../.github/workflows/production-baseline.yml). Den kan kun køre fra `main` i miljøet `production` og bruger alene `MONITOR_DATABASE_URL`, altså indsamlerens begrænsede login `eulm_collector`. Den kræver ingen administratoradgang. Standard er dry-run. [Produktionsopsætning](production-setup.md) · [Installation af migrationer](supabase-hosted-install.md)

Workflowen starter ikke den daglige indsamling og sender ingen mails. Fase 1B-målingen fortsætter uændret i sine egne artifacts.

## Hvad workflowen gør

| Trin | Indhold |
|---|---|
| Checkpoint | `scripts/checkpoint.py` henter det seneste checkpoint fra fase 1B på `main` med den eksisterende validering. Kun planlagte eller manuelle kørsler fra repoet selv godtages. Checkpointet skal indeholde alle gennemførte målinger og bestå SQLite-kontrollen. Artifactnavn, artifact-id, workflow-run, attempt, commit og SHA-256 gemmes i `provenance.json`. |
| Forbindelse | `MONITOR_DATABASE_URL` skal bruge TLS (`sslmode=require` eller strengere), databasen `postgres` og enten session pooler på port 5432 med brugeren `eulm_collector.vikqbxptsmgxwbpgbrzp` eller direkte forbindelse til `db.vikqbxptsmgxwbpgbrzp.supabase.co` som `eulm_collector`. Andre værter, port 6543 og administratorbrugeren afvises, før der oprettes forbindelse. |
| Rolle og rettigheder | Rollen må ikke være superbruger eller have `BYPASSRLS`, og den skal være medlem af `monitor_collector`. De tabeller, bootstrap skriver i, skal findes, og rollen skal have de nødvendige rettigheder. |
| Databasens tilstand | Antal lineages, kørsler, sager, versioner, tekstsider, checkpoints, notifikationer og overvågninger. Importen afvises, hvis der findes en produktionslineage eller indsamlede data uden lineage. |
| Checkpointets indhold | Sager, grunddokumenter, versioner, tekstsider og kørsler i den fil, der vil blive importeret. |
| Import, kun ved apply | Kræver `mode=apply` og `confirm_project=vikqbxptsmgxwbpgbrzp`. Tager produktionsindsamlingens databaselås, så importen aldrig overlapper en kørsel, og kalder den eksisterende `checkpoint bootstrap`. Data, det komprimerede checkpoint og lineage skrives i én transaktion. Baseline-sagerne konfigureres til indsamling. |
| Verifikation efter import | Lineage har artifactets SHA-256 og checkpointets sidste kørsel. Det gemte checkpoint er det importerede og kan gendannes. En gendannet kopi sammenlignes med PostgreSQL datasæt for datasæt, inklusive hver tekstside. Antal versioner stemmer. Ingen notifikationer er dannet. Alle sager har en baseline-aktivering. |

Historiske ændringer i baseline markeres som historik og giver aldrig mail. En bruger, der følger en sag bagefter, får kun ændringer fra senere kørsler.

Workflowen bruger samme concurrency-gruppe som den daglige produktionsindsamling, `production-collection`, så de aldrig kører samtidig. GitHub-rettighederne er `contents: read` og `actions: read`. Det sidste kræves for at hente fase 1B-artifactet. Rapporten indeholder proveniens, antal og resultater, men aldrig forbindelsesstreng eller password. SQLite-filen uploades ikke.

### Exitkoder

| Kode | Betydning |
|---:|---|
| 0 | Dry-run: klar til import. Apply: importeret og verificeret |
| 2 | Ikke muligt i denne tilstand, f.eks. fordi baseline allerede er etableret, eller verifikationen efter import fandt afvigelser |
| 3 | Afvist af en sikkerhedsregel: forbindelse, rolle, rettigheder, checkpoint eller bekræftelse |
| 4 | Databasefejl |
| 5 | Uventet fejl |

Alle andre koder end 0 får jobbet til at fejle. Rapporten skrives ved alle udfald. Mangler den, fejler jobbet også.

## Forudsætninger

- Alle migrationer er installeret og verificeret med [installationsworkflowen](supabase-hosted-install.md), og den midlertidige administrator-secret er slettet.
- Loginrollen `eulm_collector` findes og er medlem af `monitor_collector`. Se [production-setup.md, trin 2](production-setup.md#2-opret-indsamlerens-databaserolle).
- Fase 1B har et gennemført checkpoint på `main`, og dets artifact er ikke udløbet.

## 1. Konfigurér miljøet `production`

1. **Settings → Environments → New environment** `production`, hvis det ikke findes.
2. Under **Deployment branches and tags** vælges **Selected branches and tags** med reglen `main`. Tilføj gerne dig selv under **Required reviewers**.
3. Tilføj environment-secret `MONITOR_DATABASE_URL` med Session pooler-adressen for indsamleren:

   `postgresql://eulm_collector.vikqbxptsmgxwbpgbrzp:<password>@aws-<n>-<region>.pooler.supabase.com:5432/postgres?sslmode=require`

   Værten står i Supabases **Connect**-dialog under **Session pooler**. Passwordet er indsamlerrollens og ikke databasens administratorpassword. Med GitHub CLI beder kommandoen om værdien uden at gemme den i shell-historikken:

```sh
gh secret set MONITOR_DATABASE_URL --env production --repo tborupc-netizen/EU-Legislative-Monitor
```

4. Sæt **ikke** `MONITOR_PRODUCTION_ENABLED`, `MONITOR_MAIL_MODE=send` eller `MONITOR_PRODUCTION_EMAILS` endnu. Den daglige indsamling og mails forbliver slået fra.

Secret `MONITOR_DATABASE_URL` er permanent, fordi den daglige indsamling senere bruger den. Den slettes ikke efter baseline.

## 2. Dry-run

1. **Actions → Fase 5C – etablér produktionsbaseline → Run workflow**.
2. Vælg branch `main` og `mode` `dry-run`. Lad `confirm_project` være tom. Godkend kørslen, hvis miljøet kræver det.
3. Kontrollér jobresuméet:
   - **Produktionsbaseline, dry-run: klar til import**
   - **Checkpoint:** artifactnavn, run, attempt og SHA-256
   - **Før import:** antal sager, dokumenter, versioner, tekstsider og kørsler
   - **Database:** `TLS true`, `lineage 0`, `kørsler 0`, `versioner 0`
4. Notér artifactnavnet og SHA-256. Rapporten ligger også i artifactet `production-baseline-dry-run-…` i 90 dage.

Til sammenligning gav artifactet `phase-1b-state-46491493494-1` fra 30. november 2026 (SHA-256 `b1add8b7e077e64d1b56b04724246dd3f75bbf8cea638a0397fb32b0d9e7980d`) 3 sager, 120 dokumenter, 168 versioner, 592 tekstsider og 2 kørsler. Det tal stammer fra en lokal prøve. Fase 1B kører dagligt, så dry-run vil normalt vise et nyere artifact med flere kørsler.

Ved en afvisning står årsagen i resuméet, f.eks. forkert bruger, manglende TLS, manglende rettigheder eller et udløbet artifact. Ret årsagen, og kør dry-run igen.

## 3. Apply

1. Kør workflowen igen fra `main` med `mode` `apply` og `confirm_project` `vikqbxptsmgxwbpgbrzp`.
2. Workflowen henter checkpointet igen og importerer det, der var det seneste betroede ved starten af kørslen. Kontrollér, at resuméet viser samme artifact og SHA-256 som dry-run. Er fase 1B kørt i mellemtiden, er det et nyere artifact. Det er også betroet, og navnet registreres.
3. Forventet resultat:
   - **Produktionsbaseline, apply: importeret og verificeret**
   - **Verifikation: bestået, N af N datasammenligninger ens, mails dannet: 0**
4. En ny dry-run viser derefter **ikke mulig: A production lineage already exists**, og jobbet fejler med kode 2. Det er det forventede svar, når baseline er etableret.

Importen kan ikke gentages, og en eventuel fejl ruller hele transaktionen tilbage. En fejlet apply efterlader derfor databasen uden lineage, og den kan køres igen.

## Bagefter

Baseline er produktionens startpunkt. Produktionsindsamlingen fortsætter fra det gemte checkpoint i PostgreSQL. Fase 1B's senere checkpoints afvises af databasen, fordi de tilhører en anden historik. Næste trin står i [production-setup.md](production-setup.md#4-konfigurér-github). De er ikke en del af denne fase: aktivering af `MONITOR_PRODUCTION_ENABLED`, Resend og Vercel.

## Kontrol uden det permanente projekt

[Fase 5A-workflowen](../.github/workflows/phase-5a.yml) kører [testene](../tests/postgres/test_production_baseline.py) mod PostgreSQL med TLS og password, både med og uden simulerede hosted-indstillinger. Testene kører præcis samme trinscript som workflowen, med en midlertidig loginrolle i `monitor_collector`:

- Dry-run skriver intet.
- Apply med forkert bekræftelse afvises.
- Apply importerer, og verifikationen består uden mails. En senere overvågning giver heller ingen mail for historikken.
- Gentaget apply og dry-run afvises, fordi lineage findes.
- Administratorrollen afvises, ligesom en optaget produktionslås, en forkert SHA-256, et andet artifact og en database med data uden lineage.
- Hverken log, resumé eller rapport indeholder rollens password eller en forbindelsesstreng.
