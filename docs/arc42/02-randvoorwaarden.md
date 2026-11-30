# 2. Randvoorwaarden

## Techniek

- Python 3.11, PostgreSQL 16, vier pakketten (`requirements-new-pipeline.txt`). Geen webframework, geen ORM, geen bundler.
- Eén proces op één server. Geen containers.
- Taalmodellen: open-weights, via OpenRouter. Beslismodel: Jev van TypeSafe (alpha-API).

## Organisatie

- Prototype, gebouwd in enkele maanden door één productontwerper met AI-agents.
- Getest met echte gebruikers in een testmaand. Geen beheerorganisatie.
- Uitrol: iedere merge op `main` staat binnen een minuut live.
- Uitgangspunt van de opdracht: de kosten voor gebruik en beheer blijven laag. De feiten staan in sectie 7, "Kosten en omvang".

## Inhoud

- Scope: groene en witte biotech in de Nederlandse voedseltransitie. Rode biotech valt erbuiten.
- Alleen openbare bronnen. Niet scrapen; alleen feeds en open API's.
- Nederland eerst; het buitenland is de benchmark.
- AI geeft geen advies. De Summary bevat geen aanbeveling.

## Kaders van de overheid

Geen van deze kaders is formeel beoordeeld. De kolom "Geraakt" is een inschatting van de bouwer.

| Kader | Geraakt | Stand |
| --- | --- | --- |
| BIO (informatiebeveiliging) | Ja | Niet beoordeeld. Geen login, geen rollen, geen logging per gebruiker |
| AVG | Beperkt | Geen persoonsgegevens van gebruikers. Wel namen van personen in nieuwsartikelen. Geen DPIA of quickscan |
| AI-verordening | Ja | Niet geclassificeerd. De radar ondersteunt mensen en neemt geen besluit over burgers of bedrijven |
| Algoritmeregister | Mogelijk | Niet geregistreerd |
| WCAG 2.1 AA | Ja | Niet getoetst |
| Open standaarden en publieke code | Ja | `publiccode.yml` aanwezig; licentie nog niet gekozen |
| Hosting en dataverwerking in de EU | Ja | Niet beoordeeld. De modelaanroepen lopen via OpenRouter, een Amerikaanse tussenpartij. De locatie van de testserver is niet vastgelegd |
