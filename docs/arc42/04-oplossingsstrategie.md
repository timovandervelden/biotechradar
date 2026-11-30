# 4. Oplossingsstrategie

Vier ideeën dragen het ontwerp. De besluiten erachter staan in sectie 9.

## 1. De kaart stelt de vraag, AI geeft een kans, code beslist, de mens oordeelt

- Een taalmodel leest en schrijft. Een beslismodel beantwoordt gesloten vragen met een kans. Geen van beide beslist.
- De code past regels en drempels toe op de kansen. Alle kansen worden bewaard, ook die onder de drempel.
- Daardoor kan een nieuwe drempel de uitkomst opnieuw berekenen zonder nieuwe aanroep.
- De specialist heeft het laatste woord. Zijn oordeel krijgt een versie.

## 2. Inhoud staat in kaarten

- Opgaven, vragen, criteria, teksten, drempels en bronnen staan in `kaarten/` (YAML en JSON).
- `kaarten/kaartenset.yaml` is de enige ingang. Alleen `kaartenset.py` maakt paden naar kaarten.
- De code kent geen domein. Een tweede domein is een nieuwe map `kaarten/domeinen/<domein>/`.

## 3. Lagen met één richting

```
kaarten  ←  regels  ←  opslag  ←  diensten  ←  HTTP
```

- Niets wijst terug omhoog. Een test op de broncode bewaakt de richting en de grootte van bestanden.
- Regels zijn zuivere functies zonder database (bijvoorbeeld `triage_regel.py`). Die zijn los te testen en mee te nemen.

## 4. Alles wat AI doet, ligt vast

- Iedere aanroep van het taalmodel bewaart de bevroren invoer (prompt, schema, modelprofiel), het ruwe antwoord, de status en de kosten.
- Een identieke invoer hergebruikt een eerder geslaagd antwoord.
- Uitzondering: vier stappen van het beslismodel bewaren alleen een samenvatting (sectie 11, bevinding 6).

## Wat bewust niet is gedaan

- Geen totaalscore per signaal. Een score verbergt waarom iets telt.
- Geen AI in de inname. Trefwoorden zijn uit te leggen.
- Geen vectorzoeken (RAG). De code kiest per vraag vast welke context meegaat.
- Geen framework. Dat was snel voor een prototype en is een schuld voor productie.
