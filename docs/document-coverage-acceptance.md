# Accepttest – dokumentdækning (fase 6E/7A)

Accepttesten måler, hvor mange af de dokumenter, der vides at høre til fem kontrolsager, appen faktisk finder, og hvor sikkert den knytter dem til sagen. Den sammenligner tre niveauer på samme frosne datagrundlag. Vækst i antal fundne dokumenter er ikke dækning; dækning måles kun mod uafhængige, daterede referencelister. [Hovedrapport](phase-6e-report.md) · [Møder](meeting-consolidation-acceptance.md) · [Kildeobservationer](data-sources.md) · [Måleværktøj](../scripts/monitor/acceptance.py)

PENDING_SUMMARY

## 1. Kontrolsager

| Sag | Kort navn | Status | Hvorfor valgt |
|---|---|---|---|
| 2026/0265(COD), COM(2026) 590 | Udbud | Aktiv, i arbejdsgruppen | Eksisterende kontrolsag (hovedsag) |
| 2021/0106(COD), COM(2021) 206 | AI-forordningen | Vedtaget 2024 | Eksisterende kontrolsag med lang historik og mange WK-dokumenter |
| 2023/0156(COD), COM(2023) 258 | Toldreform | Aktiv, trilog | Eksisterende kontrolsag |
| 2025/0555(COD) | Den Europæiske Konkurrenceevnefond (ECF) | Aktiv, Ad hoc-gruppen om den flerårige finansielle ramme | Ny aktiv sag uden kendt CELEX/COM i kilderne |
| 2022/0047(COD), COM(2022) 68 | Dataforordningen (Data Act) | Vedtaget 2023 (afsluttet) | Ny ældre sag; Rådets telekomlister giver en uafhængig reference |

De to nye sager blev tilføjet gennem den almindelige brugerflade-funktion (`monitor_follow_or_request` som en almindelig bruger), gik gennem anmodningskøen (»afventer« → »indsamler«) og blev indsamlet uden nogen sagsspecifik kode, søgeord eller dokumentnumre.

## 2. Metode

**Samme datagrundlag.** Alle tre niveauer måles på det samme frosne grundlag:

| Niveau | Hvad |
|---|---|
| Produktion | Det frosne produktionscheckpoint fra 1. december 2026 kl. 11.28 UTC (workflowkørsel 46636730163). De to nye sager findes ikke her. |
| Fase 6C+6D | Det frosne checkpoint + fase 6D's Østrig-adapter (hentet fra `main` før fasen, commit `d22bdd2`) med samme cachede svar fra Østrigs EU-database + fase 6C's RSS-matchning på samme RSS-snapshot (43 feeds, 2. december kl. 12.37 UTC). |
| Fase 6E | Det frosne checkpoint gendannet i en lokal Supabase-database og kørt gennem den almindelige produktionskørsel (`scripts.backend.production.run`) med 6E-koden, til historikken var afsluttet og WK-listerne for sagernes arbejdsgrupper var læst. Svarene fra Østrigs EU-database kom fra samme cache som niveau 2; nye forespørgsler blev hentet live og lagt i cachen. |

**Referencelister.** Referencerne blev fastlåst, før 6E-resultatet blev målt, og er uafhængige af 6E's beslutningsregler:

| Liste | Fastlåst | Indhold |
|---|---|---|
| [`phase-6e-references.json`](data/phase-6e-references.json) | 2. december 2026 kl. 12.40 UTC | Rådets officielle WK-lister for telekom- og toldgrupperne, gennemgået med en angivet regel (rækkens egen celle nævner akten ved officiel korttitel; »Trade and Technology Council« udelukkes), Legislative Observatory, tidligere daterede fund (registeret 29. november, Rådets mødeside, EU Law Tracker, CELLAR fase 1B) og opgavens regressionsdokumenter |
| [`phase-6e-cited-references.json`](data/phase-6e-cited-references.json) | Efter 6E-kørslen | Rådsdokumenter citeret i den offentlige tekst af dokumenter, der var *bekræftet allerede i produktionscheckpointet*. Teksten blev udtrukket under 6E-kørslen (produktionscheckpointet havde kun forslagenes tekst). Citater er ikke relevansvurderet og rapporteres for sig. |

**Afhængighed.** WK-listerne er både referencekilde og (i fase 6E) indsamlingskilde. Kun gennemgangsreglen er uafhængig. Genfinding rapporteres derfor særskilt for referencer fra WK-lister og fra andre kilder.

**Genfinding (recall).** For hver reference: findes grunddokumentet, findes den eksakte version (når referencen har en version), og med hvilken sikkerhedsgrad. Opgjort pr. sag, serie, sikkerhedsgrad og periode (før/efter oktober 2025; ifølge fase 6D får Østrigs EU-database først fra oktober 2025 den fulde strøm af WK-dokumenter, før da kun dem, et østrigsk ministerium videresendte).

**Præcision.** Et seedet, lagdelt udsnit (højst 25 pr. sag og sikkerhedsgrad) af dokumenter, som 6E fandt, men produktionen ikke havde, blev gennemgået manuelt ud fra titel, belæg og kilde. Derudover et udsnit af sider, som 6E vurderede irrelevante, og WK-listerækker, der nævner akten, men ikke blev knyttet til sagen. [Udsnit og vurdering](data/phase-6e-precision-review.json)

PENDING_RESULTS
