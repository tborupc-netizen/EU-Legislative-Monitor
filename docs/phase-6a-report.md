# Fase 6A – performanceoptimering af webapplikationen

Rapporten dokumenterer analysen af den langsomme navigation, de gennemførte ændringer og de målte tider før og efter. Alle tal er målt i GitHub Actions mod en midlertidig lokal Supabase-stak med det faktiske fase 1B-checkpoint. Det permanente Supabase-projekt og Vercel-projektet er ikke berørt, og der er ikke målt i produktion. Tallene viser derfor den relative forbedring, ikke de præcise produktionstider.

## Målemetode

Workflowen [Fase 6A – navigationsmåling](../.github/workflows/phase-6a.yml) kører ved hver pull request:

1. Starter Supabase CLI 2.75.0 med en ES256-signeringsnøgle, der genereres i jobbet og aldrig gemmes. Hosted Supabase-projekter bruger asymmetriske nøgler som standard, og det afgør, om `getClaims()` kan verificere lokalt.
2. Importerer fase 1B-checkpointet, måler alle sidernes databaseforespørgsler som rollen `authenticated` med RLS ([query_benchmark.py](../tests/performance/query_benchmark.py)) og gemmer query plans for forespørgsler over 5 ms.
3. Bygger standardbranchen (før) og denne branch (efter) som produktionsbuilds (`next build`/`next start`).
4. Sætter en latensproxy ([latency_proxy.py](../tests/performance/latency_proxy.py)) mellem Next.js-serveren og Supabase og tæller Supabase-kald pr. navigation. To scenarier:
   - **dub1**: 1 ms hver vej. Svarer til Vercel-funktioner i Dublin tæt på Supabase i eu-west-1.
   - **iad1**: 38 ms hver vej (ca. 76 ms pr. rundtur). Svarer til Vercels standardregion i Washington D.C. og Supabase i Dublin.
5. Klikker med Chromium gennem sidebaren og sagens faner ([navigation.py](../tests/performance/navigation.py)) og måler:
   - **feedback**: tid fra klik til første ændring i DOM (pending-indikator, skeleton eller nyt indhold),
   - **klar**: tid til URL, overskrift og sideindhold er på plads,
   - **første besøg**: siden genindlæses helt før hvert klik, så klientens router-cache er tom (3 runder × 11 menuskift),
   - **gentaget besøg**: menuskiftene klikkes i ring, så hver side genbesøges inden for få sekunder (5 runder efter en opvarmningsrunde),
   - fuld sideindlæsning (TTFB) for `/`, sagens dokumentfane og `/moeder`.

Alle målinger kører på samme runner, men tallene varierer mellem kørsler. Eksempelvis lå førværdien for dub1, første besøg, på 218 ms i én kørsel og 304 ms i en anden. Forskelle under ca. 50 ms på enkelte menuskift er inden for støjen.

## Analyse af udgangspunktet

| Fund | Konsekvens |
|---|---|
| `proxy.ts` og `lib/server.ts` kaldte hver især `auth.getUser()` | To netværkskald til Supabase Auth pr. sidevisning, før data overhovedet blev hentet |
| Ingen `vercel.json` med region | Vercel-funktioner kører som udgangspunkt i iad1 (Washington D.C.), mens Supabase ligger i Dublin. Hver rundtur koster da ca. 76 ms ekstra |
| Layoutet og siderne hentede `monitor_my_cases` hver for sig | Samme forespørgsel to gange pr. sidevisning |
| `documents.byIds` hentede tekstsøgningens dokumenter i sekventielle bidder | Sagens dokumentfane og søgning ventede på én rundtur pr. bid |
| Ingen visuel feedback ved klik | Brugeren så intet, før hele serverrenderingen var færdig: 290–630 ms i målingerne |
| `export const dynamic = "force-dynamic"` i layoutet | Ingen delt cache af sider, hvilket er korrekt for private data. Uden `staleTimes` blev også netop besøgte sider hentet igen ved hvert klik |

Klient-JavaScript var ikke en flaskehals: 31 filer, 412 KB gzip, uændret af denne fase.

## Gennemførte ændringer

