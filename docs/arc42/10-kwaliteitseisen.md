# 10. Kwaliteitseisen

Per kwaliteitsdoel uit sectie 1 een toetsbaar scenario en de stand.

| Doel | Scenario | Stand |
| --- | --- | --- |
| Controleerbaar | Ieder feit op een signaalkaart verwijst naar een passage die letterlijk in het artikel staat | Door code gecontroleerd bij iedere extractie; getest |
| Controleerbaar | Iedere zin in de Summary heeft een bron | Door code gecontroleerd; een zin zonder bron vervalt |
| De mens beslist | Een AI-stap die loopt terwijl een mens een besluit neemt, overschrijft dat besluit niet | Getest (`tests/test_opslag_randgevallen.py`) |
| De mens beslist | Een tekst van een mens wordt niet herschreven | Getest |
| Domein los van code | De code noemt het domein niet | Bewaakt door `tests/test_domeingrens.py`; een tweede domein is niet gebouwd |
| Uitlegbaar | Van een triage-uitkomst zijn de vragen, kansen en de regel op te vragen | Aanwezig voor triage en plaatsing; vier stappen bewaren alleen een samenvatting |
| Onderhoudbaar | Lagen wijzen één kant op; bestanden blijven onder 800 regels | Bewaakt door `tests/test_architectuur.py`; 10 bestanden hebben een uitzondering met plafond |

## Gemeten

| Wat | Waarde | Peildatum |
| --- | --- | --- |
| Unittests | 1.384 slagen | 30 november 2026 |
| Schermtests | 86, waarvan 84 geslaagd, 1 overgeslagen, 1 open | 30 november 2026 |
| Routes | 145 | 30 november 2026 |
| Overzicht Ontwikkelingen op de testserver | 8 tot 12 seconden | 30 november 2026 |
| Artikelen met scope-uitkomst `borderline` | 38% | november 2026 |

## Niet gemeten

- **Kwaliteit van de AI-oordelen.** De kansen van het beslismodel zijn nooit vergeleken met menselijke labels. Het testplan staat in `bijlagen/testplan-jev.md`.
- **Drempels.** Gekozen, niet geijkt.
- **Volledigheid.** Onbekend welke relevante signalen de inname mist.
- **Tijdwinst en gebruik.** Gebruikers noemen waarde; er is geen meting.
- **Belasting.** Niet getest met meer gebruikers of meer signalen.
- **Toegankelijkheid en beveiliging.** Niet getoetst.
