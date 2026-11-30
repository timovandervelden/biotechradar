# 6. Runtime

Vier scenario's. Namen van functies zijn gecontroleerd op de commit van deze momentopname.

## 1. Dagelijkse keten: van feed tot voorstel

| # | Stap | Code | Model |
| --- | --- | --- | --- |
| 1 | Een timer start de inname om 06:00 | `scripts/sync_source_inventory.py` → `own_intake.py` | Geen |
| 2 | Per feed: artikelen ophalen, volledige tekst halen, scope bepalen met trefwoorden | `own_intake.py`, `content_extraction.py`, `scope_engine.py` | Geen |
| 3 | Ontdubbelen en bewaren als bronversie | `source_inventory.py`, `storage_sources.py` | Geen |
| 4 | Dagverwerking: hoogstens 100 nieuwe bronnen per dag | `daily_intake.py` | - |
| 5 | Signaalkaart: feiten met passages | `signal_extraction.py` | Taalmodel |
| 6 | Inhoud: samenvatting zonder oordeel | `signaal_inhoud.py` | Taalmodel |
| 7 | Triage: raakt het een opgave? | `signal_triage.py`, `triage_regel.py` | Beslismodel, daarna code |
| 8 | Plaatsing: onder een ontwikkeling of in de wachtrij | `ontwikkelingen/plaatsing.py`, `plaatsing_jev.py` | Beslismodel, daarna code |
| 9 | Patronen in de wachtrij: voorstel voor een nieuwe ontwikkeling | `ontwikkelingen/definitie.py`, `bestaand_jev.py` | Taalmodel, daarna beslismodel |
| 10 | Teksten bijwerken: beschrijving en duiding | `ontwikkelingen/teksten.py` | Taalmodel |

- Een uurlijkse taak in het serverproces haalt achterstand in als er bronnen wachten.
- Twee weigeringen van de provider in één ronde stoppen de ronde. Het budget stopt de keten als het op is.

## 2. Eén signaal door triage en plaatsing

1. De code maakt van de kaart een compacte toestand.
2. Aanroep 1, de poort: soort melding, één ja-of-neevraag per opgave, innovatie, fase.
3. De regel beslist: een opgave met kans 0,5 of hoger is `haakt_aan`; alles onder 0,2 is `geen_aansluiting_aangetoond`; anders `onvoldoende_informatie`.
4. Alleen bij `haakt_aan`: aanroep 2, één vraag per deelopgave.
5. Plaatsing: alleen ontwikkelingen met dezelfde hoofdinnovatie zijn kandidaat. Het beslismodel kiest er één, of "past nergens".
6. Bij een keuze: per anker en per grens een ja-of-neevraag, plus de bronzin en de rol (steunt, nuanceert, spreekt tegen).
7. De plaatsing is een **voorstel**. Pas na akkoord van de specialist telt zij mee.

## 3. De specialist valideert

1. De specialist opent Onder de radar of Ontwikkelingen.
2. Een besluit (akkoord, verplaatsen, weghalen, niet relevant) wordt een nieuwe versie-rij. De vorige blijft staan.
3. Wat een mens weghaalt, gaat als tegenvoorbeeld mee in de volgende toets.
4. Na akkoord rekent de code opnieuw: fase op de X-curve, de zes haakjes van "Zet het door?", geraakte opgaven.
5. Na vijf nieuwe akkoorden herschrijft het taalmodel beschrijving en duiding. Een tekst van een mens wordt niet overschreven.

## 4. Summary maken

1. De specialist kiest een periode en vinkt ontwikkelingen aan.
2. De code vraagt het beslismodel alleen wat nog ontbreekt (opgaven, beleid, briefingvragen).
3. De code bouwt de invoer uit de opgeslagen duiding en de bronfragmenten.
4. Het taalmodel schrijft. De code controleert iedere verwijzing en de lengte; een zin zonder bron vervalt.
5. De specialist leest en maakt een PDF via de browser.

Lang werk loopt als achtergrondtaak. De browser vraagt de stand op tot de taak klaar is.