- **Lokal sessionsverifikation.** `proxy.ts` og `lib/server.ts` bruger `auth.getClaims()`, som Supabase anbefaler til serverkode. Med asymmetriske signeringsnøgler verificeres JWT'ens signatur lokalt mod projektets JWKS, som hentes én gang og caches i processen. `session()` er pakket i Reacts `cache()`, så hver anmodning verificerer én gang i proxyen og én gang i serverkomponenterne.
- **Færre og parallelle databasekald.** `lib/data.ts` deler `myCases()` mellem layout og side pr. anmodning. Layout, overblik, sagsliste og indstillinger henter uafhængige data med `Promise.all`. `documents.byIds` henter bidder á 30 id'er med højst 6 samtidige kald og bevarer rækkefølgen.
- **Øjeblikkelig feedback.** `components/link-pending.tsx` bruger `useLinkStatus()` fra `next/link` og viser en lille roterende indikator i det klikkede menupunkt eller den klikkede fane, så længe navigationen står på. Sidebaren og navigationen ligger i det delte layout og gengives ikke på ny ved menuskift.
- **Router-cache pr. fane.** `next.config.ts` sætter `experimental.staleTimes.dynamic = 30`. Klienten genbruger en netop besøgt side i op til 30 sekunder. Cachen ligger kun i browserfanens hukommelse og deles aldrig mellem brugere. Alle serverhandlinger, der ændrer data, kalder `revalidatePath`, og login og logout kalder `revalidatePath("/", "layout")`. Det tømmer cachen.
- **Serverregion.** `web/vercel.json` placerer funktionerne i `dub1` (Dublin), samme region som Supabase-projektet.

### Afprøvet og fravalgt

- **`loading.tsx`, Suspense og skeleton-komponenter (variant A).** De blev implementeret og målt. Skeletonet gav feedback inden for 2 ms. Men React 19.3 holder et vist fallback i mindst 300 ms, før indholdet afsløres (`globalMostRecentFallbackTime + 300` i react-dom). I dub1 blev første besøg derfor langsommere: median klar 218 → 337 ms. I iad1 gav varianten en forbedring (418 → 332 ms), men mindre end variant B. Pending-indikatoren i linket giver samme øjeblikkelige feedback uden den kunstige forsinkelse, så `loading.tsx`, skeletonet og Suspense-grænserne i sagens faner er fjernet igen. Kravet er dermed afprøvet, men ikke beholdt, fordi målingerne talte imod det.
- **Indeks på mødedokumenter.** En migration med et ekstra indeks blev afprøvet. Den lokale langsomhed (32–44 ms) skyldtes manglende planlægningsstatistik efter bulkimport. Efter `ANALYZE` tog forespørgslen 2–5 ms uden indeks, og i CI med PostgreSQL 17 gav indekset ingen målbar effekt. Migrationen er fjernet. Der er ingen nye migrationer i denne fase.
- **`force-dynamic` bevares.** Alle sider viser private data pr. bruger. Statisk rendering eller `unstable_cache` på tværs af anmodninger ville kunne dele data mellem brugere og er bevidst ikke brugt.

## Resultater

Endelig variant (variant B), CI-kørsel 46648002374 på commit 4309124. Alle seks workflows var grønne.

### Samlet, median og 90-percentil (ms)

| Scenarie | Mål | Klar før | Klar efter | Feedback før | Feedback efter |
|---|---|---|---|---|---|
| dub1 | Første besøg, median | 303,6 | **251,1** | 301,7 | **5,5** |
| dub1 | Første besøg, p90 | 458,0 | 349,4 | 455,2 | 7,2 |
| dub1 | Gentaget besøg, median | 292,4 | **44,5** | 288,8 | **2,7** |
| dub1 | Gentaget besøg, p90 | 392,2 | 76,7 | 389,1 | 3,6 |
| iad1 | Første besøg, median | 611,5 | **260,1** | 600,1 | **3,4** |
| iad1 | Første besøg, p90 | 797,4 | 410,7 | 793,9 | 5,0 |
| iad1 | Gentaget besøg, median | 632,0 | **35,3** | 628,8 | **2,2** |
| iad1 | Gentaget besøg, p90 | 882,5 | 175,1 | 878,2 | 2,9 |

"Før" i iad1 svarer til den hidtidige opsætning uden regionsvalg. "Efter" i dub1 svarer til den nye opsætning med `vercel.json`. Sammenlignes de to, falder median klar ved første besøg fra 611,5 til 251,1 ms. Median feedback falder fra 600 til 5,5 ms.

