# Fra SQLite til Supabase/PostgreSQL

Forslag til fase 2. Måleperiodens SQLite-fil er grundlaget for en prøvemigration. Forslaget omfatter metadata og søgbar tekst fra offentliggjorte udgaver. PDF-binærdata indgår aldrig i databasen.

## Nøgler og relationer

Brug interne primærnøgler og bevar de officielle identifikatorer som unikke forretningsnøgler. Tidspunkter for observationer får typen `timestamptz`. Kildens dato, oprindelige tidszone og rå datoværdi har egne felter. En manglende kildedato forbliver tom.

| Tabel | Identitet og indhold |
|---|---|
| legislative_case, case_identifier | Unik normaliseret procedure med år, løbenummer og proceduretype. CELEX, COM og eksterne dossier-URI’er ligger som typede identifikatorer med kildebelæg. |
| document, document_version | Grundnøgle på institution, serie, nummer og år. En version har dokument-id og en ordnet sekvens af versionselementer. Unik på dokument-id og kanonisk version. INIT, REV 1 ADD 2, ADD 2 REV 1, COR 1 og EXT 1 bevarer deres egen betydning. En eksplicit afledt version kan pege på sin forgænger. Versionsrækkefølgen alene beviser ingen forældrerelation. |
| edition, release_file | Unik sprogudgave på version og BCP 47-sprogkode. En udgave kan have flere daterede udgivelser og komponenter. Gem udgivelsesform (hel eller offentlig del), kilde-URL, manifestation, delnummer, checksum, publiceringsbelæg, gyldighedsperiode, antal byte og indeksstatus. En officiel PDF og dens PDF/A-repræsentation kan være alternative gengivelser. |
| text_page | Primærnøgle på fil-id og fysisk sidetal med `page_no > 0`. Side 1 i DOC_2 bevares som side 1 i denne fil. Tekst, sprog og version kan altid føres tilbage til den præcise kilde. En tom side kan registreres som behandlet. |
| meeting, meeting_identifier, event | Mødedato, organ, eventuelt mødenummer, aflysning og kilde-id’er. En procedurehændelse kan eksistere uden et møde. Bevar en særskilt identitet for en dokumenteret mødehændelse, så et senere officielt mødenummer kan tilføjes med belæg. |
| case_document, case_meeting, event_document, meeting_document | Brotabeller med unikke endepunkter og fremmednøgler. Dokumenter kan høre til nul eller flere møder og flere sager. Et dokument i én sag skal kunne indlæses uden en møderække. Gem automatisk vurdering, aktuelt udfald og henvisninger til belæg. |
| relation_review | Append-only beslutning om en typet relation med beslutning, bruger, tidspunkt og begrundelse. Beslutninger kan godkende, afvise eller genåbne. Relationstabellerne kan få et fælles relation-id med fremmednøgle, så belæg og anmeldelser har referentiel integritet. |
| source, collection_run, source_observation, relation_evidence | Kørsel, kilde, URL, locator, faktisk observationstid, eventuel kildeoplyst dato, HTTP-status, digest, parseudfald og strukturerede belæg. Adskil manuelt indfanget HTML fra automatisk observeret materiale med `acquisition_method`. |
| access_observation, access_current | Append-only erklæringer på version eller sprogudgave. En CHECK-regel kræver præcis ét mål. Gem adgang, kildeautoritet, tidspunkt og henvisning til en eventuel publiceret hel- eller deludgave. Den afledte aktuelle status henviser til den afgørende observation. Separate PDF-forsøg registrerer tekniske fejl. |
| change_event | Hændelsestype, entitet, før/efter, observation og kørsel. En unik idempotensnøgle forhindrer dobbelt hændelse ved genkørsel. |
| feed_snapshot, feed_member | Snapshot-id, feed, måletid, postantal og integritetsstatus. Medlemmer har position, GUID, versions-id eller rå titel, oplyst dato og adgangssignal. Unik på snapshot-id og position. Dublerede eller tomme GUID’er kan dermed stadig dokumenteres. |
| watch_setting | Ejer eller arbejdsgruppe, sag, sprog, relevante organer, hændelsestyper, aktivperiode og tidszone. Indstillinger bruges først til udsendelse ved en senere beslutning. |

