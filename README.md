# EU Legislative Monitor

Dansk prototype til at følge en EU-lovgivningssag gennem Rådet. Den lokale Python-CLI samler sager, dokumentversioner, sprog, møder og kildebelæg i SQLite. I prøven den 29. november 2026 gav udbudsforordningen 33 grunddokumenter med 51 versioner. Det afgrænsede registeropslag og den automatiske indsamling har forskellig dækning. [Fase 1-rapport](docs/phase-1-report.md) · [Datakilder](docs/data-sources.md)

## Installation og test

Kommandoerne køres i repoets rod på Linux med Python 3.11+, SQLite med FTS5 og Popplers `pdftotext` på PATH. På Debian og Ubuntu findes programmet i `poppler-utils`. Den eneste Python-afhængighed er lxml.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python poc/poc.py
```

## Prøv de officielle kilder

```sh
python -m scripts.monitor --db udbud.sqlite collect --xml
python -m scripts.monitor --db udbud.sqlite coverage
python -m scripts.monitor --db udbud.sqlite checks
python -m scripts.monitor --db ai.sqlite collect --case '2021/0106(COD)' --skip-feeds
```

`collect` bruger EU Law Tracker, CELLAR, EUR-Lex og de officielt udbudte RSS-feeds. `--xml` undersøger desuden identifikatorer i Law Trackers XML-træ. Brug `--case`, `--celex`, gentaget `--term` og `--body` til andre sager. Første søgeterm bør være sagens præcise titel, efterfølgende termer fungerer som supplerende søgeord. Udbudsforordningen og AI-forordningen har forudfyldte værdier.

Exitkode 0 betyder, at de valgte læsere gennemførte den afgrænsede kørsel. Exitkode 2 betyder, at der er brugbare delresultater eller registrerede kildeproblemer. `checks` viser den seneste kørsels konkrete URL'er, HTTP-status, svarformat, begrænsninger og fejl. Eksempelvis har EUR-Lex både leveret læsbart HTML med HTTP 200 og tomt HTML med HTTP 202.

## Prøv PDF og søgning fra et rent checkout

Følgende prøve læser de tidligere verificerede, offentlige links fra det lille JSON-udvalg og henter filerne igen. De udvalgte sprogudgaver omfatter dansk og engelsk ST 12969/2026 ADD 4 samt engelsk CM 4835/2026 REV 1 og REV 2. Hver træffer angiver version, sprog, uddrag og ved fuldtekst også sidetal. [Faktisk prøveudvalg](examples/phase-1.json)

```sh
python -m scripts.monitor --db pdf-demo.sqlite pdf-demo examples/phase-1.json
python -m scripts.monitor --db pdf-demo.sqlite search '"offentlige udbud"'
python -m scripts.monitor --db pdf-demo.sqlite search '"provisional agenda"'
python -m scripts.monitor --db pdf-demo.sqlite search 'procurement AND (public OR contracts) NOT fictional'
```

PDF-data går fra HTTPS til Poppler gennem hukommelsen. En midlertidig fil til udtrukket tekst lukkes efter behandling. Den lokale database beholder tekst pr. side, checksum og indeksstatus. Ved en registreret adgangsbegrænsning fjernes de berørte tekstsider fra indekset. Brug `--refresh-pdf` til at genkontrollere allerede indekserede links i en almindelig indsamling.

## Gentag register- og mødekontrollen

Rådets aktuelle crawlerregel spærrer generel automatisk HTML-hentning. `collect --council-html` kontrollerer reglen med projektets egen brugeragent. Register- og kalenderadapterne kan også læse daterede, lokalt gemte sider fra konkrete opslag. RSS og de øvrige kilder fungerer uafhængigt heraf. [Kildeoversigt og adgangsvilkår](docs/data-sources.md)

1. Kopiér [listen over de konkrete opslag](examples/council-lookups.json) til en lokal mappe uden for Git som `captures.json`.
2. Åbn de ønskede officielle URL'er i listen og gem den oprindelige HTML i samme mappe med det angivne filnavn. Opdatér `observed` til det faktiske tidspunkt med tidszone. Hver resultatside har sin egen URL. Listen angiver også de seks mødesider for udbudssagen.
3. Kør samme import to gange mod samme database. Den første import etablerer en baseline. Efterfølgende importer viser ændringer og beholder tidligere fund, når en kilde mangler.

```sh
python -m scripts.monitor --db udbud-kontrol.sqlite collect --xml \
  --captures /sti/til/captures.json --number 12969/26 --number 4835/26 \
  --pdf 'ST 12969/2026 ADD 4' --pdf 'CM 4835/2026 REV 1' --pdf 'CM 4835/2026 REV 2'
python -m scripts.monitor --db udbud-kontrol.sqlite coverage
python -m scripts.monitor --db udbud-kontrol.sqlite changes
python -m scripts.monitor --db udbud-kontrol.sqlite sample --document 'WK 18045/2026 ADD 1'
python -m scripts.monitor --db ai-kontrol.sqlite collect --case '2021/0106(COD)' \
  --captures /sti/til/captures.json --max-pages 1 --skip-feeds
```

En enkelt konkret mødeside kan vælges med `--meeting URL`. `--max-pages` begrænser hver registersøgning til 1–10 sider. En afkortet resultatliste fremgår som `partial`. Databasen og rå HTML-opslag hører til lokalt. [Produktkrav](SPECIFICATION.md) · [Oprindelig offlineprototype](poc/README.md)
