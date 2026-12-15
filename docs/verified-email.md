# I6.1 – Opslag af bekræftet adresse

`verified-email` kører i TrackEU's eksisterende Auth-projekt. Et betroet
serverjob kan sende `POST /functions/v1/verified-email` med præcis ét felt
`{"id":"<Auth-UUID>"}`. Svaret `200` indeholder kun `{"email":"…"}` for en
aktiv konto med en bekræftet nuværende adresse. En adresse, som afventer
bekræftelse, bliver ikke gjort til modtageradresse. Slettede, bannede, anonyme
og ubekræftede konti giver `404`. Manglende konfiguration eller fejl i Auth
giver et tomt fejlsvar. Svarene er private og kan ikke caches.

## Gateway og adgang

`verify_jwt = false` gælder kun denne funktion. Gatewayen videresender det
funktionsspecifikke token til handleren. Handleren kræver altid
`Authorization: Bearer <funktionsnøgle>` og `X-Caller-App: hvemsigereu` eller
`nexteu` før parsing og opslag. Der er en særskilt 256-bit nøgle pr. app.
Nøglen afgrænser kald til funktionen, og serverjobbet skal kun slå UUID'er op
for egne aktive abonnementer. Opslagsadgangen må kun ligge server-side.

Funktionen bruger Supabase Admin API's opslag på id med den internt
tilgængelige `SUPABASE_SERVICE_ROLE_KEY`. Supabase-nøglen bliver i Auth-miljøet.
Handleren har ét Admin-opslag pr. kald, en grænse på 128 bytes for input,
en deadline på 2,5 sekunder og en grænse på 40 autoriserede kald pr. app pr.
minut pr. varm instans. Grænsen er lokal for Edge-instansen. Ved skalering
kræver en global kvote en separat gatewaykontrol. Funktionen skriver ingen
loglinjer med adresse, UUID eller nøgler. Brug body til UUID, så det ikke
ligger i URL'en fra søsterappens kald.

## Før ejeren aktiverer

1. Gennemgå begge draft PR'er. Afprøv handleren med
   `node --test tests/web/verified-email.test.mjs` og syntetiske svar først.
   Produktionsadgang og deploy ligger uden for udviklingsopgaven.
2. Generér 32 tilfældige bytes som 64 små hextegn til HvemSigerEU
   (fx `openssl rand -hex 32` i et sikkert ejermiljø). Gem værdien som
   `VERIFIED_EMAIL_HVEMSIGEREU_KEY` i TrackEU's Auth-projekts Edge-secrets.
   Giv samme værdi til HvemSigerEU som servervariablen
   `PERSONAL_EMAIL_LOOKUP_KEY`. Hold NextEU's slot tomt indtil særskilt
   godkendelse. NextEU bruger senere `VERIFIED_EMAIL_NEXTEU_KEY` med en anden
   værdi. Gem nøgler via ejerens secret-håndtering.
3. Deploy kun funktionen `verified-email` til det verificerede projekt
   (`supabase functions deploy verified-email --no-verify-jwt` fra korrekt
   linket og godkendt miljø). Gennemgå at obligatorisk funktionsautentifikation
   stadig er aktiv. Validér afvisning uden korrekt nøgle og et opslag med
   syntetisk identitet i et isoleret projekt.
4. Anvend HvemSigerEU's additive migrationer før udrulning af websitet.
   Udrul med personlig udsendelse slået fra, og gennemgå HvemSigerEU's
   aktiveringsprøve, før ejeren slår cron-udsendelsen til. TrackEU kræver
   ingen databasemigration til denne funktion.

## Rotation og rollback

Flyt den gamle nøgle til samme slots `_PREVIOUS` og sæt den nye som primær.
Skift søsterappens servervariabel og genudrul den. Fjern den forrige nøgle
efter verificeret overgang. Ved nøglekompromis fjernes gammel adgang straks.

Ved rollback slår ejeren først personlig udsendelse fra i den kaldende app.
Fjern dens primære og tidligere nøgle for at lukke adgang. Når alle
kaldende apps er afkoblet, kan ejeren fjerne Edge-funktionen. De øvrige
Auth-funktioner og eksisterende konti bruger deres sædvanlige opsætning.
