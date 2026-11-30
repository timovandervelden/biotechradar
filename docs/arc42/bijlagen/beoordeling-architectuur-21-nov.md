# Beoordeling architectuur voor overdracht

Stand: `main` op commit 1273608. Methode: vier verkenningen van de code, twee metingen (vorm van de code; welke code de schermen uitvoeren) en twee strenge reviews (risico's en codekwaliteit). Ik heb de zwaarste beweringen zelf in de code nagelopen.

## Doel in mijn woorden

- Een engineer van RVO moet in korte tijd zien hoe de Radar werkt en veilig iets kunnen wijzigen.
- Daarvoor toets ik de code op drie eisen: **simpel** (alleen wat nodig is), **modulair** (ieder deel heeft één taak en een duidelijke grens) en **doorzichtig** (je ziet waar iets gebeurt en waarom).
- De reviews vonden ook risico's voor gebruik in productie. Die staan apart onder **veilig**.

## Oordeel in het kort

| Eis | Oordeel | Grootste oorzaak |
| --- | --- | --- |
| Simpel | Onvoldoende | Ongeveer 17% van de Python hoort bij een oude route die niets meer start, maar nog wel is aangesloten. 41 van de 151 routes hebben geen scherm. |
| Modulair | Half | De kern `ontwikkelingen/` is goed. Daarbuiten is er geen vaste richting: de opslag gebruikt 49 keer code uit de lagen erboven, en 69 routes slaan de diensten over. |
| Doorzichtig | Onvoldoende | Namen zeggen "prototype", "lab" en "baseline" voor het echte product. Een AI-stap heeft geen ene plek. Drempels staan op ruim 30 plekken in de code. |
| Veilig (extra) | Niet klaar voor productie | Geen login. De database wordt bij iedere start bijgewerkt. Een merge staat binnen een minuut live na twee testbestanden. |

Het goede nieuws: de logica zelf is zorgvuldig. Er zijn geen kringen tussen modules en er zijn 87 schermtests die het verbouwen veilig maken. De eerste stap is weghalen, niet herschrijven.

## Voorbeeld uit de code

- `development_forming.py` telt 1.489 regels. De schermtests voeren 0 van de 37 functies uit.
- Geen route kan deze stap nog starten. Toch laadt `storage.py` (regel 341) het bestand bij iedere start om een procedure klaar te zetten.
- Beheer toont daardoor vier secties voor stappen die nooit lopen: "Onafhankelijke ontdekking", "Voorselectie ontwikkelingen", "Kandidaatvergelijking" en "Dossieronderhoud".
- Een nieuwe engineer leest dit als onderdeel van het product. Hij moet zelf uitzoeken dat het geschiedenis is.

## De plaat

De plaat staat in het artifact [Architectuur Radar](https://claude.ai/artifact/Rax45xQ6zEXv3t256Fm7Fg). De uitleg met alle details staat in [architectuur-uitleg.md](architectuur-uitleg-21-nov.md).

De keten in één regel:

inname → signaalkaart → inhoud → triage (Jev) → plaatsing (Jev) → ontwikkeling → teksten → Summary

De lagen:

| Laag | Wat | Waar |
| --- | --- | --- |
| Schermen | 13 losse JS-bestanden, geen bouwstap | `src/radar_app/*.js`, `index.html` |
| HTTP | eigen server, router, 151 routes; tweede poort voor de openbare site | `server.py`, `server_routes.py`, `public_gateway.py` |
| Diensten | inname, extractie, triage, Summary, beleid | losse modules in `src/radar_app/` |
| Kern | plaatsing, ontwikkelingen, dossier, groepen | `src/radar_app/ontwikkelingen/` |
| AI | taalmodel (OpenRouter → DeepInfra) en Jev; één budget | `openrouter_transport.py`, `development_routing.py`, `prototype_ai.py` |
| Kaarten | vragen, teksten en regels als YAML | `kaarten/`, `kaartenset.py` |
| Opslag | één object uit 21 delen; PostgreSQL met 95 tabellen | `storage*.py`, `schema.sql` |

## Wat goed is en blijft

- **De kern `ontwikkelingen/`:** 29 kleine modules met ieder één taak. Dit is de stijl voor de rest.
- **De rolverdeling:** Jev geeft kansen, code beslist met drempels, het taalmodel schrijft, code controleert iedere bronverwijzing.
- **Menselijke besluiten als versies:** niets wordt overschreven; er is één plek die de geldende stand afleidt.
- **Eén ingang voor de kaarten** (`kaartenset.py`) met controle bij het laden.
- **De kleine router** (117 regels). Een framework is niet nodig.
- **De schermtests en de lokale demo met nepmodellen.**
- **Vier afhankelijkheden, geen bouwstap.** Geen enkele bevinding vraagt om een nieuwe afhankelijkheid.

## Bevindingen op volgorde van belang

Score = (hinder + risico) × (6 − moeite), ieder op een schaal van 1 tot 5. "Beide" betekent dat de twee reviews dit los van elkaar vonden; dat weegt zwaarder.

| # | Bevinding | Eis | Bewijs | Score | Grootte |
| --- | --- | --- | --- | --- | --- |
| 1 | De oorzaak van een opslagfout komt niet in het logboek. Er is geen verzoeklog. | Doorzichtig | `server.py:108-122`, `:656` | 40 | Klein |
| 2 | De oude besluitroute `baselines/{id}/decision` slaat de controle over en schrijft willekeurige inhoud in een ontwikkeling, ook via de openbare site. Geen scherm gebruikt haar. (Beide) | Veilig, simpel | `server_routes.py:428`, `storage_prototype.py:573-594` | 35 | Klein |
| 3 | De uitrol test bijna niets: twee testbestanden, daarna herstart. | Veilig | `scripts/deploy_main.sh:36` | 32 | Klein |
| 4 | `CLAUDE.md` klopt niet meer op vier punten (oude modules, kaartversie, triage, "Jev controleert"). | Doorzichtig | vergelijking met de code | 30 | Klein |
| 5 | Ruim 30 plekken vragen aan de opslag "bestaat deze functie?". Na een hernoeming kiest de code stil het pad "bestaat niet". | Modulair | o.a. `daily_intake.py:144`, `signal_extraction.py:1719` | 28 | Klein |
| 6 | De Jev-aanroep is vier keer uitgeschreven. Vier Jev-stappen (opgaven, beleid, briefing, bakscore) leggen geen invoer vast. (Beide) | Doorzichtig | `ontwikkelingen/jev.py:26-40`, `plaatsing_jev.py:219-228` | 28 | Klein tot middel |
| 7 | Oude kandidaatroute is nog aangesloten: ongeveer 5.900 regels code en 3.200 regels tests. | Simpel | meting schermen: 5 modules op 0 uitgevoerde functies | 24 | Middel |
| 8 | Namen misleiden: `storage_prototype.py` bevat de ontwikkelingen, `briefing_lab.py` is de Summary, "baseline" is een ontwikkeling. | Doorzichtig | hernoemtabel in bijlage | 24 | Middel |
| 9 | Iedere start voert het hele `schema.sql` uit, ook gegevenswijzigingen. Het migratieregister wordt nooit gelezen. (Beide) | Veilig | `storage.py:160-171`, nummer `0022` staat er twee keer | 24 | Middel |
| 10 | De grenstests bewaken één richting. Er is geen test op laag, route zonder scherm of bestandsgrootte. | Modulair | `tests/test_kern_grens.py:17-29` | 24 | Klein |
| 11 | Een AI-taak kan een bewerking van een mens overschrijven die tijdens de modelaanroep is gedaan. | Veilig | `ontwikkeling.py:345-366`, `storage_prototype.py:553-573` | 24 | Klein |
| 12 | Het budgetregister loopt alleen vol: een mislukte aanroep kost de hele reservering. Jev-kosten in dollars staan in eurokolommen. | Veilig | `model_budget.py:84`, `signal_triage.py:145-152` | 24 | Klein |
| 13 | Dagelijkse inname en Jev vangen storingen slecht op: geen herhaling bij een 429 van Jev; een fout laat de inname tot 6 uur "bezig". | Veilig | `development_routing.py:192-242`, `daily_intake.py:232-267` | 24 | Klein |
| 14 | Geen login of identiteit. Bijna ieder besluit staat op naam "medewerker". De openbare site mag besluiten schrijven. | Veilig | `public_gateway.py:50-61`, `server.py:547-557` | 21 | Middel |
| 15 | De opslag gebruikt code uit de lagen erboven (49 keer). Domeinregels zitten in de opslag. | Modulair | meting; `storage_prototype.py:15-18` | 21 | Middel |
| 16 | De weergave van een ontwikkeling is een lijst van 48 losse velden zonder omschrijving. Voor één ontwikkeling bouwt de code ze alle opnieuw. | Modulair | `ontwikkeling.py:185-341` | 21 | Middel |
| 17 | Een AI-stap heeft geen ene plek: prompts staan in Beheer, kaarten en code. De pagina AI-stappen toont voor plaatsing een prompt die productie niet gebruikt. | Doorzichtig | `server.py:505-521`, `plaatsing.py:596` | 21 | Middel |
| 18 | Toestand staat in een Nederlandse zin. Wie de zin herschrijft, verandert de route van een signaal. (Beide) | Modulair | `plaatsing.py:376-383` | 18 | Middel |
| 19 | Opslaan van een kaart loopt alle gebeurtenissen langs en houdt intussen alle andere schrijfacties tegen. Afgeleid uit de code, niet gemeten. | Veilig | `storage_entities.py:1098-1175` | 18 | Middel |
| 20 | Alle routes staan in één functie van 697 regels. Drie routelijsten worden met de hand gelijk gehouden. | Modulair | `server_routes.py:76-772` | 14 | Groot |
| 21 | De opslag is één object met 172 functies. Geen dienst zegt wat hij van de opslag nodig heeft. | Modulair | `storage.py:72-94` | 14 | Groot |
| 22 | 6 bestanden boven 800 regels, 28 functies boven 100 regels. | Simpel | meting | 10 | Groot |
| 23 | Alle schermen hangen via gedeelde namen aan `radar.js`. De volgorde van de scripts is een afspraak zonder controle. | Modulair | `index.html:1691-1701` | 10 | Groot |

Correctie op één reviewpunt: `start_development_run` heeft wel een gebruiker, namelijk `scripts/seed_local_demo.py`. De lokale demo moet dus eerst anders worden gevuld voordat de oude route weg kan.

## Volgorde van werken

Dit vult het plan in zes stappen aan ([plan-kleiner-schoner-overdracht-rvo.md](../vereenvoudigen/plan-kleiner-schoner-overdracht-rvo.md)). Iedere fase is één of meer PR's met poteto-mode en volledige tests.

| Fase | Wat | Bevindingen | Wat jij merkt | Nodig van jou |
| --- | --- | --- | --- | --- |
| A. Weg wat niet meer loopt | Oude kandidaatroute, haar routes en tests, de oude besluitroute, losse bestanden | 2, 7 | Beheer verliest vier lege secties | Akkoord op de vier secties |
| B. Zicht en vangrails | Logboek bij fouten, de "bestaat deze functie"-vragen weg, één Jev-aanroep met herhaling bij 429, tests op laag, route en grootte | 1, 5, 6, 10, 13 | Een fout staat in het logboek | Niets |
| C. Namen | Bestanden en klassen krijgen de naam van wat ze doen; `CLAUDE.md` bijwerken | 4, 8 | Niets | Akkoord op `CLAUDE.md` |
| D. Eén richting | Vijf zuivere splitsingen, `storage_prototype.py` in drie delen, omschreven weergave van een ontwikkeling | 15, 16, 21 (deel) | Niets | Niets |
| E. Eén plek per ding | Register van AI-stappen, drempels naar de kaarten, Jev-invoer vastleggen, routes per pagina | 6, 17, 20 | Pagina AI-stappen klopt met productie | Keuze 3, 4 |
| F. Veilig naar productie | Migraties als eigen stap, tests vóór uitrol, login, budget, overschrijven voorkomen | 3, 9, 11, 12, 14, 18, 19 | Login op de openbare site | Keuze 5, 6, 7 |
| G. Grote bestanden en schermen | Splitsen langs de naden uit de bijlage; schermen als losse modules | 22, 23 | Niets | Niets |

Regel bij alles: eerst weghalen, dan splitsen. Een bestand waarvan de helft weggaat, splits ik niet eerst.

## Doelindeling

Advies: houd één pakket, maar geef het mappen per taak. Eén test bewaakt de richting.

```
src/radar_app/
  app.py            alleen bedrading
  http/             server, router, routes per pagina, openbare poort
  kaarten/          kaartenset laden en controleren, één weergave
  ai/               taalmodel, jev, budget, register van AI-stappen
  inname/           bronnen, feeds, scope, dagelijkse keten
  extractie/        contract, passages, normaliseren, dienst, inhoud
  triage/           begrippen, regel, dienst
  ontwikkelingen/   de bestaande kern, plus plaatsing/ en weergave
  events/           koppelregels en dienst
  summary/          opdracht, dossier, keuze, uitvoer, dienst
  opslag/           database, één deel per onderwerp, migraties
  web/              index.html, radar.css, één module per pagina
```

- **De ene regel:** kaarten ← zuivere regels ← opslag ← diensten ← http. Niets wijst terug omhoog.
- **Geen nieuwe lagen:** de vijf splitsingen van fase D maken deze richting waar. Daarna zijn het verplaatsingen.
- Een aparte ontwerpronde met meerdere modellen is nu niet nodig. Fase A tot C hangen niet af van de indeling. Bij fase D toets ik de indeling opnieuw aan de dan kleinere code.

## Keuzes voor jou

Geen van deze keuzes houdt fase A tegen, behalve het akkoord op de vier Beheer-secties.

| # | Keuze | Mijn advies |
| --- | --- | --- |
| 1 | Vier lege secties in Beheer weg ("Onafhankelijke ontdekking", "Voorselectie ontwikkelingen", "Kandidaatvergelijking", "Dossieronderhoud") | Ja. Ze sturen stappen aan die niet meer lopen. |
| 2 | Oude contextbibliotheek weg (ongeveer 720 regels; in Beheer al verborgen) | Ja, na het hernoemen van de modelstap "context". |
| 3 | De taalmodelroute voor plaatsing weg (ongeveer 200 regels) | Ja. Productie kiest altijd met Jev. De pagina AI-stappen toont nu de verkeerde prompt. |
| 4 | Drempels uit de code naar één kaart | Ja. Dit volgt je regel "geen inhoud in code". Het is een kaartwijziging. |
| 5 | Migraties als eigen stap in de uitrol, niet meer bij iedere start | Ja. Dit past bij je regel dat tabellen alleen met eigen akkoord wijzigen. |
| 6 | Login vóór de openbare site (Cloudflare Access), en de naam van de ingelogde persoon bij ieder besluit | Ja. Het alternatief is de openbare site alleen-lezen maken; dan kunnen testers daar niets meer beoordelen. |
| 7 | Unittests op de VPS vóór iedere herstart | Ja. Het Actions-tegoed is op, dus de uitrol zelf moet testen. Kost enkele minuten per uitrol (niet gemeten). |
| 8 | Kaart per ontwikkeling in de Summary weg (3 routes zonder scherm, ongeveer 150 regels) | Ja, als de Summary dit heeft vervangen. |

Nog één feit van de VPS nodig voor later: welk extractiecontract de opgeslagen runs gebruiken. Daarmee kan contract v1 weg (ongeveer 450 regels).

Events en identiteiten blijven, volgens je keuze van 20 november. Ongeveer 20 routes daarvan hebben geen scherm. Ik leg dat vast in de module, zodat niemand de pagina gaat zoeken.

## Niet nagegaan

- De instellingen op de VPS, in Tailscale, in Cloudflare en op GitHub.
- Tijden: de kosten van het overzicht en van het koppelen van gebeurtenissen zijn afgeleid uit de code.
- Alle plekken waar tekst in een pagina komt: ongeveer 60 van 2.000 zijn bekeken; die waren in orde.
- Tabellen zonder lezer zijn kandidaten. Controleer op de VPS vóór een migratie.

## Bijlagen

- [architectuur-uitleg.md](architectuur-uitleg-21-nov.md): hoe de Radar werkt, met twee platen, een lijst "waar staat wat" en 21 valkuilen.
- [bijlagen/review-codekwaliteit.md](bijlagen/review-codekwaliteit.md): 13 bevindingen met naden per bestand en de hernoemtabel (Engels).
- [bijlagen/review-risicos.md](bijlagen/review-risicos.md): 13 bevindingen met scenario en kleinste oplossing, plus wat in orde is bevonden (Engels).
- [bijlagen/meting-vorm.json](bijlagen/meting-vorm.json) en [bijlagen/meting-schermen.md](bijlagen/meting-schermen.md): de twee metingen.
