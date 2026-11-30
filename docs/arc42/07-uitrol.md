# 7. Uitrol

## Zoals het nu draait

```
Timer (iedere minuut) ──► scripts/deploy_main.sh ──► herstart dienst
                                                       │
Browser (eigen netwerk) ──► poort 8130 ◄───────────────┤  één Python-proces
                                                       │  + PostgreSQL 16 op dezelfde server
Browser (openbaar) ──► Cloudflare Pages ──► functie ──► poort 8131 (beperkte poort) ──► 8130
```

- Eén virtuele server. De dienst draait onder systemd; voorbeelden staan in `deploy/`.
- `deploy_main.sh` haalt `main` op, draait twee testbestanden, herstart de dienst en doet een controle op de gezondheid. Bij een fout zet het de vorige versie terug.
- Bij iedere start voert de app het hele `schema.sql` uit. Tabelwijzigingen gaan dus mee met iedere merge.
- Geheimen staan in de configuratie van de dienst. Namen zonder waarden: `.env.example`.
- De openbare pagina wordt met de hand gepubliceerd (`scripts/build_pages.mjs`). De data komt live van de server, via een functie die ieder verzoek tekent.
- Back-up: een JSON-momentopname via `scripts/radar_storage.py`. Er is geen geplande back-up en geen geteste hersteltest.
- In deze momentopname zijn de namen van de server vervangen door voorbeeldnamen.

## Wat een productieomgeving anders vraagt

| Onderwerp | Nu | Nodig |
| --- | --- | --- |
| Toegang | Netwerk of link | Login en rollen via de voorziening van de organisatie |
| Uitrol | Merge staat direct live | Stappen met volledige tests, een testomgeving en akkoord |
| Database | Schema bij iedere start | Migraties als eigen stap; geplande back-up en hersteltest |
| Planning | Timer en een taak in het webproces | Aparte werker of planner |
| Bewaking | Logboek van de dienst | Meldingen bij fouten, mislukte feeds en een leeg budget |
| Geheimen | Bestand op de server | Kluis van de organisatie |

## Kosten en omvang

Uitgangspunt: de kosten voor gebruik en beheer blijven laag. Hieronder staan feiten. Een berekening voor productie is niet gemaakt.

Keuzes die de kosten bepalen:

| Keuze | Feit | Waar |
| --- | --- | --- |
| Inname zonder AI | Alleen artikelen binnen de scope gaan naar een model | `scope_engine.py` |
| Plafond per dag | Hoogstens 100 artikelen per dag | `RADAR_DAILY_INTAKE_MAX_ARTICLES` |
| Open-weights taalmodel | Prijs per profiel. Huidig profiel: € 0,06 per miljoen invoertokens en € 0,18 per miljoen uitvoertokens | `kaarten/modelprofielen.yaml` |
| Grenzen per aanroep | Maximum voor invoer, uitvoer en herhalingen | `RADAR_MODEL_MAX_*` |
| Budgetregister | Eén gedeeld plafond (€ 5 in de proef). Is het budget op, dan weigert de code de aanroep | `storage_budget.py` |
| Eigen plafond voor de openbare poort | Los van het gedeelde budget | `public_model_budget.py` |
| Weinig onderdelen | Eén server met PostgreSQL, vier Python-pakketten, geen betaalde dienst behalve de modellen | `requirements-new-pipeline.txt` |

Gemeten:

- 619 triage-oordelen van het beslismodel kostten $ 0,08 (testmaand, oktober 2026).

Niet bekend of niet in deze repo:

- Het totaal aan modelkosten per maand. Het budgetregister op de testserver houdt dit bij; die data is niet mee.
- De kosten van de testserver en van beheer.
- De kosten bij meer gebruikers, meer domeinen of een ander beslismodel.

Omvang:

| Wat | Waarde |
| --- | --- |
| Code onder `src/radar_app/` | 136 bestanden, ruim 42.000 regels (sectie 5) |
| Tabellen | 95 (`schema.sql`) |
| Routes | 145 (`bijlagen/routes-en-instellingen.md`) |
| Instellingen via de omgeving | 42, waarvan 7 in `.env.example` (`bijlagen/routes-en-instellingen.md`) |
| Signaalkaarten in de feed | Ongeveer 670 (november 2026) |
| Data van de testserver | Niet in deze repo. Demodata: `scripts/seed_local_demo.py` |
