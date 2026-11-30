"""Routes die iedere pagina gebruikt: de pagina's en scripts zelf, de transitiekaart, de voortgang van een taak en de gezondheid van de server."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .http_routes import Request, Router
from .kaart_context import kaartweergave
from .pages import LOSSE_PAGINAS, PAGE_ROOTS, SCRIPTS

HTML_PATH = Path(__file__).with_name("index.html")


def registreer(router: Router, app: Any) -> None:
    store = lambda: app.store  # noqa: E731 - tests vervangen de opslag na het maken van de server
    get = router.get

    def static(name: str, content_type: str) -> Callable[[Request], None]:
        # no-cache: na een uitrol haalt de browser de nieuwe pagina en het nieuwe script op, die bij de nieuwe kaarten horen.
        return lambda r: r.send(200, HTML_PATH.with_name(name).read_bytes(), content_type, cache_control="no-cache")

    for adres, bestand in SCRIPTS.items():
        get(adres)(static(bestand, "text/javascript; charset=utf-8"))
    for adres, bestand in LOSSE_PAGINAS.items():
        get(adres)(static(bestand, "text/html"))
    get("/briefing-lab")(static(LOSSE_PAGINAS["/briefing"], "text/html"))  # oud adres van dezelfde pagina
    get("/", *(f"/{root}{rest}" for root in PAGE_ROOTS for rest in ("", "/{rest*}")))(
        lambda r: r.send(200, HTML_PATH.read_bytes(), "text/html"))

    get("/api/transitiekaart")(lambda r: r.send(200, kaartweergave(), cache_control="no-cache"))

    @get("/api/research/jobs/{job_id*}")
    def _(r):
        r.found(app.job_state(r.arg("job_id")),
                "Verwerking niet gevonden. Na een herstart is de voortgang weg; de opgeslagen runs blijven bestaan.", cache_control="no-store")

    @get("/api/health")
    def _(r):
        store().ping()
        r.send(200, {"status": "ok", "database": "ok", **app.config.public_settings()})
