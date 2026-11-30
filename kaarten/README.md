# Kaarten: de bron van waarheid voor de radar en voor Jev

Datum: 7 oktober 2026. Status: concept 4.1, gevalideerd tegen de samenvatting van de verandertheorie en de Kompasfiguur; ter beoordeling door de transitiekundige en de opgavespecialist.

Bron in de repository: `kaarten/bronnen/kompas-transities-en-maatschappelijke-opgaven.png` (de Kompasfiguur).

## Bestanden

`transitiekaart.yaml` is de enige leidende bron voor transitiegerelateerde ontwerp- en bouwbeslissingen. Lees bij iedere beslissing de actuele `kaartversie` en de relevante secties; leg vast hoe het ontwerp de kaart volgt en welke open punten blijven staan. Bij strijdige transitie-inhoud gaat de kaart voor op oudere architectuurtekst, specs en demos, tenzij de opdrachtgever anders beslist. Behoud de status concept en de herkomst per veld. De inhoud wordt hier beheerd; Markdown-naslag, JSON en demos worden geen tweede transitiekaart.

| Bestand | Rol | Eigenaar |
| --- | --- | --- |
| `kaartenset.yaml` | **De ene ingang voor de backend.** Noemt waar elke kaart staat. Lees via `src/radar_app/kaartenset.py` (`load_kaartenset`); die controleert de verwijzingen tussen de kaarten. | |
| `domeinen/biotech/instrumentindex.yaml` | Voorfilter voor de duiding (D-INSTR): koppelt de instrumentenkaart aan fase, technologie en knelpuntmechanisme. Voorstel. | instrumentspecialist |
| `transitiekaart.yaml` | De vaste kaart. Lagen van de radar, begrippen, bakken, de drie transities met RVO-opgaven en deelopgaven uit de verandertheorie, de lens uit de verandertheorie (paden, fasen, systeemfactoren, uitgangspunten, overheidstaken, handelingsperspectieven, instrumentsoorten, witte vlekken), knelpuntsoorten, onderwerpregels, de toets per laag en de regels. | transitiekundige |
| `domeinen/biotech/lens.yaml` | Domeinlens: scope, mechanismen, startlijst onderwerpen (technologieën) met mogelijke opgaven. | opgavespecialist |
| `domeinen/biotech/` | Alles wat per domein verschilt: lens, knelpunten, instrumenten, beleidsankers, scopevragen, bronnen en scope. Zie de README in die map. | |
| `domeinen/_sjabloon/` | Sjabloon voor een nieuw domein. | |
| `domeinen/biotech/scopevragen.yaml` | Domeinvraag en criteria voor het Jev-scopeoordeel bij de inname (`source_scope_jev.py`). | |
| `domeinen/biotech/knelpuntenkaart.yaml` | Knelpunten per domein. De specialist hangt ze aan een ontwikkeling. | opgavespecialist |
| `domeinen/biotech/instrumentenkaart.yaml` | Instrumenten met voorwaarden. | instrumentspecialist |
| `domeinen/biotech/beleidsankers.yaml` | Kernpunten uit Wennink, de kabinetsvisie, de uitvoeringsagenda en EU-beleid, met letterlijke passage, pagina en rol (probleem, plan, regel, richting). De startpagina toont ze. De pagina Beleid maakt er één dossier per knelpunt van (blok `beleidspagina`). | |
| `regio.yaml` | Regio van een signaal: woorden voor Nederland, landen per regio en de teksten voor de reden. Eén regel voor de pagina Signalen, de briefing, de feiten van een ontwikkeling en het Briefing-lab (`src/radar_app/regio.py`). Ook de stand van een ontwikkeling: Nederland (Nederlandse signalen en beleid, regels en regelingen van de EU) bepaalt fase en richting, Internationaal is de vergelijking. | |
| `domeinen/biotech/README.md` | Stand, herkomst en open punten van de drie biotechkaarten. | |
| `bronnen/` | De Kompasfiguur waar de transitiekaart op steunt. | |

Controle: `python3 scripts/check_transitiekaart.py` (de kaart) en `python3 -m unittest tests.test_kaartenset` (de set). De server leest de set rechtstreeks en levert de pagina's de kaart op `/api/transitiekaart`. Er is geen gegenereerde kopie.

## Zo hangt het samen

```text
transitie (Kompas)                       LV, KE, EC
  └ maatschappelijke opgave (Kompas)     LV-01 ... LV-06; het bakje van de opgavemanager
      └ deelopgave (verandertheorie)     VT-EIWIT ... met bak, doel, ja_als, nee_als
          └ pad (verandertheorie)        PAD-01 ... opbouw, afbouw, optimalisatie
              └ ontwikkeling             kern = deelopgave + pad + onderwerp; knelpunt door de specialist
                  └ signaal              vingerafdruk door Jev; onderwerp uit de lens of nieuw
domeinlens (biotech)                     onderwerp > mechanisme > mogelijke opgaven; loopt dwars door alles heen
```

De zes Kompas-opgaven voor landbouw en voedsel, letterlijk uit de figuur: duurzame landbouw en voedselzekerheid (LV-01), duurzame gebiedsontwikkeling en platteland (LV-02), natuur- en milieuverbetering inclusief stikstof (LV-03), verduurzamen land- en tuinbouw en perspectief voor de sector (LV-04), verduurzamen visserij en perspectief voor de sector (LV-05), verduurzamen landgebruik en verbeteren waterkwaliteit (LV-06). De drie bakken van de verandertheorie lopen gelijk met de drie keten-onderdelen van de paden: ecologisch is productie, sociaal-ethisch is consumptie, economisch is keten (p. 11 en 27).