### Første besøg pr. menuskift (ms og Supabase-kald)

| Menuskift | dub1 før | dub1 efter | iad1 før | iad1 efter | Kald før → efter |
|---|---|---|---|---|---|
| Alle møder | 255,4 | 289,2 | 615,6 | 266,1 | 5 → 3 |
| Søgning | 237,3 | 212,5 | 550,6 | 154,1 | 4 → 2 |
| Seneste ændringer | 214,1 | 168,9 | 467,6 | 165,4 | 3 → 1 |
| Mine sager | 287,4 | 222,0 | 547,3 | 210,0 | 3 → 1 |
| Tilføj sag | 222,5 | 247,7 | 523,8 | 188,0 | 4 → 2 |
| Indstillinger | 362,8 | 321,0 | 698,1 | 260,1 | 6 → 4 |
| Sag (toldreform) | 238,2 | 182,6 | 513,0 | 176,0 | 3–4 → 1 |
| Fane Dokumenter | 334,7 | 396,0 | 1088,3 | 437,3 | 9 → 7 |
| Fane Møder | 303,6 | 291,2 | 722,4 | 410,7 | 6 → 4 |
| Fane Datakilder | 335,3 | 263,3 | 673,6 | 343,7 | 7 → 5 |
| Overblik | 273,6 | 257,3 | 718,9 | 331,9 | 10 → 8 |

Hver navigation bruger to Supabase-kald færre (de to `getUser()`-kald). Feedback ved klik lå efter ændringen på 2–7 ms for alle menuskift. Tre menuskift i dub1 (Alle møder, Tilføj sag, Fane Dokumenter) var 25–60 ms langsommere end før i denne kørsel. Det er af samme størrelse som støjen mellem kørsler, og alle tre var hurtigere end før i iad1.

### Fuld sideindlæsning, TTFB (ms)

| Side | dub1 før | dub1 efter | iad1 før | iad1 efter |
|---|---|---|---|---|
| `/` | 547,7 | 218,8 | 785,5 | 535,6 |
| Sagens dokumentfane | 1306,9 | 238,6 | 1756,6 | 757,6 |
| `/moeder` | 678,5 | 213,9 | 1329,9 | 571,6 |

### Variant A til sammenligning

CI-kørsel 46645331888 med `loading.tsx` og Suspense (fravalgt):

| Scenarie | Mål | Klar før | Klar efter | Feedback efter |
|---|---|---|---|---|
| dub1 | Første besøg, median | 218,4 | 337,0 | 1,5 |
| dub1 | Gentaget besøg, median | 203,4 | 13,1 | – |
| iad1 | Første besøg, median | 417,9 | 332,3 | 1,5 |
| iad1 | Gentaget besøg, median | 414,9 | 11,2 | – |

### Klient-JavaScript

| | Filer | Byte | Byte gzip |
|---|---|---|---|
| Før | 31 | 1.354.795 | 412.336 |
| Efter | 31 | 1.355.915 | 412.643 |

### Databaseforespørgsler

Median af 7 kørsler som `authenticated` med RLS, PostgreSQL 17 i CI. Brugeren følger tre sager, og sagsspecifikke forespørgsler bruger toldreformen (2023/0156(COD)):

| Forespørgsel | Median (ms) | Rækker |
|---|---|---|
| documents.meeting_links | 23,95 | 101 |
| search.rpc | 15,9 | 1 |
| changes.page | 7,41 | 4 |
| overview.access_changes | 5,86 | 0 |
| overview.my_cases | 4,09 | 3 |
| Øvrige 16 forespørgsler | 0,1–2,5 | |

## Målsætninger

| Mål | Resultat |
|---|---|
| Synlig feedback ved klik inden for 100 ms | Opfyldt: median 2–6 ms, p90 under 8 ms i begge scenarier |
| Menuskift under 300–500 ms ved varm navigation | Opfyldt: genbesøg median 35–45 ms. Første besøg median 251–260 ms, p90 349–411 ms |
| Ingen mærkbar fastfrysning | Klikket giver straks en indikator, og den gamle side forbliver brugbar, mens den nye hentes. Lange opgaver i browserens hovedtråd er ikke målt særskilt |
| Bevar designet | Kun en lille indikator i det aktive menupunkt eller den aktive fane er tilføjet |

