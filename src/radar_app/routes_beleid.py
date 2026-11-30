"""Routes van de pagina Beleid: de beleidslijnen per knelpunt en het oordeel van een mens."""

from __future__ import annotations

from typing import Any

from .http_routes import Router
from .taalmodel import TaalmodelFout
from .routes_invoer import require_empty


def registreer(router: Router, app: Any) -> None:
    get, post = router.get, router.post

    get("/api/research/beleid")(lambda r: r.send(200, app.beleid.overzicht(), cache_control="no-store"))
    post("/api/research/beleid/{kernpunt}/oordeel")(lambda r: r.send(201, app.beleid.oordeel(r.arg("kernpunt"), r.payload)))

    @post("/api/research/beleid/deel-in")
    def _(r):
        require_empty(r.payload, "Stuur een leeg object.")
        if app.beleid.jev_transport is None:
            raise TaalmodelFout("Jev is niet ingesteld; de kernpunten kunnen niet worden ingedeeld.")
        r.send(202, app.start_job("beleid-indeling", lambda progress: app.beleid.deel_in(progress)))
