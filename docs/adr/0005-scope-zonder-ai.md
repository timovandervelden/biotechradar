# 0005 Scope met trefwoordregels, zonder AI in de inname

- **Status:** Aanvaard.
- **Besluit:** De inname bepaalt de scope met trefwoordregels uit de kaarten (`source_scope_regel.py`). Er gaat geen modelaanroep in de inname. Rode biotech valt buiten scope.
- **Alternatieven:** Jev of een taalmodel per artikel laten bepalen of het in scope is.
- **Waarom:** de inname verwerkt veel artikelen. Regels zijn goedkoop, herhaalbaar en uit te leggen. Eerst meten, dan pas AI toevoegen.
- **Gevolgen:** een deel van de artikelen valt op `borderline` (ongeveer 38% bij de laatste meting). De regels verbeteren gaat via de kaarten.
