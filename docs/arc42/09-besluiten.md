# 9. Besluiten

## Genomen

De besluiten staan als ADR in [`docs/adr/`](../adr/README.md): wat, welke alternatieven, waarom en wat het betekent.

| # | Besluit |
| --- | --- |
| 0001 | PostgreSQL als enige opslag; menselijke review als versie |
| 0002 | Eigen kleine HTTP-server zonder framework |
| 0003 | Inhoud in kaarten; code leest alleen |
| 0004 | Rolverdeling tussen beslismodel, code, taalmodel en mens |
| 0005 | Scope met trefwoordregels, zonder AI in de inname |
| 0006 | Lagen met één richting, bewaakt door een test |
| 0007 | Uitrol: een merge op `main` staat live via een timer |

## Voorgesteld, niet besloten

Deze keuzes kwamen op tijdens het bouwen. Ze zijn niet besloten. Het besluit is aan de nieuwe eigenaar.

| # | Keuze | Aanleiding | Raakt |
| --- | --- | --- | --- |
| 2 | Oude contextbibliotheek weg | Ongeveer 720 regels; de kaartenset heeft dit vervangen | `storage_context.py`, `context_management.py` |
| 3 | Taalmodelroute voor plaatsing weg | Productie kiest altijd met het beslismodel. Let op: dit is ook de terugval zonder Jev (sectie 8) | `ontwikkelingen/plaatsing.py` |
| 4 | Drempels uit de code naar één kaart | Drempels staan nu verspreid over modules | `*_jev.py`, `triage_regel.py`, `kaarten/ontwikkelkaart.yaml` |
| 5 | Migraties als eigen stap | Een fout in een tabelwijziging gaat nu direct live | `storage.py`, `schema.sql`, uitrol |
| 6 | Login vóór de openbare pagina | Een besluit heeft nu geen naam | `public_gateway.py` |
| 7 | Alle unittests vóór iedere herstart | De uitrol draait nu twee testbestanden | `scripts/deploy_main.sh` |
| 8 | Kaart per ontwikkeling in de Summary weg | Drie routes hebben geen scherm meer | `briefing_lab.py`, `routes_summary.py` |

Verder open:

- Namen: `briefing_lab` wordt `summary`; "baseline" wordt "ontwikkeling" in code en database.
- Het woord voor de lezer: "ontwikkeling" of "trend".
- Wie de transitiekaart beheert.
- Of het beslismodel Jev blijft (sectie 8).
