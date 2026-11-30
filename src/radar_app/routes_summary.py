"""Routes van de pagina Summary: het overzicht, de kaart met de opzet, de bijlage en het schrijven van het document."""

from __future__ import annotations

from typing import Any

from .http_routes import Request, Router
from .routes_invoer import single_filters


def _periode(r: Request) -> tuple[str | None, str | None]:
    filters = single_filters(r, {"van", "tot"}, "Stuur alleen van en tot, ieder hoogstens één keer.")
    return (filters.get("van") or [None])[0], (filters.get("tot") or [None])[0]


def _overzicht(r: Request) -> tuple[str | None, str | None, str | None]:
    filters = single_filters(r, {"van", "tot", "opgave"}, "Stuur alleen van, tot en opgave, ieder hoogstens één keer.")
    return tuple((filters.get(k) or [None])[0] for k in ("van", "tot", "opgave"))


def registreer(router: Router, app: Any) -> None:
    get, post = router.get, router.post

    get("/api/research/briefing-lab/overzicht")(lambda r: r.send(200, app.briefing_lab.overzicht(*_overzicht(r)), cache_control="no-store"))
    get("/api/research/briefing-lab/briefing")(lambda r: r.send(200, app.briefing_lab.briefing_kaart(), cache_control="no-store"))
    get("/api/research/briefing-lab/bijlage")(lambda r: r.send(200, app.briefing_lab.bijlage(*_overzicht(r)), cache_control="no-store"))
    get("/api/research/briefing-lab/{baseline_id}/dossier")(lambda r: r.send(200, app.briefing_lab.dossier(r.arg("baseline_id"), *_periode(r)), cache_control="no-store"))
    get("/api/research/briefing-lab/{baseline_id}/runs")(lambda r: r.send(200, app.briefing_lab.runs(r.arg("baseline_id")), cache_control="no-store"))

    @post("/api/research/briefing-lab/briefing")
    def _(r):
        plan = app.briefing_lab.plan(r.payload)
        r.send(202, app.start_job("briefing-lab-briefing", lambda progress: app.briefing_lab.maak(r.payload, plan, progress)))

    post("/api/research/briefing-lab/briefing/schatting")(lambda r: r.send(200, app.briefing_lab.schatting(r.payload)))

    @post("/api/research/briefing-lab/{baseline_id}/schrijf")
    def _(r):
        if set(r.payload) - {"instructie", "diepte", "van", "tot"}:
            raise ValueError("Stuur alleen diepte, instructie, van en tot, of een leeg object voor de eerste diepte uit de kaart.")
        baseline_id, instructie, naam = r.arg("baseline_id"), r.payload.get("instructie"), r.payload.get("diepte")
        van, tot = r.payload.get("van"), r.payload.get("tot")
        app.briefing_lab.check(instructie, naam, van, tot)
        r.send(202, app.start_job("briefing-lab", lambda progress: app.briefing_lab.schrijf(baseline_id, instructie, naam, van, tot)))
