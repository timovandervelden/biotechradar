# 1. Doel en kwaliteitsdoelen

## Doel

- De radar is een gedeeld, controleerbaar werkgeheugen voor trends in een domein. Nu is dat domein biotech, bekeken vanuit de transitie van landbouw en voedsel.
- De radar doet drie dingen: trends zien (losse signalen worden een ontwikkeling), geheugen opbouwen (hoe een ontwikkeling ontstond en beweegt), en nieuwe bewegingen ontdekken (signalen die nog nergens bij passen).
- De radar geeft een voorzet voor duiding. Het is geen autonome beleidsadviseur.

## Gebruikers

| Rol | Gebruikt | Vraag |
| --- | --- | --- |
| Opgavespecialist | Signalen, Ontwikkelingen, Onder de radar | Wat gebeurt er, en klopt de indeling? |
| Transitiekundige | Ontwikkelingen, Beleid | Hoe verhoudt dit zich tot de verandertheorie? |
| Opgavemanager | Summary | Waar richt ik me nu op? |

## Kwaliteitsdoelen

| # | Doel | Betekenis | Hoe geborgd |
| --- | --- | --- | --- |
| 1 | **Controleerbaar** | Ieder feit en iedere zin is terug te voeren op een letterlijke passage uit een bron | Code controleert de verwijzingen; een leeg veld is `null`, geen aanname |
| 2 | **De mens beslist** | Een menselijk oordeel krijgt een versie en wordt nooit overschreven door AI | Versie-rijen die alleen worden toegevoegd; herkomst `mens` of `jev` |
| 3 | **Domein los van code** | Een nieuw domein of een andere opgave vraagt een andere kaart, geen andere code | Alle inhoud in `kaarten/`; `tests/test_domeingrens.py` |
| 4 | **Uitlegbaar** | Van iedere uitkomst is te zien welke vraag, welke kans en welke regel erachter zit | Alle kansen bewaard; iedere aanroep van een model vastgelegd |

Snelheid, schaal en beschikbaarheid waren geen doel van het prototype. Zie sectie 10 en 11.

## Belanghebbenden

| Rol | Belang |
| --- | --- |
| Opdrachtgever (innovatiehub) | Aantonen of de radar waarde heeft voor specialisten en managers |
| Product owner | Besluiten over vervolg en productie |
| Engineers | Beoordelen wat productie vraagt |
| Eigenaar van de transitiekaart | Nog niet benoemd |