## Wat Jev op welke laag doet

| Laag | Jev krijgt | Jev beantwoordt | Niet op deze laag |
| --- | --- | --- | --- |
| Vingerafdruk, aanroep 1 | de signaalkaart | soort signaal, deelopgave (Noul per deelopgave), onderwerp, instrument genoemd | knelpunt, uitgangspunt, taak |
| Vingerafdruk, aanroep 2 | de signaalkaart plus de gekozen deelopgave | pad, richting, fase (fase alleen als code niets vindt) | |
| Ontwikkeling | definitie, ankers, kern, het signaal | hoort het hierbij, steunt het een anker, raakt het knelpunt X, is het dezelfde gebeurtenis | |
| Duiding | de ontwikkeling met passages en instrumentkandidaten | bewijspunten, uitgangspunten van de bak, systeemfactoren, instrumentvoorwaarden, overheidstaak, controle per uitspraak | |

Het taalmodel houdt drie taken: de signaalkaart maken, de definitie van een nieuwe ontwikkeling schrijven, en de tekst van duiding en briefing schrijven over wat Jev koos.

## Toetsen aan de kaart

- Toets bij transitiegerelateerd werk begrippen, lagen, doelen, criteria en taakverdeling aan `transitiekaart.yaml`.
- Noteer bij een ontwerp- of bouwbesluit de `kaartversie`, de sectie en wat de keuze ermee doet.
- `concept`, `voorstel` en `UNKNOWN` worden geen vastgestelde besluiten.
- Bij strijd met oudere tekst, specs of demos gaat de YAML-kaart voor. JSON en demos zijn afgeleide weergaven.

## Besluiten

- 2026-10-04: rode biotech buiten scope. Geen tweede verandertheorie voor biobased.
- 2026-10-05: rollen, geen namen. RVO-opgaven zijn de bakjes; de verandertheorie is de lens. Eiwittransitie is een deelopgave, geen RVO-opgave.
- 2026-10-06: optie B, beweging eerst. Kern van een ontwikkeling = deelopgave + pad + onderwerp.
- 2026-10-07: twee Jev-aanroepen per signaal. Knelpunten voert de specialist in op de ontwikkeling. Onderwerp komt uit de signalen. Uitgangspunten en handelingsperspectief alleen in de duiding op de ontwikkeling.
- 2026-10-07: de opdrachtgever bevestigt dat deze kaart leidend is voor ontwerp en bouw; aansluiten van de huidige AI- en Jev-code is een aparte taak. Gebruikte kaartversie: `4.1-concept`; de secties `lagen`, `begrippen` en `toets` bepalen de begrippen en taakverdeling. De projectinstructies en architectuur verwijzen voortaan naar dit bestand, zonder de transitie-inhoud te kopiëren.
- 2026-10-09: inhoud gaat voor directie. Voor een domein zijn de deelopgaven uit de verandertheorie de kapstok: daarop wordt een ontwikkeling geplot, geclusterd en geduid. De 3 transities en 20 Kompas-opgaven zijn de directies, die op financiering werken; in de radar zijn ze een telling boven de deelopgave, geen keuze voor Jev. Relevantietoets: `docs/research/2026-10-09-relevantietoets-signalen.md`.

## Open

Zie `open:` onderaan `transitiekaart.yaml`. De belangrijkste: de bak per deelopgave, de koppeling bak naar uitgangspunten, criteria voor de deelopgaven zonder oude CON-code, en de verandertheorieën voor KE en EC.

## Wat de code al leest (stand na PR #119)

- **Triage** (`signal_triage.py`): naam, doel, `ja_als` en `nee_als` van de 15 deelopgaven (VT-*) en tijdelijk van pad PAD-04. Hoogstens drie deelopgaven (`toets.triage.opgavevraag.max_deelopgaven`). Oude CON-codes in runs en labels vertaalt `kaart_context.oude_codes` via `oude_code`.
- **Duiding A, A', B en C** (`development_duiding.py`, `duiding_jev.py`): de transitielens zijn de deelopgaven (VT-*), uitgangspunten en systeemfactoren van deze kaart. Bewijspunten staan op de deelopgave. Knelpunten en instrumenten komen uit de kaartenset; het instrumentvoorfilter gebruikt de instrumentindex en de trefwoorden van de lens.
- **Kern** (`ontwikkelingen/kern.py`): via `kaart_context.kaartweergave`. **Plaatsing** (`ontwikkelingen/plaatsing_jev.py`): via `kaart_context.py`.
- **Jev-teksten:** vragen, opties en criteria komen uit `toets.triage`, `toets.plaatsing`, `toets.duiding`, `toets.deelopgave` en `toets.bakscore` van de transitiekaart. Het scopeoordeel bij de inname leest `domeinen/biotech/scopevragen.yaml`.
- De omzetting staat op één plek: `src/radar_app/kaart_context.py`. Overzicht per AI-stap: `docs/research/2026-10-08-ai-stappen-en-kaarten.md`.
- **Nog niet:** de vingerafdruk met pad, richting en onderwerp (plan K2 en K3), en de duidingsvragen D-BAK, D-STUUR en D-TAAK.

