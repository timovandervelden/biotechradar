# Stand van de opruiming: 30 november 2026

- **Doel:** de engineer ziet in één pagina wat van de architectuurbeoordeling is gedaan en wat open staat.
- **Bron:** [beoordeling-architectuur.md](beoordeling-architectuur-21-nov.md) (23 bevindingen, 21 november). De nummers hieronder zijn de nummers uit die tabel.
- **Gecontroleerd op:** `main` 8cd0e90 (30 november). Die revisie staat live.

## In het kort

- 13 PR's van deze opruiming gemerged tussen 21 en 30 november: #276 tot #284, #286, #288, #290 en #291.
- 12 van de 23 bevindingen zijn opgelost. 4 zijn deels opgelost. 7 staan open; 4 daarvan wachten op een keuze.
- Geen PR open. Geen werk onderweg.

## Meetpunten

| Wat | 21 november | 30 november |
| --- | --- | --- |
| Routes | 151 | 145 |
| Unittests (`scripts/run_unit_tests.sh`) | niet vastgelegd | 1.380 slagen |
| Schermtests (`tests/e2e/`) | niet vastgelegd | 86, waarvan 84 geslaagd, 1 overgeslagen, 1 todo |
| Bestanden boven 800 regels | 6 (de beoordeling noemt niet welke) | 10: 4 Python-bestanden en 6 schermbestanden |
| Functies boven 100 regels | 28 | 21 |
| Python-regels in `src/radar_app` | niet vastgelegd | 30.183 |

## Stand per bevinding

| Nr | Bevinding | Stand | Waar |
| --- | --- | --- | --- |
| 1 | Oorzaak van een opslagfout niet in het logboek; geen verzoeklog | Opgelost: de oorzaak en ieder `/api/`-verzoek met duur staan in het logboek | #276 |
| 2 | Oude besluitroute zonder controle | Opgelost: eerst dicht op de openbare poort, daarna weg | #276, #277 |
| 3 | Uitrol test bijna niets | **Open, keuze 7** | `scripts/deploy_main.sh` |
| 4 | `CLAUDE.md` klopt niet | Opgelost | #280, #287 |
| 5 | Code vraagt "bestaat deze functie?" aan de opslag | Opgelost, met test | #278 |
| 6 | Jev-aanroep vier keer uitgeschreven; vier stappen bewaren geen invoer | **Open** (rest fase E) | `ontwikkelingen/jev.py` |
| 7 | Oude kandidaatroute nog aangesloten | Opgelost: ongeveer 9.000 regels weg | #277 |
| 8 | Namen misleiden | Deels: `taalmodel.py`, `jev_client.py`, opslag per onderwerp. Open: `briefing_lab` en "baseline" | #280, #283, [fase-c-namen-voorstel.md](fase-c-namen-voorstel.md) deel 3 |
| 9 | Iedere start voert het hele `schema.sql` uit | **Open, keuze 5** | `storage.py` |
| 10 | Grenstests bewaken één richting | Opgelost: lagen, grootte, opslagcontract, routes | #278, `tests/test_architectuur.py` |
| 11 | AI-taak overschrijft een bewerking van een mens | Opgelost | #288 |
| 12 | Budgetregister loopt alleen vol | Deels: een geweigerde aanroep kost geen budget meer. Open: reservering na een herstart, dollars in eurokolommen | #290 |
| 13 | Jev en inname vangen storingen slecht op | Opgelost | #279 |
| 14 | Geen login of identiteit | **Open, keuze 6** | `public_gateway.py` |
| 15 | Opslag gebruikt code uit de lagen erboven | Opgelost, met test | #281, #282, #283 |
| 16 | Weergave van een ontwikkeling zonder omschrijving | Deels: de vorm is omschreven. Open: voor één ontwikkeling bouwt de code het hele overzicht | #284 |
| 17 | Een AI-stap heeft geen ene plek | **Open, keuze 3 en 4** | `server.py`, `ontwikkelingen/plaatsing.py` |
| 18 | Toestand staat in een Nederlandse zin | Opgelost: de uitkomst van de AI-toets staat in de kolom `signal_placements.uitkomst` (thread over toestandsmachines) | #289 |
| 19 | Kaart opslaan loopt alle gebeurtenissen langs | Opgelost: 98 SQL-opdrachten bij iedere omvang | #291 |
| 20 | Alle routes in één functie | Opgelost: een module per pagina | #286 |
| 21 | Opslag is één object met 172 functies | **Open** (nu 167 openbare functies) | `storage.py` |
| 22 | Grote bestanden en lange functies | Deels: zie meetpunten. De plafonds staan in `tests/test_architectuur.py` | fase G |
| 23 | Schermen hangen via gedeelde namen aan `radar.js` | **Open** | fase G |

