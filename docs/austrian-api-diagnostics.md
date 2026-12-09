# Diagnose af adgang til Østrigs EU-database, 7. december 2026

**Kort fortalt.** Forbindelsesfejlen fra [produktionskørsel 47788094253](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/47788094253) kunne ikke genskabes. En time senere nåede samme runner-image, Python-version og HTTP-klient `www.parlament.gv.at` uden problemer over IPv4. robots.txt, en metadataside og et WFP_030-opslag svarede alle med HTTP 200 og forventet indhold. Diagnosen viser også, at fejlteksten `[Errno 101] Network is unreachable` i produktionen kom fra IPv6-forsøget, som er det sidste i rækkefølgen. Den skjulte altså, at forbindelsen over IPv4 var fejlet først. Årsagen til IPv4-fejlen kan ikke afgøres ud fra de data, vi har. En midlertidig blokering er ikke udelukket.

[Workflow](../.github/workflows/at-diagnostics.yml) · [Script](../scripts/diagnostics/at_access.py) · [Diagnosekørsel 47802295478](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/47802295478)

## Dokumenterede resultater

### Produktionskørslen kl. 09.15–09.55 UTC

Kilde: jobbets log og rapporten i kørslens summary (se også [data-sources.md](data-sources.md#produktionskørsel-47788094253-7-december-2026)).

- robots.txt blev læst. Ellers ville adapteren have stoppet med »robots.txt kunne ikke læses«, og det står ikke i rapporten.
- Derefter fejlede 54 forespørgsler uden HTTP-svar. 53 af dem fik `[Errno 101] Network is unreachable`, og 1 fik `[Errno 104] Connection reset by peer`.
- Målingen tog cirka 1.680 s mere end kørslen 6. december. Det svarer til cirka 31 s pr. forespørgsel: to forsøg i klienten med 16 s timeout hver og 1,5 s pause imellem.

### Diagnosekørslen kl. 10.39 UTC

Runner-imaget var ubuntu-24.04, version 20261129.29.1, med Python 3.12.16. Det er præcis samme image og Python-version som i produktionskørslen. Der var ingen proxy, ingen secrets og intet environment. Kørslen sendte 3 HTTP-forespørgsler med mindst 4 s mellemrum.

| Trin | Resultat | Tid |
|---|---|---|
| DNS | `161.110.12.57` (IPv4) og `2a0a:f500:0:12::57` (IPv6). Systemet sorterer IPv4 først | 5,164 s for det første opslag |
| Lokal rute | IPv4: ja. IPv6: `[Errno 101] Network is unreachable`. Runneren har 0 globale IPv6-adresser | – |
| TCP 443 | IPv4: forbundet. IPv6: fejlede med `[Errno 101]` med det samme | 0,157 s / 0,0 s |
| TLS | IPv4: TLSv1.3 | 0,173 s (0,332 s med TCP) |
| GET robots.txt | HTTP 200, `text/plain`, 11.475 byte, `Server: nginx` | i alt 0,507 s |
| GET `/gegenstand/XXVIII/EU/95971?json=TRUE` (tilladt af robots.txt) | HTTP 200, `application/json`, 20.756 byte. Adapterens parser (`item`) accepterede siden som metadataside | i alt 0,686 s |
| POST WFP_030, `BASE_QUERY` + `JAMO 2026` + `SUCH "public contracts and concessions"` (søgegrundlag fra fase 6D) | HTTP 200, `application/json`, 38.085 byte. Adapterens parser (`rows`) accepterede kolonnelayoutet | i alt 5,98 s |

Der kom ingen HTTP 401/403/429, ingen `Retry-After`, ingen browserkontrol og ingen CAPTCHA-markører. Den eneste begrænsningsrelaterede header var `Set-Cookie` med et cookienavn på 32 hextegn ved metadatasiden og `JSESSIONID` ved søgningen. Værdierne er ikke registreret.

### Python vælger hvilken fejl der rapporteres

`socket.create_connection` prøver alle adresser fra DNS i rækkefølge. Fra Python 3.11 rejser den kun **den sidste** fejl (`exceptions.clear()  # raise only the last error`). Diagnosen har bekræftet det i runnerens Python 3.12.16. Rækkefølgen er IPv4 og så IPv6, og IPv6-forsøget fejler med det samme på runneren. Derfor betyder `[Errno 101]` i produktionen, at **IPv4-forsøget fejlede først**, og at fejlteksten derefter kom fra IPv6.

Én undtagelse: `[Errno 104] Connection reset by peer` opstår ikke under `create_connection`. I det ene tilfælde blev der altså oprettet en TCP-forbindelse over IPv4, og den blev nulstillet bagefter, under TLS eller HTTP.

Bemærk: Rapporten fra 7. december i `data-sources.md` sagde først, at Python rejser den første fejl. Det er rettet sammen med denne diagnose.

### Kontrol fra udviklingsmiljøet

Kontrollen kunne ikke gennemføres. Udviklingsmiljøet har ingen direkte DNS-opslag (`[Errno -2] Name or service not known`), og udgående trafik går kun gennem en proxy. Opgaven forbyder proxyer, så scriptet sendte ingen HTTP-forespørgsler. Ingen anden klient eller User-Agent er brugt som erstatning.

## Sandsynlige forklaringer (ikke påvist)

- **IPv4-forsøgene ventede sandsynligvis til timeout.** Tidsforbruget på cirka 31 s pr. forespørgsel passer med to forsøg på hver 16 s. IPv6-fejlen kommer med det samme og forklarer ikke ventetiden. Hvor lang tid hvert forsøg tog, blev ikke logget i produktionen.
- **Hverken et permanent IP-filter mod GitHub-runnere eller en fejl i runnerens netværk er sandsynligt.** Samme image nåede serveren kl. 10.39. Produktionskørslen dagen før ([47656672753](https://github.com/tborupc-netizen/EU-Legislative-Monitor/actions/runs/47656672753)) havde ingen fejl fra databasen. Runnere får skiftende adresser i Azure, så en blokering af enkelte adresser eller adresseområder på et bestemt tidspunkt kan ikke udelukkes.
- **Afbrudt TCP plus én nulstillet forbindelse passer bedst med et midlertidigt problem ved serveren eller den udstyr, der står foran den.** Det kan være overbelastning, vedligeholdelse eller en kortvarig filtrering. robots.txt svarede i begyndelsen af produktionskørslens Østrig-trin, og alle de efterfølgende forsøg fejlede. Det mønster kan både skyldes et udfald, der begyndte under kørslen, og en hastighedsbaseret beskyttelse. Ud fra disse data kan det ikke afgøres. Der er ikke fundet nogen offentlig meddelelse om et udfald på parlament.gv.at den 7. december.
- **Routing hos GitHub eller Azure kan ikke udelukkes.** Det kan heller ikke påvises, fordi der ikke findes målinger fra et andet netværk på samme tidspunkt.

## Konsekvenser

- Circuit breakeren fra #27 tæller fejl uden HTTP-svar uanset hvilken fejltekst, der rapporteres, så den virker også i denne situation.
- Hvis produktionen skal kunne skelne bedre næste gang, kan klienten logge varigheden og fejlen for hvert adresseforsøg. Det er ikke en del af denne ændring.
- Kør workflowet igen, hvis Østrig-trinnet fejler igen. Kør det helst inden for samme time, så resultatet kan sammenlignes med den fejlende kørsel.

## Sådan bruges workflowet

**Actions → Diagnose – Østrigs EU-database → Run workflow** (kun manuelt). Resultatet står i jobbets summary og i artefaktet `at-diagnostics-<run>` (JSON med alle målinger).

Grænser i scriptet: højst 5 HTTP-forespørgsler (normalt 3), mindst 4 s mellem dem, ingen gentagelser, stop ved HTTP 401/403/407/429, `Retry-After` eller browserkontrol. Metadatasiden og søgningen sendes kun, hvis robots.txt tillader dem. Der bruges ingen proxy. Workflowet bruger ingen secrets, intet environment og ingen database. Forespørgslerne dannes af produktionens egen klient (`scripts/monitor/http.py`) med samme headers, User-Agent, timeout og redirect-regler. Den eneste forskel er, at klientens ene automatiske gentagelse er slået fra.
