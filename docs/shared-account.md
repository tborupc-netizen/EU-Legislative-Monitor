# Fælles konto for TrackEU, NextEU og HvemSigerEU

## Arkitektur

TrackEU's eksisterende Supabase Auth-projekt er identitetsudbyder. Den verificerede
`auth.users.id` (UUID) er kontoens id i alle tre apps. TrackEU bruger samme Auth-projekt
og database som før. Rækker med sager, mailindstillinger, historik og reviewerrettigheder
beholder deres nuværende referencer. Der er ingen databasemigration, brugerimport eller
sammenkædning på e-mail. NextEU og HvemSigerEU læser id og bekræftet e-mail fra Auth til
`/konto`. Der oprettes ingen brugerposter i deres faglige databaser.

De separate `vercel.app`-værter bruger host-only cookies med `HttpOnly`, `SameSite=Lax`
og `Secure` i produktionsbuilds. NextEU og HvemSigerEU bruger desuden stien `/konto`
for deres kontocookies. Et app-skift bruger almindelige links. Første besøg i hver app
kræver dens eget login, og almindelig logout afslutter den aktuelle session. En
vellykket nulstilling beder Auth om at tilbagekalde alle kontoens refresh-sessioner.
Allerede udstedte access tokens kan stadig være gyldige frem til deres udløbstid.

Browsere tillader ikke deling af cookies på tværs af projekter under Public Suffix
List-domænet `vercel.app`. Egentligt SSO vil kræve et fælles login-origin og et
understøttet redirect-baseret flow med sessioner pr. app. Separate sessioner er
første etape og kræver kun de tre apps og det eksisterende Supabase-projekt.
De tre servere skal behandles som betroede dele af samme kontosystem, da hver kan
håndtere den indloggede brugers legitimationsoplysninger og Auth-session. Et Auth-token
fra dette projekt kan give adgang til de TrackEU-rækker, brugerens RLS-regler tillader.

Administratorlogin og cron-nøgler i NextEU og HvemSigerEU er separate. TrackEU's
operatørrettighed afgøres fortsat af `monitor.web_reviewers` og `auth.uid()`.
Offentlige læseruter i søsterapps kontakter ikke Auth for almindeligt indhold.

## Invitation og gendannelse

Produktejeren inviterer brugeren fra Supabase Auth. Åben tilmelding forbliver slået fra.
Den inviterede åbner e-maillinket og vælger en adgangskode på TrackEU. Supabase validerer
engangslinket og bekræfter ejerskab af mailadressen. Konti kan også anmode om
nulstilling på `/konto/glemt` med samme svar for kendte og ukendte adresser. Supabase
håndterer verifikation, adgangskodepolitik og udsendelsesgrænser.

Det e-mailede TokenHash ligger i linkets fragment. Det fjernes fra adresselinjen ved
indlæsning og sendes kun til TrackEU i formularens POST. GET bruger ikke linket op.
Serveren indløser kun `invite` og `recovery` og gemmer ingen session i browseren
under indløsning. Brugeren logger ind bagefter. Hvis et indløst link ikke fører til
en gemt adgangskode, kan brugeren bede om et nyt nulstillingslink.

## Lokal prøve

Workflowet Fase 3 kører `tests/phase3/accounts.py` med en midlertidig Supabase-instans
og `ACCOUNT_EMAIL_LINKS_ENABLED=1` i webprocessen. Prøven genererer engangslinks via
Supabase Admin API med syntetiske adresser og uden SMTP. Ved lokal kørsel bruges
`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`,
`MONITOR_TEST_ADMIN_KEY` og `MONITOR_DATABASE_URL` fra den midlertidige instans.
Sæt også `PLAYWRIGHT_CHROMIUM_EXECUTABLE` ved brug af en allerede installeret Chromium.
Start evt. de to søsterapps med samme lokale Auth-indstillinger og brug forskellige
`*.localhost`-værter til at afprøve separate cookies.

```sh
python tests/phase3/accounts.py --base-url http://trackeu.localhost:3112 \
  --sister http://nexteu.localhost:3113 --sister http://hvemsigereu.localhost:3114
```

## Produktion efter produktejerens godkendelse

1. Kontrollér både den gamle og nye TrackEU-hosts status i ejerens eget miljø, og
   bekræft `https://trackeu.vercel.app` som canonical origin for kontomails.
   Brug det eksisterende Supabase-projekt og de eksisterende brugere. Gem en kopi af
   Auth's nuværende Site URL, redirect-allowlist, skabeloner og SMTP-konfiguration.
