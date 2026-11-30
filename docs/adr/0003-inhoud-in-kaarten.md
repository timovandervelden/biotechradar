# 0003 Inhoud in kaarten; code leest alleen

- **Status:** Aanvaard.
- **Besluit:** Vragen, teksten, woordenlijsten en regels staan als YAML in `kaarten/`. `kaarten/kaartenset.yaml` is de ene ingang. Alleen `src/radar_app/kaartenset.py` maakt paden naar `kaarten/` en controleert de kaarten bij het laden. `kaarten/transitiekaart.yaml` is de enige leidende transitiekaart.
- **Alternatieven:** inhoud in de code; inhoud in de database met een beheerscherm.
- **Waarom:** de inhoud is van RVO, niet van de programmeur. Een kaart is te lezen en te reviewen zonder code. Een nieuw domein is een nieuwe map in `kaarten/domeinen/`.
- **Gevolgen:**
  - `tests/test_domeingrens.py` telt domeinwoorden in `src/`. Dat getal mag alleen dalen.
  - Een gewijzigde kaart hoort ook in `kaartenset.yaml`.
  - Een deel van de drempels staat nog in de code (open keuze).