## Sikkerhed

- RLS-politikker, roller og migrationer er uændrede. Alle databasekald sker fortsat med brugerens egen JWT.
- `getClaims()` verificerer JWT'ens signatur og udløb. En tilbagekaldt session forbliver gyldig, til adgangstokenet udløber (som standard en time). Det er Supabases accepterede kompromis, og databasen validerer den samme JWT ved hvert kald.
- Hvis projektet stadig bruger den ældre symmetriske HS256-nøgle, falder `getClaims()` automatisk tilbage til et netværkskald til Auth. Det er lige så sikkert, men taber en del af gevinsten.
- Der er ingen delt servercache. Router-cachen ligger i den enkelte browserfane og tømmes ved login, logout og ændringer. Fase 3-browsertesten har fået en ny kontrol (`router_cache_isolation`): en bruger logger ud, og en anden bruger logger ind i samme fane uden at se den første brugers sager.
- Ingen administratornøgle i webapplikationen. Måleren bruger den lokale stak's service role-nøgle kun i CI til at oprette en midlertidig testbruger, og nøglen maskeres i loggen.
- Dokumentindsamlingen, fase 1B, mailudsendelsen og produktionsdatabasen er ikke ændret.

## Resterende flaskehalse

1. **`documents.meeting_links` (ca. 20–35 ms).** Viewet `public.monitor_meeting_documents` joiner `monitor_versions` pr. mødekant. Planen viser en nested loop med 10.403 gennemløb og 10.302 frafiltrerede rækker for 101 resultatrækker. Tiden vokser omtrent kvadratisk med antallet af møder og versioner pr. sag. Det er den største enkeltpost i dokumentfanen. En senere løsning kan være at joine på `version_id` før filteret i viewet. Det kræver en migration og er ikke gennemført, fordi tiden endnu er lille i forhold til netværket.
2. **Tekstsøgning (`search.rpc`, ca. 12–18 ms).** Acceptabelt nu, men værd at følge, når antallet af sager vokser.
3. **Sagens dokumentfane** bruger stadig 7 Supabase-kald. I iad1 tager første besøg derfor ca. 440 ms, i dub1 under 400 ms.
4. **Første besøg kan ikke prefetches billigt.** Dynamiske sider prefetches kun delvist i Next.js 16, og uden `loading.tsx` henter klienten først data efter klikket. Feedback er øjeblikkelig, men indholdet kræver en fuld serverrendering.
5. **Målingerne er lokale.** Produktion har TLS, Vercels kolde starter og Supabases pooler. Kolde starter af funktioner er ikke målt og kan give enkelte langsomme første klik efter inaktivitet.

## Opfølgning for ejeren

Ingen af punkterne kræver en databasemigration.

1. **Vercel-region.** Efter merge og deploy: Vercel → projektet → *Settings → Functions → Function Region* skal vise `Dublin, Ireland (dub1)`. `vercel.json` sætter regionen ved næste deploy. En region valgt i dashboardet kan stå i konflikt med den, og så skal den rettes til dub1.
2. **Supabase JWT-nøgler.** Supabase → projektet → *Settings → JWT Keys* skal vise en aktiv asymmetrisk nøgle (ECC P-256 eller RSA). Viser den kun "Legacy JWT secret", virker appen stadig, men sessionsverifikationen sker via netværket. Skift af nøgletype er en produktionsændring og bør kun ske efter Supabases vejledning om nøglerotation.
3. **Kontrol efter deploy.** Klik gennem menuen i produktion. Indikatoren skal vises straks, og et menuskift skal tage under ca. et halvt sekund.

## Genskab målingen

Workflowen kører automatisk ved pull requests og kan startes manuelt under **Actions → Fase 6A – navigationsmåling → Run workflow**. Rapporten vises i jobbets oversigt, og rå målinger, databasetider og query plans gemmes i artefaktet `phase-6a-measurements` i 30 dage.

## Opfølgning i fase 6A.1

Den nye belastningsmåling følger SQL-planer, navigation og overførte bytes på en tung syntetisk sag. Roadmap, migrationsrækkefølge og rollback fremgår af [fase 6A.1-rapporten](phase-6a-1-report.md).
