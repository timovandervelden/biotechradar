"""Paginapaden van de radar. Ieder pad hieronder geeft index.html; radar.js kiest de pagina uit het pad.

De lijst volgt routePath in radar.js: /beleid/<knelpunt>, /signalen/<id>, /ontwikkelingen/onder-de-radar, /summary/<adres>, /data/bronnen, /beheer.
"""
from __future__ import annotations

PAGE_ROOTS = ("beleid", "signalen", "ontwikkelingen", "summary", "data", "beheer")
# Pagina's met een eigen bestand naast index.html: adres en bestand.
LOSSE_PAGINAS = {"/briefing": "briefing.html", "/graph-lab": "graph_lab.html"}
# De scripts die een pagina laadt: adres en bestand. De server en de openbare poort lezen deze lijst;
# `tests/test_cloudflare_pages.py` vergelijkt haar met de lijst in `scripts/build_pages.mjs`.
SCRIPTS = {
    "/radar.js": "radar.js", "/placement.js": "placement.js", "/followed.js": "followed.js", "/guide.js": "guide.js",
    "/transitie-demo.js": "transitie_demo.js", "/start.js": "start.js", "/beleid.js": "beleid.js", "/taak.js": "taak.js",
    "/kaart.js": "kaart.js", "/prototype-pages.js": "prototype_pages.js", "/public-access.js": "public_access.js",
    "/briefing.js": "briefing.js", "/graph-lab.js": "graph_lab.js",
}


def is_page(path: str) -> bool:
    return path == "/" or path.split("/")[1] in PAGE_ROOTS
