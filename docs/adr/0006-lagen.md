# 0006 Lagen met één richting, bewaakt door een test

- **Status:** Aanvaard.
- **Besluit:** De code heeft vijf lagen: kaarten ← regels ← opslag ← diensten ← HTTP. Een laag gebruikt alleen de lagen vóór zich. De kern `src/radar_app/ontwikkelingen/` importeert niets uit de brede opslag of de HTTP-laag.
- **Alternatieven:** afspraken in tekst; een indeling in losse pakketten.
- **Waarom:** een regel in tekst wordt vergeten. Een test die faalt niet.
- **Gevolgen:**
  - `tests/test_architectuur.py` leest de imports met de AST en bewaakt ook de grootte van bestanden (800 regels, met plafonds die alleen dalen).
  - `tests/test_kern_grens.py` bewaakt de grens van de kern.
  - Een nieuwe module hoort in een laag. Zet hem in de juiste lijst van de test.
