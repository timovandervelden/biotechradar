# Bijdragen

## Status

Deze repo is een momentopname voor beoordeling. Er is nog geen beheerder. Wijzigingen worden niet samengevoegd tot er een eigenaar is.

## Lokaal werken

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements-new-pipeline.txt
tests/e2e/start_lokaal.sh      # PostgreSQL, demodata, radar op http://127.0.0.1:8130/
```

De lokale radar gebruikt nepmodellen. Er gaat niets naar een modelprovider.

## Vóór iedere wijziging

- `scripts/check_all.sh`: ruff, kaartcontroles en alle unittests (start zelf een wegwerp-PostgreSQL).
- Schermtests: `tests/e2e/README.md`.
- Een run zonder database is geen geslaagde controle.

## Regels van de code

- **Lagen:** kaarten ← regels ← opslag ← diensten ← HTTP. Niets wijst terug omhoog. `tests/test_architectuur.py` bewaakt dit.
- **Inhoud staat in kaarten.** Vragen, teksten en woordenlijsten staan in `kaarten/`. De code leest alleen. Een nieuwe kaart komt in `kaarten/kaartenset.yaml`.
- **De code kent geen domein.** `tests/test_domeingrens.py` bewaakt dit.
- **Een menselijk oordeel krijgt een versie** en wordt nooit overschreven door een AI-stap.
- **Ieder feit hangt aan een letterlijke passage.** Een leeg veld is `null`, geen aanname.
- **Bestanden blijven onder 800 regels.** Bestaande uitzonderingen hebben een plafond in de architectuurtest.

## Een wijziging aanbieden

- Eén onderwerp per pull request, met tests.
- Een besluit over de architectuur krijgt een ADR in `docs/adr/`.
- Taal: Nederlands voor documentatie en tekst voor gebruikers.
