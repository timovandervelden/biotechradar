# HDT biotech radar

Een werkgeheugen voor trends. De radar onthoudt hoe ontwikkelingen in een domein ontstaan en bewegen, en laat zien wat nieuw opkomt voordat het bekend is.

> **Status:** prototype van RVO, getest met echte gebruikers. Niet klaar voor productie.
> Momentopname van 30 november 2026 (commit `2dcbf56` van de werkrepo). Deze repo krijgt geen updates.
> Gebouwd met AI-agents door een productontwerper. Vangrails: 1.384 unittests, 86 schermtests en een architectuurtest.

## Waarvoor de radar gebouwd is

Een los nieuwsbericht zegt weinig. Een opgavemanager van RVO wil weten welke bewegingen een transitie versnellen of afremmen. Daarvoor doet de radar drie dingen:

1. **Trends zien.** Losse signalen uit veel bronnen worden samen een *ontwikkeling*: een groeiende hypothese over een verandering, gedragen door meer signalen uit meer bronnen.
2. **Geheugen opbouwen.** De radar onthoudt per ontwikkeling hoe zij ontstond en hoe zij beweegt: groeit zij, stokt zij, of verdwijnt zij? Tegenbewijs, zoals een faillissement of uitstel, hoort bij dezelfde ontwikkeling.
3. **Nieuwe bewegingen ontdekken.** Signalen die nog bij geen ontwikkeling passen, gaan niet weg. Ze wachten "onder de radar" tot er een patroon in zit. Zo komen nieuwe technologieën en bewegingen in beeld voordat het een trend is.

Alles wordt bekeken door één bril: de opgaven van RVO in de transitie van landbouw en voedsel. De radar zoekt dus niet wat nieuw is, maar wat een opgave raakt.

**Voorbeeld.** Een Nederlandse start-up krijgt een vergunning voor een fermentatie-eiwit. Dat is één signaal. Een maand later bouwt een zuivelbedrijf een proeffabriek, en er komt een EU-besluit over nieuwe voedingsmiddelen. Samen vormen die drie signalen een ontwikkeling: precisiefermentatie komt in Nederland van proef naar productie. Sluit daarna een fabriek, dan ziet de radar dat als tegenbewijs en schuift het beeld mee.

De radar is geen autonome adviseur. AI doet een voorzet, de mens heeft het laatste woord.

## Hoe het werkt, en waarom zo

Iedere stap maakt de stapel kleiner en de betekenis groter.

| Laag | Wat je hebt | Vraag die je kunt beantwoorden |
| --- | --- | --- |
| Artikel | Veel losse berichten | Wat is er verschenen? |
| Signaal | Feiten met een bronzin | Wat is er gebeurd, en waar staat dat? |
| Relevant signaal | Signalen die een opgave raken | Doet dit ertoe voor mijn opgave? |
| Ontwikkeling | Een patroon over maanden en bronnen | Groeit dit, stokt het of verdwijnt het? |
| Betekenis | Ontwikkeling naast beleid en knelpunten | Helpt of remt beleid, en wat kan RVO? |
| Summary | Hoofdlijnen per periode | Waar richt ik me nu op? |

De stappen:

