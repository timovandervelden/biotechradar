# 0002 Eigen kleine HTTP-server zonder framework

- **Status:** Aanvaard voor het prototype. Herzien bij productie.
- **Besluit:** De server gebruikt `http.server` uit de standaardbibliotheek met een eigen router (`server.py`, `server_routes.py`). De frontend is losse JS zonder bouwstap.
- **Alternatieven:** FastAPI of Flask; een frontend-framework met bouwstap.
- **Waarom:** vier afhankelijkheden, niets te bouwen, snel te wijzigen tijdens de testmaand. Eén gebruiker en één proces.
- **Gevolgen:**
  - Geen middleware: login, rollen, request-validatie en OpenAPI ontbreken.
  - Voor productie is een framework met login (bijvoorbeeld Entra ID) nodig. De routes zijn dun, dus de overstap is vooral verplaatsen.
