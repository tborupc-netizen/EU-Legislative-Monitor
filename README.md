# EU Legislative Monitor

Privat værktøj til at overvåge lovgivningssager i EU-Rådet, dokumenter og møder. Projektet er i fase 1, og den automatiske adgang til flere datakilder er endnu ikke valideret. Der er ingen færdig webapp, database, deployment eller aktiv overvågning.

## Start
1. Opret et privat GitHub-repository `eu-legislative-monitor` med README, eller brug et eksisterende repo.
2. Læg indholdet af denne pakke i repoets rod og commit. `SPECIFICATION.md` er produktkrav, `AGENTS.md` instruktioner til Codex, `FIRST_TASK.md` første udviklingsopgave. `poc/` indeholder tidligere offline-prototype.
3. Forbind repoet med Codex, vælg et miljø med Python, og tillad begrænset netværksadgang til de offentlige kilder, der skal testes. Bed Codex følge FIRST_TASK.md og oprette en reviewbar PR.
4. Gennemgå fase 1-resultaterne før Next.js/shadcn/ui, Vercel, Supabase eller Resend oprettes.

Offline test: `python poc/poc.py`. Testen bruger syntetisk tekst og et lille udvalg tidligere identificerede metadata; den beviser ikke live-adgang. Se `poc/README.md` for den tidligere prototypes begrænsninger og browser-/PDF-test.

Officielle vejledninger: https://ui.shadcn.com/docs/installation/next og https://help.openai.com/en/articles/20001545-using-codex-cloud .