2. Behold offentlig tilmelding deaktiveret i Supabase Auth. Kontrollér, at
   e-mailbekræftelse er påkrævet, og at inputpolitik og udsendelsesgrænser passer.
   Gennemgå om eksisterende konti er bekræftede, før søsterapps aktiveres. Hvis
   en konto kræver handling, bekræft ejerens identitet og bevar kontoens UUID.
3. Sæt Site URL til `https://trackeu.vercel.app` og bevar kun nødvendige
   redirect-origins. Linkene nedenfor bruger Site URL og kræver ingen
   Supabase-redirect til søsterapps. Tilpas **Invite user** og **Reset password** i Auth.
   Linkskabelonerne skal bevare fragmentet. Slå link tracking fra for Auth-mails.
4. Supabase Custom SMTP kan anvende Resend, som allerede bruges af HvemSigerEU's
   daglige og ugentlige digests og TrackEU's faglige mail. Vælg et verificeret afsenderdomæne
   og en separat begrænset SMTP-nøgle hos den eksisterende leverandør. Resend bruger
   `smtp.resend.com`, SMTP-brugeren `resend` og API-nøglen som adgangskode. Hold digests
   og faglig mail på deres eksisterende credentials og kode. Prøv opsætningen
   på en isoleret instans før aktivering. [Supabase SMTP](https://supabase.com/docs/guides/auth/auth-smtp) · [Resend SMTP](https://resend.com/docs/send-with-smtp)
5. Udrul TrackEU med de eksisterende `NEXT_PUBLIC_SUPABASE_URL` og
   `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Når SMTP og skabeloner er klar, aktiver
   `ACCOUNT_EMAIL_LINKS_ENABLED=1` i TrackEU's webmiljø. Kontrollér den eksisterende
   loginvisning og operatøradgang først. Udrul dernæst søsterapps med servervariablerne
   `ACCOUNT_SUPABASE_URL` og `ACCOUNT_SUPABASE_PUBLISHABLE_KEY` fra *samme* projekt.
   Brug publishable/anon-nøglen. Giv søsterapps hverken service-role-nøglen eller
   TrackEU's DB-forbindelse. Brug kun et isoleret Auth-projekt til previews og test.
6. I ejerens godkendte accept afprøves én inviteret og én eksisterende konto, der
   beholder id, sager, indstillinger og rettigheder. Kontrollér logout, udløbne links,
   almindelig læseadgang, skift mellem apps og afvisning på administratorruterne.
   Bekræft, at SMTP og eventuel mailgateway bevarer fragmentet. Sammenlign med
   kørselsvejledningen for [lokal webtest](web-setup.md).

Indsæt disse links i de respektive HTML-skabeloner. Brug Markup-escapet `&amp;`
mellem parametrene.

```html
<a href="{{ .SiteURL }}/konto/adgangskode#type=invite&amp;token_hash={{ .TokenHash }}">Acceptér invitationen</a>
<a href="{{ .SiteURL }}/konto/adgangskode#type=recovery&amp;token_hash={{ .TokenHash }}">Nulstil adgangskoden</a>
```

[Supabase Auth-skabeloner](https://supabase.com/docs/guides/auth/auth-email-templates) · [Public Suffix List](https://publicsuffix.org/list/)

## Tilbagerulning

Fjern `ACCOUNT_EMAIL_LINKS_ENABLED` for at slå nye mailflows fra, og gendan de
tidligere Auth-skabeloner, Site URL, eventuelle redirect-indstillinger og SMTP.
Fjern kontovariablerne i søsterapps, eller genudrul seneste kendte version.
Genudrul tidligere TrackEU-version ved behov. Brugere, UUID'er, faglige data og
rettigheder forbliver i det eksisterende projekt. Tilbagekald en eventuel særskilt
SMTP-nøgle, når den ikke længere bruges. Allerede gennemførte adgangskodeændringer
bevares.

## Roadmap

- I3A åbner TrackEU's forside for besøgende uden login. Velkomstsiden har app-vælger,
  temaskift og links til login. Sider og handlinger for sager, konto og personlige
  indstillinger kræver en gyldig session.
- I3B omfatter IP-beskyttelse i en separat etape.
- I4–I5 leverer fælles konti med separat session pr. app og genbruger TrackEU's identiteter.
  Hosted aktivering kræver ejerens gennemgang af Auth og SMTP samt accepttesten.
- I6.1 giver HvemSigerEU's cron-job et afgrænset opslag på en aktuel, bekræftet
  modtageradresse. Aktivering af funktionen og mailudsendelsen afventer ejeren.
  [Opslag, nøgleskift og rollback](verified-email.md)
- NextEU-abonnementer og eventuelt redirect-baseret SSO vurderes i senere etaper.