## Søgning og indekser

Brug en sprogafhængig `tsvector` på hver tekstside. Følgende eksempel forudsætter kolonnerne `language_code`, `body` og `release_file_id`. Validér sproget mod den tilknyttede udgave ved import, eksempelvis med en sammensat fremmednøgle. SQL’en er et designudkast.

```sql
ALTER TABLE text_page ADD COLUMN search_vector tsvector
GENERATED ALWAYS AS (
    CASE language_code
      WHEN 'da' THEN to_tsvector('pg_catalog.danish'::regconfig, coalesce(body, ''))
      WHEN 'en' THEN to_tsvector('pg_catalog.english'::regconfig, coalesce(body, ''))
      ELSE to_tsvector('pg_catalog.simple'::regconfig, coalesce(body, ''))
    END
) STORED;

CREATE INDEX page_da_fts ON text_page USING gin (search_vector) WHERE language_code = 'da';
CREATE INDEX page_en_fts ON text_page USING gin (search_vector) WHERE language_code = 'en';
```

Søg med `websearch_to_tsquery('pg_catalog.danish', $1)` eller den engelske konfiguration. Sæt det tilsvarende sprogfilter i hver gren. Kombinér de to grene med `UNION ALL` ved tosproget søgning. Afgræns til den valgte sag gennem case_document og til aktuelle publicerede filer gennem en autoriseret visning. Træfferen returnerer versions-id, sprog, komponent, sidetal og et kort uddrag. Titler og øvrige metadata har en særskilt søgevektor, så et metadatafund kan vises uden adgang til filtekst.

Supplér GIN med B-tree på begge retninger af hver brotabel, på mødeorgan og dato, på ændringer efter sag og tidspunkt og på adgangsobservationer efter mål og faldende observationstid. Brug `(feed_id, observed_at DESC)` til vinduerne og `(feed_id, guid, observed_at)` til første og seneste registrering. En delvis køindeks på næste forsøg for afventende eller fejlramte PDF-filer understøtter begrænsede batches. Flere arbejdere kan reservere rækker med `FOR UPDATE SKIP LOCKED`, afslutte deres transaktion før netkaldet og kontrollere udgivelsens identitet og adgang igen ved skrivning.

## Overførsel og kontrol

1. Tag en konsistent SQLite-backup, gem måletid og digest, og kontrollér `PRAGMA integrity_check`. Registrér antal sager, unikke grunddokumenter, versioner, sprogudgaver, fildele, sider, relationer, snapshots og GUID’er pr. feed.
2. Importér rå nøgler og belæg til staging med kilde-id og oprindeligt observationstidspunkt. Bevar de kendte historiske begrænsninger i gamle fase 1-data. En senere import kan ikke genskabe en overskrevet observation.
3. Normalisér først sager og dokumenter, dernæst udgaver, fildele, møder og relationer. Bevar versionssekvens, dokumenter uden møde og sager, der deler en version. Sæt små transaktioner og unikke nøgler på hver etape, så en afbrydelse kan genoptages.
4. Genafled adgang og effektive relationer fra belæg og manuelle afgørelser. Importér kun tekst til den præcist identificerede og stadig publicerede fil. Begræns adgang til kildelog og databasebackup. Brug Supabase RLS til brugerens egne overvågninger og reviews. Lad søgning bruge en visning, som kontrollerer den aktuelle filadgang. Ved tilbagetrækning fjernes tekst og søgevektor i samme transaktion.
5. Sammenlign pr. sag og pr. feed med SQLite, herunder nulrelationer, deludgaver og første/seneste observation. Afprøv danske og engelske ord, sidetal, DOC_2 og versioner med REV/ADD/COR. Forskelle i stemming mellem FTS5 og PostgreSQL kræver en dokumenteret stikprøve. Mål søgeplaner og lagerforbrug på den faktiske prøve.
6. Kør parallel læsekontrol af en hel målecyklus, og aftal først derefter omskiftning. Den eksisterende SQLite-måling er tilbagerulningspunktet. Ingen Supabase-ressource er oprettet i fase 1B.
