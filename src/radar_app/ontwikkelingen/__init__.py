"""De kern van de radar: van signaal naar ontwikkeling.

Dit pakket bevat de logica die een relevant signaal onder een ontwikkeling plaatst, nieuwe ontwikkelingen
voorstelt en gevolgde ontwikkelingen beheert. Het is bedoeld om als geheel uit het prototype te halen.

Grens (bewaakt door tests/test_kern_grens.py): dit pakket importeert niets uit de brede opslagklasse
(storage en de modules `storage_*` erachter) en niet uit de HTTP-laag (server, server_routes). Wat het wel gebruikt: taalmodel (bevriezen, vastleggen, budget), storage_core
(fouttypen), openrouter_transport en jev_client (transport), signal_triage (Jev-kosten) en de
transitiekaart via kern.py.

Ieder bestand begint met een docstring die zegt wat het doet. De poorten naar opslag en modellen staan in `poorten.py`.
"""
