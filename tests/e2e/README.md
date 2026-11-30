# E2E-tests in de browser

Twee hulpmiddelen:

- `gebruikersflow.e2e.cjs`: vaste test van de hoofdroute (bron → signaal → duiding → ontwikkeling → beoordeling → context → briefing).
- `knoppen_crawler.cjs`: klikt iedere zichtbare knop per pagina vanaf een schone start. Meldt paginasprongen, grote scrollsprongen, fouten en knoppen zonder effect.

Beide draaien tegen een lokale Radar met **nepmodellen** (`scripts/serve_local_demo.py`). Er gaat niets naar een modelprovider.

## Automatisch in GitHub

- `.github/workflows/e2e.yml` draait de flowtest bij iedere push, op iedere branch.
- De knoppencrawler draait iedere maandag. Met de hand: GitHub → *Actions* → *e2e* → *Run workflow* → vink *crawler* aan.
- Het crawlerrapport staat in de samenvatting van de run; het serverlog is een bijlage.

## Wat doet de knoppencrawler?

- Hij opent iedere pagina en maakt een lijst van alle zichtbare knoppen.
- Per knop: database terug naar de startset, pagina opnieuw openen, op die ene knop klikken.
- Daarna vergelijkt hij de toestand vóór en na de klik. Hij meldt:
  - de knop springt naar een andere pagina;
  - de pagina schuift ver weg;
  - een fout in de browser of van de server;
  - er gebeurt niets zichtbaars.
- Een melding is een aanwijzing, geen oordeel. Kijk iedere melding na.

## Starten (Linux, WSL of CI)

```bash
pip install -r requirements-new-pipeline.txt
tests/e2e/start_lokaal.sh                       # PostgreSQL + demodata + server op :8130
RADAR_E2E_URL=http://127.0.0.1:8130/ RADAR_E2E_RESET_CMD=tests/e2e/reset_db.sh \
  node --test --test-reporter=spec tests/e2e/gebruikersflow.e2e.cjs
node tests/e2e/knoppen_crawler.cjs              # optioneel; schrijft rapport naar .scratch/
```

- Playwright komt uit `npm root -g` of een lokale `node_modules`.
- `reset_db.sh` zet de database terug naar de startset. Doe dit vóór iedere run; de stappen veranderen data.

## Uitslag lezen

- `✔`: stap werkt.
- `✖ … # Bx`: bekende bug (`todo`). Telt niet als fout. Haal `todo` weg zodra de bug is opgelost; dan bewaakt de test de oplossing.
- `✖` zonder `#`: nieuwe fout. Onderzoek die eerst.

Bevindingen en advies: `docs/research/2026-09-25-e2e-bevindingen.md`.
