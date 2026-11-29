# EU Legislative Monitor – fase 1
Offline prototype, ikke produktionsklar scraper. Python 3.10+. Kør `python poc.py` (ingen ekstra pakker). Tre manuelt verificerede poster, to dokumentgrupper. Titler er forkortet; kildelinks til seneste dokumenter ændrer indhold. Fuldteksttesten bruger syntetisk tekst.

Live PDF-test: `pip install requests pymupdf` og `python poc.py --live-pdf`. PDF læses i hukommelsen og gemmes ikke. Fejl betyder uafklaret, ikke nødvendigvis ikke-offentlig.

Undersøg formularen lokalt: `pip install playwright`, `python -m playwright install chromium`, `python probe.py`. Udfør begge søgninger i browseren og undersøg netværkskald og sideinddeling. Ingen officielle API-parametre antages. Kør kun få forespørgsler og respekter adgangsbegrænsninger.

Næste accepttest: sammenlign komplet automatisk resultat med manuel søgning på sagsnummer og titel, inklusive alle sider og ikke-offentlige dokumenter. Kontrollér DA/EN-links, faktisk PDF-tekst og adgangsændringer. Indfør robust deduplikering, per-sprog status, historik og database før drift. Ingen mail, databasehost eller daglig overvågning er etableret.
