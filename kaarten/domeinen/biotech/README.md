# Domein biotech

Stand: 1 oktober 2026. Contract: [contextkaart-v1](../../../docs/contracts/nieuwe-pipeline/08-contextkaarten-en-codeboek.md). Stap 2 van het [stappenplan duiding](../../../docs/research/2026-10-01-stappenplan-duiding.md).

Voor transitiegerelateerde ontwerp- en bouwbeslissingen is [kaarten/transitiekaart.yaml](../../transitiekaart.yaml) de enige leidende transitiekaart. Het CON/BIO-M-codeboek is verwijderd. De velden van CON-01 tot en met CON-05 staan op de deelopgaven (VT-*) van de transitiekaart; de mechanismen staan in `lens.yaml` (BM-01 tot en met BM-12). Zie de [toelichting bij de kaarten](../../README.md).

## Wat hier staat

Alles wat voor biotech anders is dan voor een ander domein, staat in deze map. De code vindt de bestanden via `kaarten/kaartenset.yaml`.

| Bestand | Inhoud |
| --- | --- |
| `lens.yaml` | Domeinlens: scope, mechanismen (BM) en technologieën (TF) met mogelijke opgaven |
| `bronnen.json` | Feeds en zoektermen voor de inname |
| `scope.json` | Trefwoordregels voor de scope, overgenomen uit V3 |
| `scopevragen.yaml` | Domeinvraag en criteria voor het Jev-scopeoordeel bij de inname |
| `knelpuntenkaart.yaml` | 22 knelpunten: 5 voedsel, 1 groen overig, 10 wit, 6 overkoepelend. 21 matchbaar; KO2 niet, want de bron ontbreekt. 85 grensgevallen. 4 regels. KO6 (afhankelijkheid, Wennink p. 27 en 28) is een eigen voorstel en wacht op akkoord |
| `instrumentenkaart.yaml` | 8 regelingen en 6 NGF-projecten. 70 voorwaarden: 9 voor de voorselectie, 61 voor verificatie. 6 regels |
| `instrumentindex.yaml` | Voorfilter voor de duiding (D-INSTR): koppelt de instrumentenkaart aan fase, technologie en knelpuntmechanisme. Voorstel |
| `beleidsankers.yaml` | Kernpunten uit Rapport Wennink, de Kabinetsvisie Biotechnologie 2025-2040, de Uitvoeringsagenda Biotechnologie 2026 en EU-beleid, met letterlijke passage, pagina en rol. Blok `beleidspagina`: dossier per knelpunt, oordeeltabel en woorden van de pagina Beleid |

- **Status:** concept. Agents hebben de kaarten omgezet uit de bestaande kaarten, de seed en de snapshot. Een specialist heeft nog niets beoordeeld.
- **Herkomst:** per veld staat of iets een bronfeit is (`bron`), uit een bestaande kaart komt (`kaart`) of nieuw is (`voorstel_agent`).
- **Controle:** `python3 scripts/check_contextkaarten.py`.
- **Reviewblad:** `python3 scripts/maak_reviewblad_kaarten.py --uit reviewblad-contextkaarten.xlsx`.
- **Runtimecontext:** stap 3 gebruikt databaseversies met Beheer; deze YAML-bestanden leveren import- en testinvoer. Dat maakt de database niet de bron voor de transitiearchitectuur: die wordt beheerd in `kaarten/transitiekaart.yaml`.

## Open punten voor een specialist

Volgorde: opgaven, mechanismen, knelpunten voor voedsel.

- **VT-EIWIT, VT-TOEGANG, VT-VERSPILLING en PAD-04 (was CON-02, CON-03, CON-05 en CON-06):** de open grensgevallen uit de invulkaart kregen 'nee'. Klopt dat?
- **VT-EIWIT:** het doel is nu 50/50 in 2030, uit de kaart. De triage zegt 'meer plantaardig en alternatief eiwit'. Eiwit uit fermentatie telt mee voor de relevantie, niet automatisch voor 50/50.
- **VT-EIWIT:** diervoer valt buiten de opgave.
- **VT-TOEGANG:** het grensgeval over suikerprijzen komt uit een echte triagerun. Jev gaf 0,58; het voorstel is 'nee'.
- **Bewijspunten:** 12 van de 15 op de deelopgaven zijn essentieel. Welke zijn echt nodig om een bijdrage aan te tonen?
- **KG1:** domein 'groen overig' of 'voedsel'? Vallen EU- en nationale ggo-regels eronder?
- **KG2 tot en met KG6:** domein, criteria en grensgevallen.
- **KG6:** plantaardig voedsel zonder biotech staat als 'nee'.
- **KO4:** geldt dit knelpunt ook voor groene en witte biotech?
- **KG5, KW2 en KW5:** elk één mechanisme. Een filter op mechanisme kan dan signalen missen.
- **Alle codes:** indicatoren en horizon ontbreken. Zijn de doelen voor 2030 (VT-EIWIT, VT-VERSPILLING) nog actueel?

## Open punten voor de instrumentspecialist

- **WBSO en MIT:** de sluitdatum is voorbij. De status staat daarom op 'onbekend'. Controleer de nieuwe ronde.
- **Tegenstrijdige bedragen of status (`CONFLICT`):** DEI+, EKOO, MOOI (ook status), STCB en NGF-BBC. MIT heeft twee sluitdatums: 15 of 17 september.
- **STCB:** formeel open tot 22 oktober, maar op 17 juli was 0% van het budget beschikbaar.
- **PPS Innovatie:** 'consortium' of 'indirect' aanvraagbaar? De ordegrootte 0,5-5 staat niet in de bron.
- **Innovatiekrediet:** mist de ordegrootte '<0,5'? Regio NL komt alleen uit de testkit.
- **MOOI, voorwaarde C3:** de lijst met thema's ontbreekt.
- **Transitiekoppelingen:** NGF-CELLULAIRE-AGRICULTUUR met BM-01 en NGF-REGENL met PR-02 zijn voorstellen.
- **Set voor voedsel:** de 14 instrumenten zijn vooral biobased. Uitbreiden is een apart besluit.

## Afspraken voor de bouw (stap 3)

- Een toets van een voorwaarde heeft drie uitkomsten: voldaan, niet voldaan en onbekend. Jev krijgt die als keuzevraag.
- De algemene regels (`regels`) gaan één keer per lens mee naar Jev en het taalmodel.
- KO2 gaat niet naar een model zolang de bron ontbreekt.