## Wat open staat

**Wacht op een keuze** (advies steeds ja, zie [keuzes-2-tot-8.md](../09-besluiten.md)):

- Keuze 2: oude contextbibliotheek weg.
- Keuze 3 en 4: taalmodelroute voor plaatsing weg; drempels naar één kaart. Daarna kan de rest van fase E (één plek per AI-stap).
- Keuze 5: migraties als eigen stap in de uitrol.
- Keuze 6: login vóór de openbare site.
- Keuze 7: unittests op de VPS vóór iedere herstart.
- Keuze 8: kaart per ontwikkeling in de Summary weg.
- Namen: deel 3 van [fase-c-namen-voorstel.md](fase-c-namen-voorstel.md).

**Kan zonder keuze** (voor de engineer):

- Fase G: grote bestanden splitsen. Regel: eerst weghalen, dan splitsen. Begin bij `signal_extraction.py` (2.032 regels) en `storage_entities.py` (1.487).
- Bevinding 12, rest: bij de start de reservering herstellen. Eerst meten op de VPS: de stand van het register naast de som van de open pogingen.
- Bevinding 16, rest: het overzicht van Ontwikkelingen is traag.

## Vondsten zonder PR

- **Overzicht Ontwikkelingen is traag.** `GET /api/research/followed-developments` duurt op productie 8 tot 12 seconden (gemeten 30 november, drie keer). De eerste aanroep na een herstart gaf een 503: de openbare poort wacht hoogstens 15 seconden.
- **`GET /api/research/canonical-events`** leest zeven SQL-opdrachten per gebeurtenis en duurt op productie meer dan 15 seconden. Geen scherm gebruikt deze route.
- **Een GET met een ongeldig id** geeft een 503 in plaats van een 404 op `signal-card-runs/x`, `canonical-events/x` en `identities/x`.
- **Beheer toont oude modeltijden.** De tabel `development_duiding_runs` wordt niet meer geschreven.
- **De bewerking van een mens** (`edit`) leest de ontwikkeling vóór het schrijfslot. Twee bewerkingen op hetzelfde moment kunnen elkaars opgave missen.
- **Restpunten fase A:** de tabellen van de oude route (eigen migratie, eigen akkoord), `POST /api/research/test-content`, de map `prototypes/`.

## Vangrails die blijven

| Test | Bewaakt |
| --- | --- |
| `tests/test_architectuur.py` | Richting van de lagen, bestandsgrootte (800 regels, plafonds per bestand), geen proef op de opslag |
| `tests/test_route_contract.py` | Ieder scherm heeft zijn route; iedere route heeft een scherm of een reden; de openbare lijst noemt alleen bestaande routes |
| `tests/test_http_routes.py` | Routes uit twee modules passen nooit op hetzelfde pad |
| `tests/test_event_linking.py` | Een kaart opslaan kost niet meer SQL-opdrachten als de opslag groeit |
| `tests/test_opslag_randgevallen.py` | Twee besluiten tegelijk, AI-stap op de nieuwste versie, budget na een geweigerde aanroep |

- CI draait per PR alleen lint. Draai `scripts/run_unit_tests.sh` lokaal vóór een merge: een merge staat binnen een minuut live.