| # | Stap | Waarom zo | Zonder deze stap | Code |
| --- | --- | --- | --- | --- |
| 0 | **De bril: kaarten** | Opgaven, vragen, drempels en teksten staan in kaarten (YAML), niet in de code. Wie de kaart aanpast, verandert de bril. | Iedere stap heeft een eigen beeld van wat relevant is. | `kaarten/`, `kaartenset.py` |
| 1 | **Inname** | Vaste, openbare bronnen en trefwoordregels. Zonder AI, zodat altijd uit te leggen is waarom iets binnenkomt. | Je ziet niet wat je mist. | `own_intake.py`, `daily_intake.py` |
| 2 | **Signaalkaart** | De feiten in een vaste vorm. Ieder feit hangt aan een letterlijke zin uit het artikel. Wat er niet staat, blijft leeg. | Verzinsels zijn niet van feiten te onderscheiden. | `signal_extraction.py` |
| 3 | **Inhoud** | Een korte samenvatting zonder oordeel, om snel te lezen. | De specialist leest weer hele artikelen. | `signaal_inhoud.py` |
| 4 | **Triage** | Per opgave een ja-of-neevraag. Geen totaalscore. | Alle signalen tellen even zwaar. | `signal_triage.py`, `triage_regel.py` |
| 5 | **Onder de radar** | Signalen zonder ontwikkeling wachten en worden gegroepeerd. Hier begint het nieuwe. | Je ziet alleen wat al bekend is. | `ontwikkelingen/groepen.py`, `vensters.py` |
| 6 | **Ontwikkeling** | De kern. Een signaal steunt, nuanceert of weerspreekt een ontwikkeling. Bij ieder nieuw signaal rekent de radar opnieuw: fase, richting, geraakte opgaven. | Een stapel losse berichten. | `ontwikkelingen/` |
| 7 | **Beleid** | Kernpunten uit beleid en regels naast de markt, per knelpunt. | Je weet niet of beleid helpt of remt. | `beleid.py`, `ontwikkelingen/beleid_jev.py` |
| 8 | **Duiding** | Een voorzet: wat gebeurt er, waar stokt het, wat wil beleid. Geen advies. | Iedere lezer trekt een eigen conclusie. | `ontwikkelingen/duiding_tekst.py` |
| 9 | **Summary** | Hoogstens vier A4 voor de opgavemanager. Iedere zin heeft een bron. | De kennis blijft in de radar. | `briefing_*.py` |

Drie regels houden de keten betrouwbaar:

- **Herkomst.** Ieder feit, iedere samenvatting en iedere zin in de Summary is terug te voeren op een bronzin.
- **Eén bril.** Alle stappen lezen dezelfde kaarten. Een andere opgave of een nieuw domein betekent: de kaart aanpassen, niet de code. De code kent geen domein.
- **De mens beslist.** Een menselijk oordeel krijgt een versie en wordt nooit overschreven door AI.

## Hoe AI is ingezet

| Rol | Wat | Waarom |
| --- | --- | --- |
| Taalmodel (open-weights) | Leest en schrijft: signaalkaart, samenvatting, duiding, Summary | Tekst met een verwijzing per zin; code controleert de verwijzingen |
| Beslismodel (nu Jev) | Beantwoordt gesloten vragen uit de kaarten met een kans | Een kans is te toetsen en te bewaren; een tekst niet |
| Code | Beslist met regels en drempels op die kansen | Regels zijn te lezen en te testen |
| Mens | Geeft akkoord, verplaatst, haalt weg | Het menselijk oordeel is de waarheid |

Iedere aanroep van een model wordt met invoer en antwoord vastgelegd. Hoe je het beslismodel vervangt door een gewoon taalmodel: `docs/arc42/08-concepten.md`.

## Starten

Nodig: Linux of WSL, Python 3.11, PostgreSQL 16, Node 22 (alleen voor schermtests).

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements-new-pipeline.txt
tests/e2e/start_lokaal.sh    # PostgreSQL, demodata en de radar op http://127.0.0.1:8130/
```

De lokale radar gebruikt nepmodellen. Er gaat niets naar een modelprovider.
Alle controles: `scripts/check_all.sh`.

## Lees verder

| Je wilt | Lees |
| --- | --- |
| Weten wat is getoetst, wat niet, en waar je op let | `docs/arc42/11-risicos-en-schuld.md`, daarna `05-bouwstenen.md` |
| Begrijpen hoe het in elkaar zit | `docs/arc42/README.md`, sectie 1 tot 6 in volgorde |
| Weten waarom iets zo besloten is | `docs/arc42/09-besluiten.md` en `docs/adr/` |
| Een woord opzoeken | `docs/arc42/12-begrippen.md` |

## Wat nog niet bewezen is

- De kwaliteit van de AI-oordelen is niet gemeten tegen menselijke labels.
- De drempels zijn gekozen, niet geijkt.
- Er is geen login. De database heeft geen migraties.
- De eigenaar van de transitiekaart is niet benoemd.

Licentie: nog niet gekozen, zie `LICENSE.md`. Beveiliging: `SECURITY.md`.
