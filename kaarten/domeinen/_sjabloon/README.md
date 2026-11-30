# Domein <domein>

Sjabloon. Kopieer deze map naar `kaarten/domeinen/<domein>/` en vervang iedere `<...>`.

## Regel

- Alles wat voor dit domein anders is dan voor een ander domein, staat in deze map.
- De code leest de bestanden alleen via `kaarten/kaartenset.yaml`. Zet geen domeininhoud in `src/`.
- De transitiekaart (`kaarten/transitiekaart.yaml`) is leidend. Herhaal geen opgaven, paden of fasen.

## Wat hier staat

| Bestand | Inhoud | Sleutel in de kaartenset |
| --- | --- | --- |
| `lens.yaml` | Domeinlens: scope, mechanismen en technologieën met mogelijke opgaven | `kaarten.lenzen.<domein>` |
| `knelpuntenkaart.yaml` | Knelpunten volgens contextkaart-v1 | `kaarten.knelpuntenkaart` |
| `instrumentenkaart.yaml` | Instrumenten met voorwaarden volgens contextkaart-v1 | `kaarten.instrumentenkaart` |
| `instrumentindex.yaml` | Voorfilter: koppelt de instrumentenkaart aan fase, technologie en knelpunt | `kaarten.instrumentindex` |
| `beleidsankers.yaml` | Kernpunten uit beleidsdocumenten, met letterlijke passage en pagina | `kaarten.beleidsankers` |
| `scopevragen.yaml` | Domeinvraag en criteria voor het Jev-scopeoordeel bij inname | `kaarten.scopevragen` |
| `bronnen.json` | Feeds en zoektermen voor de inname | `instellingen.bronnen` |
| `scope.json` | Trefwoordregels voor de scope | `instellingen.scope` |

## Stappen

1. Kopieer de map en vul de bestanden in. Iedere tekst zonder bron krijgt `herkomst: voorstel`.
2. Zet de paden in `kaarten/kaartenset.yaml`.
3. Draai `python3 scripts/check_transitiekaart.py`, `python3 scripts/check_contextkaarten.py --map kaarten/domeinen/<domein>` en `python3 -m unittest tests.test_kaartenset`.

- **Status:** concept tot een specialist de kaarten beoordeelt.
- **Onbekend:** schrijf `UNKNOWN` of `{value_state: UNKNOWN}`. Een leeg veld is `null`, geen aanname.
